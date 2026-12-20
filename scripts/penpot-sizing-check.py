#!/usr/bin/env python3
"""Watch how the layers of the drawn boards are sized, and report what flipped.

Why: Penpot changes a layer's sizing on its own. Fill needs a layout parent, and
Fill cannot stand in a parent that fits its content; where the two meet (a frame
dragged onto another board, pasted, turned into a component), Penpot silently sets
one of them to Fix. Nothing in the editor says so. The two columns of the form kit
went from Fill to Fix that way, and it was found a day later, by reading the
compiled CSS (2026-12-06). This script keeps what every layer said and tells the
difference on the next run, so a flip is seen within the minute.

Read-only: it never writes to Penpot.

What is kept, per layer under a board of the watched pages: horizontal and
vertical sizing (fix / fill / auto), least and most width and height, and whether
a flex frame wraps. Layers are followed by their id, so a rename or a move is the
same layer; a layer that was deleted and drawn again is a new one and only counted.
Frames named `playground ...` are sketches and left out, with everything in them.

Two layers, like gallery-check.py:

  flips   compared with the snapshot before: a layer whose sizing, margin or padding
          changed. A wanted change simply becomes part of the new reference.
  hints   told on every run, whatever was there before: a layer set to Fix that
          still carries a least or most size on that axis. The editor asks for
          those on a Fill layer, so they are the trace a flip leaves behind.

The compiler runs the same check on every compile (compile_findings) and shows
the result among its findings.

Usage:
  penpot-sizing-check.py FILE                 snapshot + report against the previous one
  penpot-sizing-check.py FILE snapshot        snapshot only
  penpot-sizing-check.py FILE report [A] [B]  compare two snapshot files (default: last two)
  penpot-sizing-check.py FILE hints           only the hints, on the file as it is now
Snapshots: output/_default/gallery/sizing/<file>_<YYMMDD-HHMMSS>.json

Exit code 1 when a flip was found, so a caller can stop on it.
"""

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import Penpot  # noqa: E402

OUT = os.path.join(HERE, "..", "output", "_default", "gallery", "sizing")
PAGES = ("01 primitives", "02 components")
ROOT = "00000000-0000-0000-0000-000000000000"
# what is watched, by the name the report uses
WATCHED = {"layoutItemHSizing": "width", "layoutItemVSizing": "height",
           "layoutItemMinW": "least width", "layoutItemMaxW": "most width",
           "layoutItemMinH": "least height", "layoutItemMaxH": "most height",
           "layoutWrapType": "wrap"}
SIZING_WORD = {"fix": "Fix", "fill": "Fill", "auto": "Fit", None: "-"}
# Margin and padding per side, and the spacing token that stands on the side. Penpot
# drops the VALUE of a margin on rows inside copies and leaves the token on the layer
# (2026-12-09, six rows): the token field looks right, the row sits 20 px off. A
# snapshot that knows the value is the only thing that can say so. p1/m1 = top,
# 2 = right, 3 = bottom, 4 = left.
SIDES = {"1": "top", "2": "right", "3": "bottom", "4": "left"}
SPACING = (("layoutItemMargin", "m", "margin"), ("layoutPadding", "p", "padding"))


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")


def is_board(name: str) -> bool:
    """`prim / trigger`, `comp / vocab`: the boards the compiler reads. A frame lying
    loose on the page (a copy put aside) is not watched."""
    return re.sub(r"\s*/\s*", "/", name or "").strip().startswith(("prim/", "comp/"))


