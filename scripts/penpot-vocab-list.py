#!/usr/bin/env python3
"""Write a vocabulary's work list onto the board `comp / vocabvariants` in Penpot.

Why: a form is built by placing row copies and naming each after the parameter it
sets (`row-text-fourth.default (seed)`); the compiler takes the bracket literally and
checks it against the vocabulary. Looking the names up in vocab.py for 42 vocabularies
is where typos come from. This puts the names on the board, one column per vocabulary,
at the place where its forms get built: the frame name of the form, then one line per
parameter with the layer name to give its row, split into main area and advanced.
Below that the same for the slash-command face of the vocabulary.

Which KIND of row a parameter gets is a proposal derived from its type (see
`row_for`); the designer may take another kind or another ratio - only the bracket
has to stay as written.

The list is a frame named `playground list (<op>)`: the compiler and the watchers
skip `playground` frames, so it is never compiled and reports nothing. The script
only ever touches frames of that name (a second run replaces the op's list).

Usage:
  penpot-vocab-list.py music.generate --column 2            show the list, write nothing
  penpot-vocab-list.py music.generate --column 2 --write    write it to the board
  penpot-vocab-list.py --all                                which vocabulary goes into which column
  penpot-vocab-list.py --all --write                        every list, in one write

`--all` keeps the columns that are taken (FIRST) and fills the rest: the vocabularies
with many parameters first, then the small ones, those of one family side by side - the
forms that are alike get built in one go at the end.

Columns count from 0; column 0 and 1 hold the forms that were there first.
Setup and auth: see penpot_api.py.
"""

import argparse
import copy
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
import penpot_api as P  # noqa: E402
from mora02_core.pipeline import vocab  # noqa: E402

PAGE, BOARD = "02 components", "comp / vocabvariants"
COL_PITCH, COL_LEFT, TOP = 612, 96, 24     # the pitch and left edge the first two forms stand on
WIDTH, NOTE_X, PITCH = 580, 300, 16        # a list's width, where the notes start, line height
FLOW, COMMAND = "vocab.default.large", "vocab.default.command"
FIRST = ("clip.generate", "image.generate", "music.generate")   # the columns their forms stand in already
SMALL = 3   # up to this many parameters a vocabulary counts as small


def row_for(p, face: str) -> str:
    """The row kind proposed for a parameter. `face` is "flow" or "command".

    A parameter that can take the result of a step gets the source row in a flow; a
    slash command has no step above it, so there it is a text area (text) or a drop
    field (a file). A slider is for a dial one turns by feel - a strength, a weight, a
    temperature: a fractional number with a declared range. Whole numbers (a duration,
    steps, a count) are never sliders (user 2026-12-08): stepped when they have a start
    or a range, a plain line when they have neither (a seed is typed, not stepped)."""
    if p.takes:
        if face == "flow":
            return "row-source-fourth"
        return "row-textarea-fourth" if p.takes in ("text", "any") else "row-drop-fourth"
    if p.type == "bool":
        return "row-toggle-fourth"
    if p.choices:
        return "row-radio-fourth" if len(p.choices) <= 4 else "row-pulldown-half"
    ranged = p.min is not None and p.max is not None
    if ranged and p.type != "int":
        return "row-slider-third"
    if p.type == "int" and (ranged or p.default not in (None, "")):
        return "row-value-half"
    return "row-text-fourth"


def note_for(p) -> str:
    bits = []
    if p.takes:
        bits.append(f"takes {p.takes}")
    elif p.choices:
        bits.append(f"{len(p.choices)} options")
    else:
        ranged = p.min is not None or p.max is not None
        bits.append({"int": "whole number", "bool": "on / off"}.get(p.type, "number" if ranged else "text"))
    if p.default not in (None, ""):
        bits.append(f"starts on {p.default}{' ' + p.unit if p.unit else ''}")
    if p.min is not None or p.max is not None:
        bits.append(f"{'' if p.min is None else p.min}..{'' if p.max is None else p.max}")
    if p.required:
        bits.append("required")
    return " · ".join(bits)


