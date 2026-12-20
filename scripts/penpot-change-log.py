#!/usr/bin/env python3
"""Read Penpot's own change log of a file, and set back what named revisions did.

Why: Penpot keeps every saved change of a file for a while (table `file_change`:
revision, time, the change itself). That log is the one witness of what the editor
did on its own. On 2026-12-19 a new typography token was saved; the log showed that
this one save rewrote 13,500 layers, which revision it was, and - value by value -
what it changed. A watcher that knows widths and margins found 239 of those values;
the log named the other 220 (column gaps, constraints, margins, tokens taken off)
that nobody had thought of watching.

The log is not reachable through the API. The designer copies it out of the database,
read-only, one file per revision (hex of the `changes` column):

    docker exec postgres-tools psql -U postgres -d penpot -At -c \\
      "select encode(changes,'hex') from file_change
       where file_id='<id>' and revn=<n> and changes is not null limit 1" > DIR/<n>.hex

A change is stored as: 2 bytes version (4), 4 bytes length, zstd, Fressian. The reader
below knows as much Fressian as Penpot writes.

    penpot-change-log.py list DIR
        every revision: how many changes of which kind, which token was saved
    penpot-change-log.py undo FILE DIR --from REFERENCE --revisions 20687,20692 [--write]
        set back the layout values those revisions wrote

`undo` plays the log forward from REFERENCE (the transit dump of the file at the
revision just before the first one in DIR, see penpot-swap-restore.py) and so knows,
for every value, what it was before a named revision touched it and who touched it
since. A value is set back only where all of this holds:
  - a named revision wrote it, and no other revision has written it since (a repair,
    or the designer, has the last word),
  - the file still holds exactly what the named revision wrote,
  - the layer was there before, and the value before was another one.
Only layout values are set back: sizing, least and most size, margin, padding, gap,
alignment, wrap, constraints, proportion lock, visibility, and the spacing and sizing
tokens on the layer. Geometry is not (Penpot draws it), text content is not (a saved
typography token is meant to change it), fills and strokes are not (the revisions
only rewrote how they are spelled).

It writes into component copies, like penpot-sizing-repair.py: a layer only gets back
a value it held before, a Penpot version is saved first, and every value is read back
in transit terms. Run penpot-override-guard.py after it: a value set back may no
longer fit the token on its layer.

Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import glob
import gzip
import json
import os
import struct
import subprocess
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402

REFERENCES = os.path.join(HERE, "..", "output", "_default", "gallery", "reference")
UNDO = ("layout-item-h-sizing", "layout-item-v-sizing", "layout-item-min-w", "layout-item-max-w", "layout-item-min-h",
        "layout-item-max-h", "layout-item-margin", "layout-item-margin-type", "layout-item-align-self", "layout-item-absolute",
        "layout-padding", "layout-padding-type", "layout-gap", "layout-flex-dir", "layout-wrap-type", "layout-align-items",
        "layout-align-content", "layout-justify-content", "layout-justify-items", "constraints-h", "constraints-v",
        "proportion-lock", "hidden", "applied-tokens")


class Fressian:
    """Fressian as Penpot writes a change. Values come out in transit terms, the way
    penpot_api reads a file: keyword `~:name`, uuid `~u...`, a record ("TAG", tag, map)."""

    def __init__(self, data: bytes):
        self.b, self.i, self.cache, self.structs = data, 0, [], []

    def u8(self):
        v = self.b[self.i]
        self.i += 1
        return v

    def raw(self, n):
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def pairs(self, kv):
        def key(k):
            return tuple(k) if isinstance(k, list) else k
        return {key(kv[j]): kv[j + 1] for j in range(0, len(kv) - 1, 2)}

    def struct(self, tag, n):
        f = [self.read() for _ in range(n)]
        if tag == "clj/keyword":
            return "~:" + (f[0] + "/" if f[0] else "") + f[1]
        if tag == "clj/symbol":
            return (f[0] + "/" if f[0] else "") + f[1]
        if tag == "clj/vector":
            return list(f[0])
        if tag == "clj/set":
            return ("TAG", "set", list(f[0]))
        if tag == "clj/map":
            return self.pairs(f[0])
        # a Penpot record (shape, rect, point): one field, its attributes as k v k v
        if n == 1 and isinstance(f[0], list) and len(f[0]) % 2 == 0 and all(isinstance(k, str) and k.startswith("~:") for k in f[0][0::2]):
            return ("TAG", tag.split("/")[-1], self.pairs(f[0]))
        return ("TAG", tag, f[0] if n == 1 else f)

    def read(self):
        c = self.u8()
        if c < 0x40:
            return c
        for top, mid, n in ((0x60, 0x50, 1), (0x70, 0x68, 2), (0x74, 0x72, 3), (0x78, 0x76, 4), (0x7C, 0x7A, 5), (0x80, 0x7E, 6)):
            if c < top:
                return ((c - mid) << (8 * n)) | int.from_bytes(self.raw(n), "big")
        if c < 0xA0:
            return self.cache[c - 0x80]
        if c < 0xB0:
            return self.struct(*self.structs[c - 0xA0])
        if 0xB0 <= c <= 0xB5:
            n = self.read()
            if c == 0xB1:
                return [struct.unpack(">d", self.raw(8))[0] for _ in range(n)]
            if c == 0xB4:
                return [struct.unpack(">f", self.raw(4))[0] for _ in range(n)]
            return [self.read() for _ in range(n)]
        if c == 0xC0:
            return self.pairs(self.read())
        if c == 0xC1:
            return ("TAG", "set", self.read())
        if c == 0xC3:
            return "~u" + str(uuid.UUID(bytes=bytes(self.read())))
        if c in (0xC4, 0xC5):
            return self.read()
        if c == 0xC6:
            return self.read()
        if c == 0xC7:
            return (self.read(), self.read())
        if c == 0xC8:
            return ("TAG", "inst", self.read())
        if c in (0xC9, 0xCA):
            ns, name = self.read(), self.read()
            return ("~:" if c == 0xCA else "") + (ns + "/" if ns else "") + name
        if c == 0xCC:
            return self.cache[self.read()]
        if c in (0xCD, 0xCE):
            at = len(self.cache)        # the place is taken before the value is read:
            self.cache.append(None)     # what is cached inside it comes after
            self.cache[at] = self.read()
            return self.cache[at] if c == 0xCD else self.read()
        if c == 0xCF:
            self.raw(8)
            return self.read() if self.i < len(self.b) else None
        if 0xD0 <= c <= 0xD7:
            return self.raw(c - 0xD0)
        if c in (0xD8, 0xD9):
            out = b""
            while c == 0xD8:
                out += self.raw(self.read())
                c = self.u8()
            return out + self.raw(self.read())
        if 0xDA <= c <= 0xE1:
            return self.raw(c - 0xDA).decode("utf-8", "replace")
        if c in (0xE2, 0xE3):
            out = b""
            while c == 0xE2:
                out += self.raw(self.read())
                c = self.u8()
            return (out + self.raw(self.read())).decode("utf-8", "replace")
        if 0xE4 <= c <= 0xEB:
            return [self.read() for _ in range(c - 0xE4)]
        if c == 0xEC:
            return [self.read() for _ in range(self.read())]
        if c in (0xED, 0xEE):
            out = []
            while self.i < len(self.b):
                if self.b[self.i] == 0xFD:
                    self.i += 1
                    break
                out.append(self.read())
            return out
        if c == 0xEF:
            tag, n = self.read(), self.read()
            self.structs.append((tag, n))
            return self.struct(tag, n)
        if c == 0xF0:
            return self.struct(*self.structs[self.read()])
        if c == 0xF1:
            self.read()
            return self.read()
        if c == 0xF4:
            return self.read()
        if c in (0xF5, 0xF6, 0xF7):
            return {0xF5: True, 0xF6: False, 0xF7: None}[c]
        if c == 0xF8:
            return int.from_bytes(self.raw(8), "big", signed=True)
        if c == 0xF9:
            return struct.unpack(">f", self.raw(4))[0]
        if c == 0xFA:
            return struct.unpack(">d", self.raw(8))[0]
        if c in (0xFB, 0xFC):
            return float(c - 0xFB)
        if c == 0xFE:
            self.cache, self.structs = [], []
            return self.read()
        if c == 0xFF:
            return -1
        raise ValueError(f"fressian: code {c:#x} at byte {self.i}")


def load_revision(path: str) -> list:
    """The changes of one revision, from the hex (or the bytes) of the `changes` column."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if path.endswith(".hex"):
        blob = bytes.fromhex(blob.decode().strip())
    if blob[:2] != b"\x00\x04":
        raise SystemExit(f"{path}: blob version {blob[:2].hex()} - this reader knows version 4 (fressian + zstd)")
    raw = subprocess.run(["zstd", "-d", "-q", "-c"], input=blob[6:], capture_output=True, check=True).stdout
    return Fressian(raw).read()