def layers_of(file: dict) -> dict:
    """{layer id: {"path": ..., <watched attribute>: value}} of the watched pages,
    from a file as Penpot.file() returns it."""
    out = {}
    # A watched page that is not there (renamed, deleted) must stop the run: without it
    # the comparison finds nothing that changed and says "no flip" about a page nobody read.
    there = {page.get("name") for page in file["data"]["pagesIndex"].values()}
    missing = [name for name in PAGES if name not in there]
    if missing:
        raise SystemExit(f"sizing: watched page(s) not in the file: {', '.join(missing)} "
                         f"(the file has: {', '.join(sorted(n for n in there if n))}). Nothing compared.")
    for page in file["data"]["pagesIndex"].values():
        if page.get("name") not in PAGES:
            continue
        objs = page["objects"]

        def walk(o, path):
            name = o.get("name", "")
            if name.replace(" ", "").lower().startswith("playground"):
                return   # a sketch: looked at, never compiled, not watched
            here = path + [name]
            rec = {"path": " / ".join(here), "page": page["name"]}
            for key in WATCHED:
                if o.get(key) is not None:
                    rec[key] = round(o[key], 2) if isinstance(o[key], float) else o[key]
            # always there, also empty: a snapshot from before 2026-12-09 has no such key,
            # and what it does not know cannot have changed
            rec["spacing"] = {f"{letter}{n}": round(v, 2) for attr, letter, _ in SPACING
                              for n in SIDES if (v := (o.get(attr) or {}).get(f"{letter}{n}")) is not None}
            tokens = {k: v for k, v in (o.get("appliedTokens") or {}).items() if k in rec["spacing"] or (k[:1] in "mp" and k[1:] in SIDES)}
            if tokens:
                rec["spacing_tokens"] = tokens
            out[o["id"]] = rec
            for kid in o.get("shapes", []):
                if kid in objs:
                    walk(objs[kid], here)

        for o in objs.values():
            if o.get("parentId") == ROOT and o.get("id") != ROOT and o.get("type") == "frame" and is_board(o.get("name")):
                walk(o, [])
    return out


def say(key: str, value) -> str:
    if key in ("layoutItemHSizing", "layoutItemVSizing"):
        return SIZING_WORD.get(value, str(value))
    return "-" if value is None else str(value)


def spacing_changes(was: dict, now: dict) -> list[tuple[str, float, float, str | None]]:
    """[(side key, value before, value now, token still on the side)] of one layer. No
    value and 0 are the same distance; a snapshot that never looked says nothing."""
    if "spacing" not in was or "spacing" not in now:
        return []
    out = []
    for _, letter, _ in SPACING:
        for n in SIDES:
            key = f"{letter}{n}"
            a, b = was["spacing"].get(key) or 0, now["spacing"].get(key) or 0
            if a != b:
                token = (now.get("spacing_tokens") or {}).get(key)
                out.append((key, a, b, token if token == (was.get("spacing_tokens") or {}).get(key) else None))
    return out


def say_spacing(changes: list) -> list[str]:
    words = dict((letter, word) for _, letter, word in SPACING)
    said = {}
    for key, a, b, token in changes:   # left and right that changed alike are one line
        said.setdefault((key[0], a, b, token), []).append(SIDES[key[1]])
    return [f"{words[letter]} {'/'.join(sides)} {a:g} -> {b:g}" + (f" (token {token} still on it)" if token else "")
            for (letter, a, b, token), sides in said.items()]


def flips(before: dict, after: dict) -> tuple[list[tuple[str, str]], int, int]:
    """([(path, what changed)], layers that are new, layers that are gone)."""
    lines = []
    for oid, now in after.items():
        was = before.get(oid)
        if was is None:
            continue
        changed = [(k, was.get(k), now.get(k)) for k in WATCHED if was.get(k) != now.get(k)]
        words = [f"{WATCHED[k]} {say(k, a)} -> {say(k, b)}" for k, a, b in changed] + say_spacing(spacing_changes(was, now))
        if words:
            lines.append((now["path"], "; ".join(words)))
    # layers of one name in one place (the rows of a table) that changed alike are one line
    count = {}
    for line in lines:
        count[line] = count.get(line, 0) + 1
    lines = [(path, what + (f" ({n} layers of this name)" if n > 1 else "")) for (path, what), n in sorted(count.items())]
    return lines, sum(1 for oid in after if oid not in before), sum(1 for oid in before if oid not in after)


def hints(layers: dict) -> list[tuple[str, str]]:
    """Fix on an axis that still carries a least or most size: the editor only asks for
    those on a Fill layer, so the layer was Fill once. Not proof - a size typed in and
    never cleared looks the same - but it is what a flip leaves behind."""
    out = []
    for rec in layers.values():
        for sizing, low, high, axis in (("layoutItemHSizing", "layoutItemMinW", "layoutItemMaxW", "width"),
                                        ("layoutItemVSizing", "layoutItemMinH", "layoutItemMaxH", "height")):
            if rec.get(sizing) == "fix" and (rec.get(low) is not None or rec.get(high) is not None):
                bounds = ", ".join(f"{word} {rec[k]}" for k, word in ((low, "least"), (high, "most")) if rec.get(k) is not None)
                out.append((rec["path"], f"{axis} is Fix, but carries {bounds}: was it Fill?"))
    return sorted(set(out))