def lines_for(op) -> list[tuple[str, str, str]]:
    """(kind, text, note): kind is head | name | plain | gap."""
    main = [p for p in op.params if not p.advanced]
    adv = [p for p in op.params if p.advanced]
    reads = "nothing" if op.consumes == "none" else op.input_type + (" (optional)" if op.consumes_optional else "")
    out = [("head", f"{op.label}  ·  {op.name}", ""),
           ("plain", f"group {op.group}  ·  in: {reads}  ·  out: {op.output_type}", ""),
           ("gap", "", "")]

    def face(title, frame, which, tail):
        out.append(("head", title, ""))
        out.append(("name", f"{frame} ({op.name})", "name of the form's frame"))
        out.append(("plain", "rows in panel / cols / col:" if main else "no rows in the main area", ""))
        out.extend(("name", f"{row_for(p, which)}.default ({p.name})", note_for(p)) for p in main)
        if adv:
            out.append(("plain", "rows in form-expander.default.open:", ""))
            out.extend(("name", f"{row_for(p, which)}.default ({p.name})", note_for(p)) for p in adv)
        out.extend(tail)
        out.append(("gap", "", ""))

    face("FLOW FORM", FLOW, "flow", [])
    face("SLASH COMMAND", COMMAND, "command",
         [("plain", "last row, no bracket:", ""),
          ("name", "row-trigger-full.default", "Generate, Add to bucket"),
          ("plain", "no ports, no source rows", "")])
    out.append(("plain", "another start: write it behind the name, e.g. (duration=45)", ""))
    return out


def set_text(shape: dict, text: str, fill: str) -> None:
    """One line of words in a cloned text layer, keeping its style."""
    pset = shape["~:content"]["~:children"][0]
    para = copy.deepcopy(pset["~:children"][0])
    para["~:key"] = str(random.randint(10000, 99999))
    leaf = copy.deepcopy(para["~:children"][0])
    leaf["~:text"] = text
    for node in (para, leaf):
        node["~:fills"] = [{"~:fill-color": fill, "~:fill-opacity": 1}]
    para["~:children"] = [leaf]
    pset["~:children"] = [para]
    shape.pop("~:position-data", None)   # the laid-out old words; the editor lays the new ones out


def find(t: dict, parent: dict, name: str) -> dict | None:
    return next((t[c] for c in parent.get("~:shapes") or [] if t[c]["~:name"] == name), None)


def columns() -> list:
    """Every vocabulary in the order of its column (see the module text)."""
    rest = [op for op in vocab.all_ops() if op.name not in FIRST]
    big = sorted((op for op in rest if len(op.params) > SMALL), key=lambda op: (-len(op.params), op.name))
    small = sorted((op for op in rest if len(op.params) <= SMALL), key=lambda op: (op.bucket, op.name))
    return [vocab.get_op(name) for name in FIRST] + big + small