def revisions(folder: str) -> dict:
    out = {}
    for path in glob.glob(os.path.join(folder, "*.hex")):
        name = os.path.basename(path)[:-4]
        if name.isdigit() and os.path.getsize(path):
            out[int(name)] = load_revision(path)
    return dict(sorted(out.items()))


def plain(value):
    """A value in a form two sources can be compared in: a file read as transit and a
    change read as fressian spell the same value alike after this."""
    if isinstance(value, tuple) and len(value) == 3 and value[0] == "TAG":
        return sorted(str(plain(v)) for v in value[2]) if value[1] == "set" else plain(value[2])
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items() if k not in ("~:id", "~:position-data")}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, float) and value == int(value):
        return int(value)
    return value


def retag(x):
    if isinstance(x, list):
        if len(x) == 3 and x[0] == "TAG" and isinstance(x[1], str):
            return ("TAG", x[1], retag(x[2]))
        return [retag(i) for i in x]
    if isinstance(x, dict):
        return {k: retag(v) for k, v in x.items()}
    return x


def layers_of(tree) -> dict:
    data = P.transit_body(P.transit_body(tree)["~:data"])
    out = {}
    for pid, page in P.transit_body(data["~:pages-index"]).items():
        for key, shape in P.transit_body(page)["~:objects"].items():
            out[key] = (pid, P.transit_body(shape))
    return out


