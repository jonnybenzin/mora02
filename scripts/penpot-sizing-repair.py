#!/usr/bin/env python3
"""Set layers back to Fill that Penpot flipped to Fix, from a snapshot of the sizing watcher.

Why: up to Penpot 2.19.x, switching a board or frame to "Fit content" corrects the sizing
of ALL its descendants instead of its direct children (update-layout-child takes
get-children-ids, which is recursive; fixed upstream for 2.20 in penpot#13358). One click
high up in a board turns every Fill layer below it to Fix, at every depth, and writes
that as an override into every copy on the way. Nothing in the editor says so. Putting
a hundred layers back by hand is a day's work; the watcher (penpot-sizing-check.py) has
kept what each layer said before.

What it does: for every layer that the snapshot knows as Fill and the file now holds as
Fix (width, height or both), it sets Fill again. In a copy it also takes the sizing
attribute out of the copy's `touched` set when it stands there - the flip put it there,
and without it the copy follows its main again. Nothing else is changed: a layer that
went another way (Fix to Fit, a new layer, a deleted one) is listed and left alone.

This writes into component copies, which the project's rule for API writes forbids as a
habit (CLAUDE.md, Penpot-Writes 2). It is the one exception with a reason: the editor's
own way back, "Reset overrides", also throws away the names and texts a copy carries.
So: look at the list first, try it on one frame (--under), look at the board, then the rest.

Usage:
  penpot-sizing-repair.py FILE --from SNAPSHOT                    show what would be set back
  penpot-sizing-repair.py FILE --from SNAPSHOT --under "comp / vocab / body / content / vocab.target.large"
  penpot-sizing-repair.py FILE --from SNAPSHOT [--under ...] --write

SNAPSHOT is a file name under output/_default/gallery/sizing/ (or a path): the last one
taken BEFORE the flip. A snapshot is taken before every write (Penpot's history panel).
Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402

SNAPSHOTS = os.path.join(HERE, "..", "output", "_default", "gallery", "sizing")
AXES = (("layoutItemHSizing", "~:layout-item-h-sizing", "width"), ("layoutItemVSizing", "~:layout-item-v-sizing", "height"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Set flipped layers back to Fill from a sizing snapshot.")
    ap.add_argument("file")
    ap.add_argument("--from", dest="snapshot", required=True, help="the snapshot before the flip")
    ap.add_argument("--under", default="", help="only layers whose path starts with this")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()

    path = args.snapshot if os.path.exists(args.snapshot) else os.path.join(SNAPSHOTS, args.snapshot)
    before = json.load(open(path, encoding="utf-8"))

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    file = api.file(fid)
    todo, other = [], 0          # (page id, layer id, path, [(transit attr, word)], in a copy, touched after)
    per_frame = collections.Counter()
    for page in P.pages(file):
        t = P.transit_objects(api, fid, page["name"])
        for key, now in t.items():
            lid = key[2:] if key.startswith("~u") else key
            was = before.get(lid)
            if not was or not was.get("path", "").startswith(args.under):
                continue
            axes = [(attr, word) for snap, attr, word in AXES if was.get(snap) == "fill" and now.get(attr) == "~:fix"]
            if any(was.get(snap) != (now.get(attr) or "")[2:] and (attr, word) not in axes and was.get(snap) is not None
                   for snap, attr, word in AXES):
                other += 1
            if not axes:
                continue
            touched = now.get("~:touched")
            names = list(touched[2]) if touched else []
            left = [n for n in names if n not in {attr for attr, _ in axes}]
            todo.append((page["id"], lid, was["path"], axes, bool(now.get("~:shape-ref")), names, left))
            per_frame[" / ".join(was["path"].split(" / ")[:5])] += 1

    if not todo:
        print(f"nothing to set back{' under ' + args.under if args.under else ''}: no layer that the snapshot knows as Fill is Fix now")
        return 0
    for frame, n in sorted(per_frame.items()):
        print(f"{n:>4}  {frame}")
    copies = sum(1 for x in todo if x[4])
    print(f"\n{len(todo)} layers back to Fill ({copies} inside copies, {len(todo) - copies} plain); "
          f"{other} layer(s) changed another way and stay as they are")
    if not args.write:
        for _, _, where, axes, in_copy, _, _ in todo[:12]:
            print(f"   {'copy ' if in_copy else 'plain'} {'+'.join(w for _, w in axes):<12} {where}")
        if len(todo) > 12:
            print(f"   ... and {len(todo) - 12} more")
        print("\n[shown only] --write sets them back")
        return 0

    changes = []
    for pid, lid, _, axes, in_copy, names, left in todo:
        ops = [{"~:type": "~:set", "~:attr": attr, "~:val": "~:fill"} for attr, _ in axes]
        if in_copy and len(left) != len(names):
            ops.append({"~:type": "~:set", "~:attr": "~:touched", "~:val": ("TAG", "set", left) if left else None})
        changes.append({"~:type": "~:mod-obj", "~:id": f"~u{lid}", "~:page-id": f"~u{pid}", "~:operations": ops})
    api.snapshot(fid, "before sizing repair")
    revn = api.update_transit(fid, changes)

    # read back in transit terms: every layer says Fill again on the axes that were set
    bad = 0
    by_page = collections.defaultdict(list)
    for item in todo:
        by_page[item[0]].append(item)
    for page in P.pages(api.file(fid)):
        if page["id"] not in by_page:
            continue
        t = P.transit_objects(api, fid, page["name"])
        for _, lid, where, axes, _, _, left in by_page[page["id"]]:
            now = t.get(f"~u{lid}", {})
            still = list(now["~:touched"][2]) if now.get("~:touched") else []
            if any(now.get(attr) != "~:fill" for attr, _ in axes) or sorted(still) != sorted(left):
                bad += 1
                print(f"   NOT AS EXPECTED: {where}")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(bad) + ' NOT AS EXPECTED'}: {len(todo)} layers, revn {revn}. "
          "Open the board in Penpot and look before going on.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