def list_changes(op, column: int, t: dict, pid: str, content: dict, label0: dict, ink: dict) -> tuple[list, int]:
    """The changes that put one vocabulary's list into its column, and how many lines it has."""
    lines = lines_for(op)
    name = f"playground list ({op.name})"
    changes = []
    old = find(t, content, name)
    if old:   # this script's own frame from an earlier run: children first, then the frame
        changes += [{"~:type": "~:del-obj", "~:id": c, "~:page-id": f"~u{pid}"} for c in old.get("~:shapes") or []]
        changes.append({"~:type": "~:del-obj", "~:id": old["~:id"], "~:page-id": f"~u{pid}"})

    x0, y0 = content["~:x"] + COL_LEFT + column * COL_PITCH, content["~:y"] + TOP
    frame = P.t_frame(name, x0, y0, WIDTH, len(lines) * PITCH, content["~:id"], h_sizing="fix", v_sizing="fix")
    for k in [k for k in frame if k.startswith("~:layout") and not k.startswith("~:layout-item-")]:
        frame.pop(k)   # a plain frame: every line stays where it is put
    shapes = [frame]

    def line(layer, text, x, y, w, token):
        o = copy.deepcopy(label0)
        o.update({"~:id": P.t_uuid(), "~:name": layer, "~:parent-id": frame["~:id"], "~:frame-id": frame["~:id"],
                  **P.t_geom(x0 + x, y0 + y, w, 15),
                  "~:applied-tokens": {"~:typography": "typo.meta", "~:fill": token}})
        set_text(o, text, ink[token])
        shapes.append(o)

    for i, (kind, text, note) in enumerate(lines):
        if kind == "gap":
            continue
        wide = WIDTH if not note else NOTE_X - 10
        line(text if kind == "name" else kind, text, 0, i * PITCH, wide, "ink.primary" if kind in ("head", "name") else "ink.secondary")
        if note:
            line("note", note, NOTE_X, i * PITCH, WIDTH - NOTE_X, "ink.secondary")
    return changes + P.t_add(shapes, pid), len(shapes) - 1


def main() -> None:
    ap = argparse.ArgumentParser(description="A vocabulary's work list on comp / vocabvariants.")
    ap.add_argument("op", nargs="?", help="vocabulary name, e.g. music.generate")
    ap.add_argument("--column", type=int, help="column on the board, from 0")
    ap.add_argument("--all", action="store_true", help="every vocabulary, each in its column")
    ap.add_argument("--file", default="mora02_UI")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()

    if args.all:
        todo = list(enumerate(columns()))
        for column, op in todo:
            print(f"{column:>3}  {op.name:<20} {len(op.params):>2} parameters  {len(lines_for(op)) * PITCH:>4} high")
    else:
        op = vocab.get_op(args.op or "")
        if op is None or args.column is None:
            sys.exit("name a vocabulary and its --column, or say --all")
        todo = [(args.column, op)]
        for kind, text, note in lines_for(op):
            print(f"{'' if kind == 'head' else '  '}{text:<50} {note}")
    if not args.write:
        print("\n[shown only] --write puts it on the board")
        return

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    file = api.file(fid)
    pid = P.page_by_name(file, PAGE)["id"]
    lookup = P.token_lookup(file)
    ink = {k: P.resolve(lookup[k]["$value"], lookup) for k in ("ink.primary", "ink.secondary")}
    t = P.transit_objects(api, fid, PAGE)
    board = next(o for o in t.values() if o.get("~:name") == BOARD and o.get("~:type") == "~:frame")
    body = find(t, board, "body")
    content = find(t, body, "content")
    label0 = next(t[c] for c in find(t, body, "copy")["~:shapes"] if t[c]["~:name"] == "sample body")
    room = (content["~:width"] - COL_LEFT) // COL_PITCH
    if max(column for column, _ in todo) >= room:
        sys.exit(f"the board holds {room:g} columns, column {max(c for c, _ in todo)} is asked for: widen `content` first")

    changes, counts = [], {}
    for column, op in todo:
        made, counts[op.name] = list_changes(op, column, t, pid, content, label0, ink)
        changes += made
    api.snapshot(fid, "before vocab lists" if args.all else f"before vocab list {todo[0][1].name}")
    revn = api.update_transit(fid, changes)

    # read back in transit terms: every frame is there, plain, with every line in it
    t2 = P.transit_objects(api, fid, PAGE)
    back = {o["~:name"]: o for o in t2.values() if str(o.get("~:name", "")).startswith("playground list (") and o.get("~:type") == "~:frame"}
    bad = [name for name, n in counts.items()
           if (o := back.get(f"playground list ({name})")) is None or "~:layout" in o or len(o.get("~:shapes") or []) != n]
    print(f"\n{'written' if not bad else 'WRITTEN BUT NOT AS EXPECTED: ' + ', '.join(bad)}: {len(counts)} lists, "
          f"{sum(counts.values())} lines, revn {revn}")


if __name__ == "__main__":
    main()
