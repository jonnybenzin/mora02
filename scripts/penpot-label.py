#!/usr/bin/env python3
"""Put a label right in a row of a drawn frame: the words of the row's label, and the name
of its text layer, as overrides of the copy the row is.

A row of a form is a copy of its component; its label is the text layer in `cell-label`.
The compiler reads that layer by its name (`label`) and the page shows its words, so a
label renamed by hand (`Source`) comes out dark and a word in German ("Modell") stands in
an English UI. In the editor this is a rename and a retype; this does the same where
the designer asks for it, the way penpot-form-build.py writes a label: the text and the
name are set on the copy's layer and noted as its own (touched: content, name), so the
next sync of the copy keeps them.

    penpot-label.py FILE FRAME ROW [--text WORDS] [--name NAME]          show what would change
    penpot-label.py FILE FRAME ROW --text Image --name label --write    write (tab closed)
    penpot-label.py FILE --probe FRAME ROW ...                           the same on a new copy of FILE

FRAME is the frame the row stands in, by its full name (`vocab.default.large (image.edit)`);
ROW is the row in it, by its full name (`row-source-fourth.default (in)`). The layer is
the first text layer in the row's `cell-label`. A version is saved before the write; what
was written is read back in transit and compared.
"""
import argparse
import copy
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import Penpot, transit_body  # noqa: E402

_spec = importlib.util.spec_from_file_location("form_build", os.path.join(HERE, "penpot-form-build.py"))
fb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fb)

# what a change of words touches on the layer (set_text adds geometry where the text hugs)
SET_KEYS = ("~:name", "~:content", "~:touched", "~:width", "~:selrect", "~:points", "~:position-data")


def find(objs: dict, frame_name: str, row_name: str) -> tuple[dict, dict]:
    """(the row, its label layer) - one of each, or the script stops and says why."""
    frames = [o for o in objs.values() if o.get("~:name") == frame_name and o.get("~:type") == "~:frame"
              and not o.get("~:shape-ref")]
    if len(frames) != 1:
        sys.exit(f"{len(frames)} frame(s) named {frame_name!r} that are not copies; one is needed")
    rows, todo = [], [frames[0]]
    while todo:
        o = todo.pop()
        for c in o.get("~:shapes", []):
            ch = objs[c]
            if ch.get("~:name") == row_name:
                rows.append(ch)
            todo.append(ch)
    if len(rows) != 1:
        sys.exit(f"{len(rows)} part(s) named {row_name!r} in {frame_name!r}; one is needed")
    texts = [t for c in fb.kids(objs, rows[0], "cell-label") for t in fb.kids(objs, c, kind="text")]
    if not texts:
        sys.exit(f"{row_name!r} has no text layer in its cell-label")
    return rows[0], texts[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("frame")
    ap.add_argument("row")
    ap.add_argument("--text", help="the label's words")
    ap.add_argument("--name", help="the text layer's name (the compiler reads `label`)")
    ap.add_argument("--write", action="store_true", help="write it (the file's tab must be closed)")
    ap.add_argument("--probe", action="store_true", help="work on a new copy of the file, not on the file")
    a = ap.parse_args()
    if not a.text and not a.name:
        sys.exit("nothing to change: say --text, --name or both")

    api = Penpot()
    fid = api.resolve_file(a.file)
    if a.probe:
        copy_ = api.rpc("duplicate-file", {"file-id": fid, "name": f"{a.file} label-probe"})
        fid = str(copy_.get("id"))
        print(f"probe: a copy of {a.file}, id {fid}")
    pid, objs = fb.page_objects(api, fid)
    row, layer = find(objs, a.frame, a.row)
    before = (str(layer.get("~:name")), fb.text_of(layer))
    new = copy.deepcopy(layer)
    if a.text and fb.text_of(new) != a.text:
        fb.set_text(new, a.text)
    if a.name and new.get("~:name") != a.name:
        new["~:name"] = a.name
        if new.get("~:shape-ref"):
            new["~:touched"] = fb.touched_with(new, "~:name-group")
    after = (str(new.get("~:name")), fb.text_of(new))
    print(f"{a.frame} / {a.row} / cell-label")
    print(f"  layer {before[0]!r} -> {after[0]!r}, words {before[1]!r} -> {after[1]!r}")
    if before == after:
        print("nothing to change")
        return
    if not a.write:
        print("[shown only] --write writes it")
        return

    api.snapshot(fid, "before label")
    ops = [{"~:type": "~:set", "~:attr": k, "~:val": new.get(k)} for k in SET_KEYS if new.get(k) != layer.get(k)]
    lid = str(layer["~:id"])
    lid = lid if lid.startswith("~u") else f"~u{lid}"
    revn = api.update_transit(fid, [{"~:type": "~:mod-obj", "~:id": lid, "~:page-id": f"~u{pid}", "~:operations": ops}])
    # read back in transit: name, words and the overrides the copy notes
    _, now = fb.page_objects(api, fid)
    _, got = find(now, a.frame, a.row)
    marks = set(transit_body(got["~:touched"])) if isinstance(got.get("~:touched"), tuple) else set()
    want = set(transit_body(new["~:touched"])) if isinstance(new.get("~:touched"), tuple) else set()
    ok = str(got.get("~:name")) == after[0] and fb.text_of(got) == after[1] and want <= marks
    print(f"written, revision {revn}; read back: layer {got.get('~:name')!r}, words {fb.text_of(got)!r}, "
          f"overrides {sorted(marks)} - {'as written' if ok else 'NOT as written'}")
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
