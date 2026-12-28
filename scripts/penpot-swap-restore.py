#!/usr/bin/env python3
"""Put back the swapped parts of copies that Penpot replaced by the main's own.

Why: a copy may hold another component in the place of one of its main's parts - the
option of a radio row that is preselected is `select-radio-option.default.on` where the
row's main has `...off`. Penpot notes such a swap on the part (`swap-slot-<id>` in its
`touched`). A swap made through the API carried no such note, and when Penpot brought
the copies in line with their mains (2026-12-19, after a token was saved) it built the
main's own part there again: a new layer, text "Label", not selected. 93 parts in 60
places of the form board went that way; what a designer had written into them was gone
with the layers.

What is not in the file any more cannot be worked out from it. This script takes the
parts from a full copy of the file as it was before (a reference, see below) and puts
them back, in the place and the order they had, moved along if their parent has moved
since. Each part gets the swap note it lacked, so the next sync leaves it alone.

A place is taken only where the picture is unmistakable:
  - the parent is in both files and is a copy,
  - every part that is gone was a swap (it pointed at something that is not a part of
    the parent's main), every part that is new is the main's own, and they are as many.
Anything else (a menu drawn anew, a row deleted on purpose) is listed and left alone.

    penpot-swap-restore.py FILE --from REFERENCE            show what would be put back
    penpot-swap-restore.py FILE --from REFERENCE --write    do it (a Penpot version is saved first)

REFERENCE is the transit dump of the file at a good moment (`*.transit.json.gz`, a file
name under output/_default/gallery/reference/ or a path). Penpot does not lay out what
a script adds: a part sits exactly right where its parent has the size it had, and is
drawn by its old place elsewhere until the frame is touched in the editor - the script
says how many of each.

It deletes and adds layers inside component copies. That is what the project's rule
for API writes forbids as a habit; here every layer added is one the file held before,
with its own id, a Penpot version is saved before the write, and the result is read
back in transit terms.

Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import copy
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402
import penpot_shift as S  # noqa: E402

REFERENCES = os.path.join(HERE, "..", "output", "_default", "gallery", "reference")


def retag(x):
    """A transit tree that went through JSON: tagged values are lists again, make them tuples."""
    if isinstance(x, list):
        if len(x) == 3 and x[0] == "TAG" and isinstance(x[1], str):
            return ("TAG", x[1], retag(x[2]))
        return [retag(i) for i in x]
    if isinstance(x, dict):
        return {k: retag(v) for k, v in x.items()}
    return x


def layers_of(tree) -> dict:
    """{`~u<id>`: (page id as `~u..`, shape body)} of every page of a decoded transit file."""
    data = P.transit_body(P.transit_body(tree)["~:data"])
    out = {}
    for pid, page in P.transit_body(data["~:pages-index"]).items():
        for key, shape in P.transit_body(page)["~:objects"].items():
            out[key] = (pid, P.transit_body(shape))
    return out


def text_of(layers: dict, lid: str) -> list[str]:
    out = []
    shape = layers[lid][1]
    if shape.get("~:type") == "~:text":
        words = []

        def walk(node):
            if isinstance(node, dict):
                if "~:text" in node:
                    words.append(str(node["~:text"]))
                for v in node.values():
                    walk(v)
            elif isinstance(node, (list, tuple)):
                for v in node:
                    walk(v)
        walk(shape.get("~:content"))
        out.append("".join(words))
    for kid in reversed(shape.get("~:shapes") or []):
        if kid in layers:
            out += text_of(layers, kid)
    return out


def origin(shape: dict) -> tuple[float, float, float, float]:
    rect = P.transit_body(shape["~:selrect"])
    return rect["~:x"], rect["~:y"], rect["~:width"], rect["~:height"]


# what says where a layer stands and how it is wired, not how it looks
WIRING = {"~:id", "~:parent-id", "~:frame-id", "~:shapes", "~:touched", "~:shape-ref", "~:x", "~:y", "~:selrect",
          "~:points", "~:transform", "~:transform-inverse", "~:position-data", "~:remote-synced", "~:content"}


def same_look(a: dict, aid: str, b: dict, bid: str) -> bool:
    """Two layers and all below them look alike: same component, text, values. A rounding
    in a measure (30.00004 for 30) is no difference; a path or text body is judged by the
    component and the words, its points move with the place."""
    if aid not in a or bid not in b or text_of(a, aid) != text_of(b, bid):
        return False
    one, two = a[aid][1], b[bid][1]
    for key in (set(one) | set(two)) - WIRING:
        x, y = one.get(key), two.get(key)
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x - y) < 0.01:
            continue
        if x != y:
            return False
    under, over = list(one.get("~:shapes") or []), list(two.get("~:shapes") or [])
    return len(under) == len(over) and all(same_look(a, i, b, j) for i, j in zip(under, over))


def main() -> int:
    ap = argparse.ArgumentParser(description="Put back swapped parts that Penpot replaced by the main's own.")
    ap.add_argument("file")
    ap.add_argument("--from", dest="reference", required=True, help="transit dump of the file at a good moment")
    ap.add_argument("--under", default="", help="only places whose path starts with this")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()

    ref_path = args.reference if os.path.exists(args.reference) else os.path.join(REFERENCES, args.reference)
    with gzip.open(ref_path, "rt", encoding="utf-8") as fh:
        ref_tree = retag(json.load(fh))
    ref = layers_of(ref_tree)
    ref_file = P.transit_body(ref_tree).get("~:id")
    api = P.Penpot()
    fid = api.resolve_file(args.file)
    now = layers_of(api.file_transit(fid))

    def kids(layers, lid):
        return list(layers[lid][1].get("~:shapes") or [])

    def below(layers, lid):
        out = []
        for kid in kids(layers, lid):
            if kid in layers:
                out.append(kid)
                out += below(layers, kid)
        return out

    def path(layers, lid):
        names = []
        while lid in layers:
            shape = layers[lid][1]
            names.append(str(shape.get("~:name")))
            up = shape.get("~:parent-id")
            if up == lid or up is None:
                break
            lid = up
        return " / ".join(reversed(names[:-1]))

    places, left = [], []
    for parent in ref:
        if parent not in now:
            continue
        gone = [k for k in kids(ref, parent) if k not in now]
        if not gone:
            continue
        where = path(now, parent)
        if not where.startswith(args.under) or "playground" in where.replace(" ", "").lower():
            continue
        new = [k for k in kids(now, parent) if k not in ref]
        main_ref = now[parent][1].get("~:shape-ref")
        if not main_ref or main_ref not in now:
            left.append(f"{where}: {len(gone)} part(s) gone, the parent is no copy - left alone")
            continue
        main_parts = set(kids(now, main_ref))
        swaps = [k for k in gone if ref[k][1].get("~:shape-ref") not in main_parts]
        own = [k for k in new if now[k][1].get("~:shape-ref") in main_parts]
        if not (len(swaps) == len(gone) == len(new) == len(own)):
            left.append(f"{where}: {len(gone)} gone ({len(swaps)} of them swaps), {len(new)} new ({len(own)} the main's own) - left alone")
            continue
        # The main has parts there it did not have at the good moment: it was drawn anew on
        # purpose and the copy follows it. Without this the 14 redrawn port symbols stopped
        # every compile as "damage", and a repair would have brought the old ones back (2026-12-28).
        if any(now[k][1]["~:shape-ref"] not in ref for k in own):
            left.append(f"{where}: the main itself was drawn anew since - left alone")
            continue
        # which part of the main each swap stood for: the main's own part that Penpot
        # built in its place sits at the same position in the list
        order_ref, order_now = kids(ref, parent), kids(now, parent)
        if len(order_ref) != len(order_now) or any(a != b for a, b in zip(order_ref, order_now) if a in now and b in ref):
            left.append(f"{where}: the order of the parts changed - left alone")
            continue
        slots = {g: now[order_now[order_ref.index(g)]][1]["~:shape-ref"] for g in gone}
        if any(order_now[order_ref.index(g)] not in new for g in gone):
            left.append(f"{where}: a swap and its replacement do not sit in the same place - left alone")
            continue
        # the main now holds by itself what had been swapped in: the same component stands there
        # and looks the same, there is nothing to put back
        there = {g: order_now[order_ref.index(g)] for g in gone}
        if all(ref[g][1].get("~:component-id") and ref[g][1].get("~:component-id") == now[n][1].get("~:component-id")
               and same_look(ref, g, now, n) for g, n in there.items()):
            left.append(f"{where}: the same component stands there again - left alone")
            continue
        used = collections.Counter(now[k][1].get("~:shape-ref") for k in new)
        if any(n > 1 for n in used.values()):
            left.append(f"{where}: two new parts stand for the same part of the main - left alone")
            continue
        was, here = origin(ref[parent][1]), origin(now[parent][1])
        exact = abs(was[2] - here[2]) < 0.6 and abs(was[3] - here[3]) < 0.6 and all(
            abs(origin(now[k][1])[0] - origin(ref[k][1])[0] - (here[0] - was[0])) < 0.6
            and abs(origin(now[k][1])[1] - origin(ref[k][1])[1] - (here[1] - was[1])) < 0.6
            for k in order_now if k in ref)
        places.append({"parent": parent, "where": where, "gone": gone, "new": new, "slots": slots,
                       "dx": here[0] - was[0], "dy": here[1] - was[1], "exact": exact, "order": order_ref})

    parts = sum(len(p["gone"]) for p in places)
    exact = sum(1 for p in places if p["exact"])
    print(f"compared with {os.path.basename(ref_path)}")
    print(f"\nSWAPS UNDONE: {parts} part(s) in {len(places)} place(s) to put back "
          f"({exact} place(s) sit as they sat, {len(places) - exact} have moved: the parts come back, the drawing follows when the frame is touched)")
    frames = collections.Counter(" / ".join(p["where"].split(" / ")[:4]) for p in places)
    for frame, n in sorted(frames.items()):
        print(f"{n:>4}  {frame}")
    for p in sorted(places, key=lambda p: p["where"])[:60]:
        back = [" ".join(t for t in text_of(ref, g) if t) or str(ref[g][1].get("~:name")) for g in p["gone"]]
        there = [" ".join(t for t in text_of(now, n) if t) or str(now[n][1].get("~:name")) for n in p["new"]]
        tail = " / ".join(p["where"].split(" / ")[3:])
        print(f"   {tail}\n         {', '.join(there)}  ->  {', '.join(back)}" + ("" if p["exact"] else "   (moved)"))
    if len(places) > 60:
        print(f"   ... and {len(places) - 60} more")
    if left:
        print(f"\nLEFT ALONE: {len(left)} place(s) that do not look like an undone swap")
        for line in left[:20]:
            print(f"   {line}")
    if not places:
        print("\nnothing to put back")
        return 0

    # nothing else in the file may point at a layer that is deleted here
    doomed = set()
    for p in places:
        for n in p["new"]:
            doomed |= {n, *below(now, n)}
    pointing = [lid for lid, (_, shape) in now.items() if shape.get("~:shape-ref") in doomed and lid not in doomed]
    if pointing:
        print(f"\nSTOP: {len(pointing)} layer(s) elsewhere are copies of a part that would be deleted, e.g. {path(now, pointing[0])}")
        return 2
    if not args.write:
        print("\n[shown only] --write puts them back")
        return 0

    changes, expect = [], []
    for p in places:
        page = now[p["parent"]][0]
        for n in p["new"]:
            for lid in reversed([n] + below(now, n)):   # children before their parent
                changes.append({"~:type": "~:del-obj", "~:id": lid, "~:page-id": page})
        for g in p["gone"]:
            for lid in [g] + below(ref, g):             # a parent before its children
                body = copy.deepcopy(ref[lid][1])
                body.update(S.shifted(body, p["dx"], p["dy"]))
                if "~:shapes" in body:
                    body["~:shapes"] = []               # Penpot fills the list as the children are added
                # A part says in which file its main lives. Put back into a copy of the
                # file (a probe), it must name the copy: left at the reference's own id it
                # points at a file that is no library of this one, Penpot finds no main,
                # and the part is laid out wrong (seen on the first probe, 2026-12-20).
                if ref_file and body.get("~:component-file") == ref_file:
                    body["~:component-file"] = f"~u{fid}"
                if lid == g:
                    touched = body.get("~:touched")
                    names = [n for n in (touched[2] if touched else []) if not n.startswith("~:swap-slot-")]
                    body["~:touched"] = ("TAG", "set", sorted(names + [f"~:swap-slot-{p['slots'][g][2:]}"]))
                changes.append({"~:type": "~:add-obj", "~:id": lid, "~:page-id": page, "~:frame-id": body["~:frame-id"],
                                "~:parent-id": body["~:parent-id"], "~:obj": body})
            expect.append((g, p["parent"], ref[g][1].get("~:shapes") or [], text_of(ref, g), p["slots"][g]))
        changes.append({"~:type": "~:mod-obj", "~:id": p["parent"], "~:page-id": page,
                        "~:operations": [{"~:type": "~:set", "~:attr": "~:shapes", "~:val": p["order"], "~:ignore-touched": True}]})
    api.snapshot(fid, "before swap restore")
    revn = api.update_transit(fid, changes)

    after, bad = layers_of(api.file_transit(fid)), 0
    for p in places:
        wrong = kids(after, p["parent"]) != p["order"] or any(n in after for n in p["new"])
        for g in p["gone"]:
            touched = after.get(g, (None, {}))[1].get("~:touched")
            wrong = (wrong or g not in after or after[g][1].get("~:parent-id") != p["parent"]
                     or text_of(after, g) != text_of(ref, g)
                     or f"~:swap-slot-{p['slots'][g][2:]}" not in (touched[2] if touched else [])
                     or kids(after, g) != kids(ref, g))
        if wrong:
            bad += 1
            print(f"   NOT AS EXPECTED: {p['where']}")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(bad) + ' NOT AS EXPECTED'}: {parts} parts in {len(places)} places, revn {revn}. "
          "Open the board in Penpot and look.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
