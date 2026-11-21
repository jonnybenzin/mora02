#!/usr/bin/env python3
"""Write the board `tok / motion` on page "00 tokens": every motion, scale and
alpha token, by the type it belongs to.

Why: these tokens are applied to no shape. Penpot has no property for a duration
or a hover scale, so a token works for a type because of its NAME
(motion.<type>.<aspect>, scale.<type>.<state>, alpha.<type>.<state>) and the
compiler reads it from there. Nothing in the Design panel shows them; whoever
clicks a trigger cannot see that it has a motion token at all. This board is the
place to look: one block per type, each line naming the token, what it points to
and the value that comes out.

The table is a transcript, not a binding - a text layer cannot show a token's
value. So it is generated, never typed, and the gallery compiler reports when a
line no longer matches its token (penpot-to-gallery.py, motion_board_findings).
Run this script again after changing such a token.

What it writes, and nothing else:
  first run   a copy of the template board (`tok / radius`: header, body with
              content and copy) named `tok / motion`, below the lowest token
              board, with its own headline and description
  every run   the frame `token list` inside `content`, replaced as a whole;
              each line is a text layer named `row <token>`

Every write takes a snapshot first (Penpot history panel).

Usage:
  penpot-motion-board.py FILE          write
  penpot-motion-board.py FILE --dry    print the table, write nothing
"""

import argparse
import copy
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import penpot_api as P  # noqa: E402

PAGE = "00 tokens"
BOARD = "tok / motion"
TEMPLATE = "tok / radius"      # a board in the style-guide layout to copy the furniture from
LIST = "token list"
LABEL_FROM = ("tok / spacing", "label space.000")   # a small label whose text style the rows take
HEADS = {"motion": " ms", "scale": "", "alpha": ""}   # token family -> unit behind the value
PITCH, COL_W, COLS, INDENT = 18, 300, 4, 12
ROOT = "~u00000000-0000-0000-0000-000000000000"

COPY = [   # (subhead, paragraphs) in visual order
    ("What is on this page", [
        "Every motion, scale and alpha token, by the type it belongs to. None of them has a field in the Design panel: "
        "a token works for a type because of its name, motion.<type>.<aspect>."]),
    ("What can be edited and how", [
        "Edit the values in the Tokens tab, in the sets motion, scale and alpha. A type's line points to a base value; "
        "change the base to change every type at once, or point the line to another base.",
        "This table is a transcript. After changing a token, run scripts/penpot-motion-board.py again; "
        "until then the compiler reports the lines that no longer match."]),
    ("Which code it edits", [
        "apps/pilot/ui/css/tokens.css", "search for: --motion-", "search for: --scale-", "search for: --alpha-",
        "Written by scripts/tokens-to-css.py and never edited by hand."]),
    ("Where to find it in the gallery", [
        "http://mora02.local:8092/pilot/gallery.html",
        "Hover, press and switch the primitives there to see the timings."]),
]


def number(v) -> str:
    """A value as the board and the compiler's check both write it."""
    return f"{float(v):g}"


def table(lookup: dict) -> list[tuple[str, list[tuple[str, str]]]]:
    """[(block title, [(layer name, text)])]: base values first, then one block per type."""
    blocks = []
    for head, unit in HEADS.items():
        groups = {}
        for name in lookup:
            parts = name.split(".")
            if parts[0] == head and len(parts) >= 2:
                groups.setdefault(parts[1] if len(parts) > 2 else "", []).append(name)
        literal = lambda n: not str(lookup[n]["$value"]).startswith("{")   # noqa: E731
        # a group of plain numbers is a ladder of base values (scale.lg.*), not a type
        base = sorted(n for g, names in groups.items() if g == "" or all(literal(n) for n in names) for n in names)
        rows = [(f"row {n}", f"{n.split('.', 1)[1]}  ·  {number(lookup[n]['$value'])}{unit}") for n in base]
        blocks.append((f"{head}: base values", rows))
        for g in sorted(g for g, names in groups.items() if g and not all(literal(n) for n in names)):
            rows = []
            for n in sorted(groups[g]):
                raw = str(lookup[n]["$value"])
                points_to = f"{raw[1:-1]}  ·  " if raw.startswith("{") else ""
                rows.append((f"row {n}", f"{n.split('.', 2)[2]}  ·  {points_to}{number(P.resolve(raw, lookup))}{unit}"))
            blocks.append((f"{head}.{g}", rows))
    return blocks