def shown(pairs: list[tuple[str, str]]) -> str:
    return "\n".join(f"  {path}\n      {what}" for path, what in pairs)


def snapshots(file_slug: str) -> list[str]:
    if not os.path.isdir(OUT):
        return []
    # only the stamped ones, as save() names them: a file kept under a name of its own
    # (mora02-UI_raw-before-update_...) sorts behind every date and was taken for the latest
    stamped = re.compile(re.escape(file_slug) + r"_\d{6}-\d{6}\.json$")
    return sorted(os.path.join(OUT, n) for n in os.listdir(OUT) if stamped.match(n))


def save(file_slug: str, layers: dict) -> str:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{file_slug}_{time.strftime('%y%m%d-%H%M%S')}.json")
    with open(path, "w") as fh:
        json.dump(layers, fh, indent=0, sort_keys=True)
    return path


def report(a_path: str, b_path: str) -> int:
    with open(a_path) as fa, open(b_path) as fb:
        before, after = json.load(fa), json.load(fb)
    lines, new, gone = flips(before, after)
    print(f"sizing: {os.path.basename(a_path)} -> {os.path.basename(b_path)}")
    print(f"  {len(after)} layers watched, {new} new, {gone} gone (a layer drawn again counts as gone and new)")
    if lines:
        print(f"FLIPPED: {len(lines)} layer(s) are sized differently")
        print(shown(lines))
    else:
        print("no flip: every layer that was there is sized as before")
    return 1 if lines else 0


def compile_findings(file: dict, ref: str, most: int = 12, layers: dict | None = None) -> list[str]:
    """For the compiler (penpot-to-gallery.py), on the file it has just read: take a
    snapshot, and word what flipped since the one before as findings. The hints are
    one line with their number; the list is this script's own `hints`. A compile is
    the moment the drawing is looked at anyway, so a flip is seen then."""
    file_slug = slug(ref)
    # `layers` is handed in where the caller read them before it changed the file in
    # memory: the compiler takes stale spacing tokens off its copy first thing, and a
    # snapshot taken after that says "no token" where Penpot holds one (2026-12-20: the
    # repair took 69 rows for token-less that were not)
    layers = layers if layers is not None else layers_of(file)
    earlier = snapshots(file_slug)
    save(file_slug, layers)
    out = []
    if earlier:
        with open(earlier[-1]) as fh:
            lines, _, _ = flips(json.load(fh), layers)
        out += [f"sizing: {path}: {what} since the last compile - yours, or Penpot's?" for path, what in lines[:most]]
        if len(lines) > most:
            out.append(f"sizing: {len(lines) - most} more layer(s) flipped; scripts/penpot-sizing-check.py {ref} report lists them")
    found = hints(layers)
    if found:
        out.append(f"sizing: {len(found)} Fix layer(s) still carry a least or most size (were they Fill?), e.g. {found[0][0]}; "
                   f"scripts/penpot-sizing-check.py {ref} hints lists them")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="the Penpot file, by name or id")
    ap.add_argument("cmd", nargs="?", default="check", choices=("check", "snapshot", "report", "hints"))
    ap.add_argument("snaps", nargs="*", help="report: two snapshot files to compare")
    args = ap.parse_args()
    file_slug = slug(args.file)

    if args.cmd == "report":
        pair = args.snaps if len(args.snaps) == 2 else snapshots(file_slug)[-2:]
        if len(pair) < 2:
            print("sizing: fewer than two snapshots, nothing to compare")
            return 0
        return report(*pair)

    layers = layers_of(Penpot().file(args.file))
    if args.cmd == "hints":
        found = hints(layers)
        print(f"hints: {len(found)}" + ("" if found else " - no Fix layer carries a least or most size"))
        if found:
            print(shown(found))
        return 0

    earlier = snapshots(file_slug)
    path = save(file_slug, layers)
    print(f"snapshot: {os.path.relpath(path, os.path.join(HERE, '..'))} ({len(layers)} layers)")
    if args.cmd == "snapshot":
        return 0
    if earlier:
        code = report(earlier[-1], path)
    else:
        code = 0
        print("sizing: first snapshot, nothing to compare yet")
    found = hints(layers)
    if found:
        print(f"HINTS: {len(found)} Fix layer(s) carry a least or most size")
        print(shown(found))
    return code


if __name__ == "__main__":
    sys.exit(main())