def cmd_list(args) -> int:
    for revn, changes in revisions(args.dir).items():
        kinds = collections.Counter(c.get("~:type", "?")[2:] for c in changes)
        tokens = [(c.get("~:attrs") or {}).get("~:name") or "(deleted)" for c in changes if c.get("~:type") == "~:set-token"]
        attrs = collections.Counter(o.get("~:attr", "?")[2:] for c in changes if c.get("~:type") == "~:mod-obj"
                                    for o in c.get("~:operations", []) if o.get("~:attr", "")[2:] in UNDO)
        line = f"{revn}  {len(changes):>6} changes  " + ", ".join(f"{n} {k}" for k, n in kinds.most_common(4))
        if tokens:
            line += f"  | TOKEN SAVED: {', '.join(tokens)}"
        if attrs:
            line += "  | layout: " + ", ".join(f"{n} {k}" for k, n in attrs.most_common(4))
        print(line)
    return 0


def cmd_undo(args) -> int:
    named = {int(n) for n in args.revisions.split(",")}
    log = revisions(args.dir)
    missing = named - set(log)
    if missing:
        raise SystemExit(f"revision(s) not in {args.dir}: {sorted(missing)}")
    ref_path = args.reference if os.path.exists(args.reference) else os.path.join(REFERENCES, args.reference)
    with gzip.open(ref_path, "rt", encoding="utf-8") as fh:
        ref = layers_of(retag(json.load(fh)))
    api = P.Penpot()
    fid = api.resolve_file(args.file)
    now = layers_of(api.file_transit(fid))

    # play the log forward: what every layout value was, and which revision wrote it
    state, history, born = {}, collections.defaultdict(list), {}

    def before(lid, attr):
        if (lid, attr) in state:
            return state[(lid, attr)]
        return ref[lid][1].get(attr) if lid in ref else None

    for revn, changes in log.items():
        for change in changes:
            kind = change.get("~:type")
            if kind == "~:add-obj":
                born[change["~:id"]] = revn
                body = P.transit_body(change.get("~:obj")) or {}
                for attr, value in body.items():
                    state[(change["~:id"], attr)] = value
            elif kind == "~:mod-obj":
                for op in change.get("~:operations", []):
                    attr = op.get("~:attr")
                    if op.get("~:type") != "~:set" or not attr or attr[2:] not in UNDO:
                        continue
                    lid = change["~:id"]
                    history[(lid, attr)].append((revn, before(lid, attr), op.get("~:val")))
                    state[(lid, attr)] = op.get("~:val")

    def path(lid):
        names = []
        while lid in now:
            shape = now[lid][1]
            names.append(str(shape.get("~:name")))
            up = shape.get("~:parent-id")
            if up == lid or up is None:
                break
            lid = up
        return " / ".join(reversed(names[:-1]))

    todo, why = [], collections.Counter()
    for (lid, attr), entries in history.items():
        hits = [i for i, (revn, _, _) in enumerate(entries) if revn in named]
        if not hits:
            continue
        if lid not in now:
            why["the layer is gone"] += 1
            continue
        where = path(lid)
        if not where.startswith(args.under) or "playground" in where.replace(" ", "").lower():
            continue
        first, last = hits[0], hits[-1]
        was, wrote, holds = entries[first][1], entries[last][2], now[lid][1].get(attr)
        if any(revn not in named for revn, _, _ in entries[last + 1:]):
            why["written again since (a repair, the guard, or the designer)"] += 1
        elif any(revn not in named for revn, _, _ in entries[first:last]):
            why["the designer changed it between two of the revisions"] += 1
        elif plain(holds) != plain(wrote):
            why["the file holds something else now"] += 1
        elif plain(was) == plain(holds):
            why["back at its old value anyway"] += 1
        elif born.get(lid, 0) >= min(named):
            why["the layer was made by one of the revisions"] += 1
        elif attr.endswith("-sizing") and (was or "~:fix") == (holds or "~:fix"):
            why["no sizing written out became Fix: the same thing"] += 1
        else:
            todo.append((lid, attr, was, holds, where))

    def say(value):
        text = json.dumps(plain(value), sort_keys=True) if isinstance(plain(value), (dict, list)) else str(plain(value))
        return text.replace("~:", "").replace('"', "")

    print(f"revisions {', '.join(str(n) for n in sorted(named))} of {args.file}, played forward from {os.path.basename(ref_path)}")
    print(f"\nTO SET BACK: {len(todo)} value(s) on {len({t[0] for t in todo})} layer(s)")
    kinds = collections.Counter((t[1][2:], say(t[3]), say(t[2])) for t in todo)
    first_at = {}
    for t in todo:
        first_at.setdefault((t[1][2:], say(t[3]), say(t[2])), t[4])
    for (attr, holds, was), n in kinds.most_common():
        print(f"{n:>5}x {attr}: {holds[:70]}  ->  {was[:70]}\n         e.g. {first_at[(attr, holds, was)]}")
    if why:
        print("\nLEFT AS IT IS:")
        for reason, n in why.most_common():
            print(f"{n:>5}  {reason}")
    if not todo:
        print("\nnothing to set back")
        return 0
    if not args.write:
        print("\n[shown only] --write sets them back")
        return 0

    per_layer = collections.defaultdict(list)
    for lid, attr, was, _, _ in todo:
        per_layer[lid].append((attr, was))
    changes = []
    for lid, ops in per_layer.items():
        operations = [{"~:type": "~:set", "~:attr": attr, "~:val": was} for attr, was in ops]
        shape = now[lid][1]
        if shape.get("~:shape-ref"):
            # the list of the copy's own overrides stays as it is, said outright: left unsaid,
            # Penpot notes every attribute set here as an override (see penpot-sizing-repair.py);
            # penpot-override-guard.py adds the marks a value now needs
            touched = shape.get("~:touched")
            operations.append({"~:type": "~:set", "~:attr": "~:touched", "~:val": touched})
        changes.append({"~:type": "~:mod-obj", "~:id": lid, "~:page-id": now[lid][0], "~:operations": operations})
    api.snapshot(fid, "before change-log undo")
    revn = api.update_transit(fid, changes)

    after, bad = layers_of(api.file_transit(fid)), 0
    for lid, attr, was, _, where in todo:
        if plain(after[lid][1].get(attr)) != plain(was):
            bad += 1
            print(f"   NOT AS EXPECTED: {where}: {attr[2:]}")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(bad) + ' NOT AS EXPECTED'}: {len(todo)} values, revn {revn}. "
          "Now run penpot-override-guard.py, then open the board in Penpot and look.")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Read Penpot's change log of a file, and set back what named revisions did.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="every revision in DIR")
    ls.add_argument("dir")
    un = sub.add_parser("undo", help="set back the layout values named revisions wrote")
    un.add_argument("file")
    un.add_argument("dir")
    un.add_argument("--from", dest="reference", required=True, help="transit dump of the file just before the first revision in DIR")
    un.add_argument("--revisions", required=True, help="comma list of revision numbers")
    un.add_argument("--under", default="", help="only layers whose path starts with this")
    un.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()
    return cmd_list(args) if args.cmd == "list" else cmd_undo(args)


if __name__ == "__main__":
    raise SystemExit(main())
