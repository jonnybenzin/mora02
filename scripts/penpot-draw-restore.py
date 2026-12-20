#!/usr/bin/env python3
"""Draw frames the way a reference of the file drew them.

Why: Penpot lays a frame out in the editor, as the designer works. A value written
through the API (a margin set back, a part put back) changes what the frame SAYS and
not where its layers ARE: the row says margin 0 and still sits 20 px in, until somebody
touches the frame in the editor - and what the editor then makes of a drawing that was
never laid out in one piece is not always what it was (2026-12-20: headers and footers
stuck out of forms that had been right the day before).

Where the values of a frame are back at what a reference holds, the reference also
holds the right drawing. This script takes it from there: every layer of the frame gets
the place and size it had, moved along by as much as the frame itself has moved since.
Nothing but geometry is written (x, y, width, height, selrect, points, a text's
position data, a path's coordinates).

A frame is drawn again only if it holds exactly the layers it held in the reference
and no size, margin, padding or alignment in it differs from the reference: a frame
changed on purpose since is left to the editor. A gap alone may differ (it is counted
and named): such a frame is drawn as it was, and the editor redraws it by the new gap
the next time it is touched.

    penpot-draw-restore.py FILE --from REFERENCE --under "comp / vocabvariants"            show
    penpot-draw-restore.py FILE --from REFERENCE --under "comp / vocabvariants" --write    do it

--under names a board; the frames drawn again are the ones standing directly in its
`body / content`. Several --under may be given. REFERENCE: see penpot-swap-restore.py.

It writes geometry into component copies. A Penpot version is saved first, and every
layer is read back.

Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402
import penpot_shift as S  # noqa: E402

REFERENCES = os.path.join(HERE, "..", "output", "_default", "gallery", "reference")
GEOMETRY = ("~:x", "~:y", "~:width", "~:height", "~:selrect", "~:points", "~:position-data")
LAYOUT = ("~:layout-item-h-sizing", "~:layout-item-v-sizing", "~:layout-item-margin", "~:layout-padding", "~:layout-gap",
          "~:layout-flex-dir", "~:layout-wrap-type", "~:layout-item-min-w", "~:layout-item-max-w", "~:layout-item-min-h",
          "~:layout-item-max-h", "~:layout-item-align-self", "~:layout-align-items", "~:layout-justify-content", "~:hidden")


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


def rect(shape: dict) -> tuple[float, float, float, float]:
    body = P.transit_body(shape["~:selrect"])
    return body["~:x"], body["~:y"], body["~:width"], body["~:height"]


def plain(value):
    if isinstance(value, tuple) and len(value) == 3 and value[0] == "TAG":
        return plain(value[2])
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return round(value, 2) if isinstance(value, float) else value


def same_layout(attr, a, b) -> bool:
    if attr.endswith("-sizing"):
        return (a or "~:fix") == (b or "~:fix")
    if attr in ("~:layout-item-margin", "~:layout-padding", "~:layout-gap"):
        return all(((a or {}).get(k) or 0) == ((b or {}).get(k) or 0) for k in set(a or {}) | set(b or {}))
    if attr == "~:hidden":
        return bool(a) == bool(b)
    return a == b


def main() -> int:
    ap = argparse.ArgumentParser(description="Draw frames the way a reference of the file drew them.")
    ap.add_argument("file")
    ap.add_argument("--from", dest="reference", required=True)
    ap.add_argument("--under", action="append", required=True, help="a board, e.g. 'comp / vocabvariants' (may be given again)")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()

    ref_path = args.reference if os.path.exists(args.reference) else os.path.join(REFERENCES, args.reference)
    with gzip.open(ref_path, "rt", encoding="utf-8") as fh:
        ref = layers_of(retag(json.load(fh)))
    api = P.Penpot()
    fid = api.resolve_file(args.file)
    now = layers_of(api.file_transit(fid))

    def below(layers, lid):
        out = []
        for kid in layers[lid][1].get("~:shapes") or []:
            if kid in layers:
                out.append(kid)
                out += below(layers, kid)
        return out

    def name(lid):
        return str(now[lid][1].get("~:name"))

    def up(lid):
        return now[lid][1].get("~:parent-id")

    frames = []
    for lid, (_, shape) in now.items():
        content = up(lid)
        if content not in now or name(content) != "content":
            continue
        body = up(content)
        if body not in now or name(body) != "body" or name(up(body)) not in args.under:
            continue
        if "playground" not in name(lid).replace(" ", "").lower():
            frames.append(lid)

    todo, skipped, by_value, moved_frames = [], [], [], 0
    for frame in sorted(frames, key=name):
        if frame not in ref:
            skipped.append(f"{name(frame)}: not in the reference (drawn since)")
            continue
        mine, theirs = [frame] + below(now, frame), [frame] + below(ref, frame)
        if set(mine) != set(theirs):
            skipped.append(f"{name(frame)}: holds other layers than in the reference "
                           f"({len(set(mine) - set(theirs))} new, {len(set(theirs) - set(mine))} gone)")
            continue
        differing = [attr for lid in mine for attr in LAYOUT if not same_layout(attr, now[lid][1].get(attr), ref[lid][1].get(attr))]
        differs = len(differing)
        other = sorted({attr[2:] for attr in differing if attr != "~:layout-gap"})
        if other:
            # a size or a margin changed on purpose since: the reference's drawing is the
            # drawing of other values, and putting it back would undo that change to the eye
            skipped.append(f"{name(frame)}: {', '.join(other)} differ from the reference - touch it in the editor to redraw")
            continue
        here, was = rect(now[frame][1]), rect(ref[frame][1])
        dx, dy = here[0] - was[0], here[1] - was[1]
        writes = []
        for lid in mine:
            old, cur = ref[lid][1], now[lid][1]
            want = {attr: old[attr] for attr in ("~:width", "~:height") if attr in old}
            want.update(S.shifted(old, dx, dy))
            ops = [(attr, val) for attr, val in want.items() if plain(cur.get(attr)) != plain(val)]
            if ops:
                writes.append((lid, ops))
        if writes:
            todo.append((frame, writes))
            moved_frames += 1
            if differs:
                by_value.append(f"{name(frame)}: {differs} layout value(s) differ from the reference")

    layers_n = sum(len(w) for _, w in todo)
    print(f"compared with {os.path.basename(ref_path)}: {len(frames)} frame(s) under {', '.join(args.under)}")
    print(f"\nTO DRAW AGAIN: {moved_frames} frame(s), {layers_n} layer(s) sit elsewhere than in the reference")
    worst = collections.Counter({name(f): len(w) for f, w in todo})
    for frame, n in worst.most_common(12):
        print(f"{n:>5}  {frame}")
    if by_value:
        print(f"\nDRAWN AS THEY WERE, though values differ since ({len(by_value)}; the editor redraws them when touched):")
        for line in by_value[:8]:
            print(f"   {line}")
        if len(by_value) > 8:
            print(f"   ... and {len(by_value) - 8} more")
    if skipped:
        print(f"\nLEFT ALONE: {len(skipped)} frame(s)")
        for line in skipped[:12]:
            print(f"   {line}")
    if not todo:
        print("\nnothing to draw again")
        return 0
    if not args.write:
        print("\n[shown only] --write draws them again")
        return 0

    changes = []
    for _, writes in todo:
        for lid, ops in writes:
            changes.append({"~:type": "~:mod-obj", "~:id": lid, "~:page-id": now[lid][0],
                            "~:operations": [{"~:type": "~:set", "~:attr": attr, "~:val": val, "~:ignore-touched": True}
                                             for attr, val in ops]})
    api.snapshot(fid, "before draw restore")
    revn = 0
    for start in range(0, len(changes), 4000):   # one request stays small enough for the server
        revn = api.update_transit(fid, changes[start:start + 4000])

    after, bad = layers_of(api.file_transit(fid)), 0
    for frame, writes in todo:
        wrong = sum(1 for lid, ops in writes for attr, val in ops if plain(after[lid][1].get(attr)) != plain(val))
        if wrong:
            bad += 1
            print(f"   NOT AS EXPECTED: {name(frame)} ({wrong} value(s))")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(bad) + ' FRAME(S) NOT AS EXPECTED'}: {layers_n} layers in {moved_frames} frames, revn {revn}. "
          "Open the board in Penpot and look.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