def columns(blocks) -> list[list]:
    """Blocks poured into COLS columns of equal length; a block is never split."""
    total = sum(len(rows) + 2 for _, rows in blocks)
    limit, cols, used = -(-total // COLS) + 2, [[]], 0
    for block in blocks:
        size = len(block[1]) + 2          # title + rows + one empty line
        if used and used + size > limit and len(cols) < COLS:
            cols.append([])
            used = 0
        cols[-1].append(block)
        used += size
    return cols


def set_text(shape: dict, lines: list[str], fill: str | None = None) -> None:
    """Replace a text layer's words, one paragraph per line, keeping its style."""
    pset = shape["~:content"]["~:children"][0]
    tpl = pset["~:children"][0]
    paras = []
    for line in lines:
        para = copy.deepcopy(tpl)
        para["~:key"] = str(random.randint(10000, 99999))
        leaf = copy.deepcopy(tpl["~:children"][0])
        leaf["~:text"] = line
        para["~:children"] = [leaf]
        if fill:
            for node in (para, leaf):
                node["~:fills"] = [{"~:fill-color": fill, "~:fill-opacity": 1}]
        paras.append(para)
    pset["~:children"] = paras
    shape.pop("~:position-data", None)   # the laid-out old words; the editor lays the new ones out


def move(shape: dict, dx: float, dy: float) -> None:
    for k, d in (("~:x", dx), ("~:y", dy)):
        if isinstance(shape.get(k), (int, float)):
            shape[k] += d
    sel = shape.get("~:selrect")
    if sel:
        body = dict(sel[2])
        for k, d in (("~:x", dx), ("~:x1", dx), ("~:x2", dx), ("~:y", dy), ("~:y1", dy), ("~:y2", dy)):
            body[k] += d
        shape["~:selrect"] = ("TAG", sel[1], body)
    if shape.get("~:points"):
        shape["~:points"] = [("TAG", p[1], {"~:x": p[2]["~:x"] + dx, "~:y": p[2]["~:y"] + dy}) for p in shape["~:points"]]


def resize(shape: dict, h: float) -> dict:
    """Geometry attributes of an unrotated frame at a new height."""
    return P.t_geom(shape["~:x"], shape["~:y"], shape["~:width"], h)


def find(t: dict, parent: dict, name: str) -> dict | None:
    return next((t[c] for c in parent.get("~:shapes") or [] if t[c]["~:name"] == name), None)


def clone_board(t: dict, template: dict, dy: float) -> list[dict]:
    """The template's furniture as new shapes, `dy` lower: everything but what its
    `content` holds. Parents come before their children."""
    content = find(t, find(t, template, "body"), "content")
    ids, out = {}, []

    def walk(o):
        ids[o["~:id"]] = P.t_uuid()
        n = copy.deepcopy(o)
        n["~:id"] = ids[o["~:id"]]
        for k in ("~:parent-id", "~:frame-id"):
            n[k] = ids.get(o.get(k), o.get(k))
        n["~:shapes"] = []                 # add-obj appends each child to its parent
        n.pop("~:position-data", None)
        move(n, 0, dy)
        out.append(n)
        if o["~:id"] != content["~:id"]:
            for c in o.get("~:shapes") or []:
                walk(t[c])

    walk(template)
    if not out[0].get("~:shapes"):
        for n in out:                      # plain shapes carry no list at all
            if n["~:type"] not in ("~:frame", "~:group"):
                n.pop("~:shapes", None)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    file = api.file(fid)
    lookup = P.token_lookup(file)
    cols = columns(table(lookup))
    rows_high = max(sum(len(rows) + 2 for _, rows in col) for col in cols) - 1
    if args.dry:
        for i, col in enumerate(cols):
            for title, rows in col:
                print(f"[{i}] {title}")
                for name, text in rows:
                    print(f"[{i}]     {text:<44} <- {name}")
        print(f"{sum(len(r) for c in cols for _, r in c)} tokens, {len(cols)} columns, {rows_high} lines high")
        return

    page = P.page_by_name(file, PAGE)
    if page is None:
        sys.exit(f"page {PAGE!r} missing")
    pid = page["id"]
    t = P.transit_objects(api, fid, PAGE)
    boards = [o for o in t.values() if o.get("~:type") == "~:frame" and o.get("~:parent-id") == ROOT and o["~:id"] != ROOT]
    by_name = {o["~:name"]: o for o in boards}
    label_board = by_name.get(LABEL_FROM[0])
    label0 = next((o for o in t.values() if o.get("~:name") == LABEL_FROM[1] and o.get("~:type") == "~:text"), None) if label_board else None
    if label0 is None:
        sys.exit(f"no text layer {LABEL_FROM[1]!r} on {LABEL_FROM[0]!r} to take the row style from")
    ink = {k: P.resolve(lookup[k]["$value"], lookup) for k in ("ink.primary", "ink.secondary")}

    changes, shapes = [], []
    board = by_name.get(BOARD)
    if board is None:
        template = by_name.get(TEMPLATE)
        if template is None:
            sys.exit(f"no board {TEMPLATE!r} on {PAGE!r} to copy the layout from")
        lowest = max(o["~:y"] + o["~:height"] for o in boards if o["~:name"].replace(" ", "").startswith("tok/"))
        shapes = clone_board(t, template, lowest + 64 - template["~:y"])
        local = {o["~:id"]: o for o in shapes}
        kids = lambda parent, name: next(o for o in shapes if o["~:parent-id"] == parent["~:id"] and o["~:name"] == name)  # noqa: E731
        board = shapes[0]
        board["~:name"] = BOARD
        header, body = kids(board, "header"), kids(board, "body")
        content, copy_frame = kids(body, "content"), kids(body, "copy")
        set_text(next(o for o in shapes if o["~:parent-id"] == header["~:id"] and o["~:type"] == "~:text"), ["motion"])
        # the template's copy column in visual order (Penpot stores flex children bottom-up)
        tpl_copy = find(t, find(t, template, "body"), "copy")
        order = [local_id for local_id in (o["~:id"] for o in shapes if o["~:parent-id"] == copy_frame["~:id"])]
        layers = [local[i] for i in reversed(order)] if len(order) == len(tpl_copy["~:shapes"]) else []
        if len(layers) != 8:
            sys.exit(f"the copy column of {TEMPLATE!r} has {len(layers)} text layers, expected 8 (4 subheads, 4 bodies)")
        for i, (subhead, paras) in enumerate(COPY):
            set_text(layers[i * 2], [subhead])
            set_text(layers[i * 2 + 1], paras)
        fresh = True
    else:
        body = find(t, board, "body")
        content = find(t, body, "content")
        old = find(t, content, LIST)
        if old:                            # the list is this script's own: children first, then the frame
            changes += [{"~:type": "~:del-obj", "~:id": c, "~:page-id": f"~u{pid}"} for c in old.get("~:shapes") or []]
            changes.append({"~:type": "~:del-obj", "~:id": old["~:id"], "~:page-id": f"~u{pid}"})
        fresh = False

    # the list: a plain frame, every line where it is put
    pad = content["~:layout-padding"]
    x0, y0 = content["~:x"] + pad["~:p4"], content["~:y"] + pad["~:p1"]
    height = rows_high * PITCH
    frame = P.t_frame(LIST, x0, y0, COLS * COL_W, height, content["~:id"], h_sizing="fix", v_sizing="fix")
    for k in [k for k in frame if k.startswith("~:layout") and not k.startswith("~:layout-item-")]:
        frame.pop(k)
    rows = [frame]

    def line(name, text, x, y, colour, token):
        o = copy.deepcopy(label0)
        o.update({"~:id": P.t_uuid(), "~:name": name, "~:parent-id": frame["~:id"], "~:frame-id": frame["~:id"],
                  **P.t_geom(x0 + x, y0 + y, COL_W - 20 - (x % COL_W), 15),
                  "~:applied-tokens": {"~:typography": "typo.meta", "~:fill": token}})
        set_text(o, [text], colour)
        rows.append(o)

    for ci, col in enumerate(cols):
        y = 0
        for title, block in col:
            line(f"group {title}", title, ci * COL_W, y, ink["ink.primary"], "ink.primary")
            y += PITCH
            for name, text in block:
                line(name, text, ci * COL_W + INDENT, y, ink["ink.secondary"], "ink.secondary")
                y += PITCH
            y += PITCH

    # the containers hug their content: a longer list makes content, body and board taller
    content_h = pad["~:p1"] + height + pad["~:p3"]
    copy_h = (kids(body, "copy") if fresh else find(t, body, "copy"))["~:height"]
    bpad = body["~:layout-padding"]
    body_h = bpad["~:p1"] + max(content_h, copy_h) + bpad["~:p3"]
    board_h = board["~:height"] + (body_h - body["~:height"])
    if fresh:
        for o, h in ((content, content_h), (body, body_h), (board, board_h)):
            o.update(resize(o, h))
        changes += P.t_add(shapes + rows, pid)
    else:
        changes += P.t_add(rows, pid)
        for o, h in ((content, content_h), (body, body_h), (board, board_h)):
            geom = resize(o, h)
            changes.append(P.t_set(o["~:id"], pid, height=h, selrect=geom["~:selrect"], points=geom["~:points"]))

    api.snapshot(fid, "before tok / motion")
    revn = api.update_transit(fid, changes)
    print(f"{'created' if fresh else 'refreshed'} {BOARD}: {len(rows) - 1} lines in {len(cols)} columns, revn {revn}")


if __name__ == "__main__":
    main()
