#!/usr/bin/env python3
"""Text layers that took the name of their own text.

Why: the compiler knows a part by its layer's name. Penpot's text editor (2.19, the one that
comes with the WebGL renderer) names a text layer after its text whenever somebody was in it
with the cursor, also when nothing was typed, and passes the name on to every copy. On
2026-12-29 one double-click turned `value` into `1.5s` on 206 layers; the next compile would
have taken the style off every value field.

So the names are kept (one small file per Penpot file, written after each clean compile), and
a layer whose name is now its text, and was another one, is a finding.

    penpot-text-names.py FILE            show; exit 1 if there are any
    penpot-text-names.py FILE --write    give the layers their names back (the file's tab closed)
    penpot-text-names.py FILE --keep     keep the names as they are now, renamed ones included

Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402

KEPT = os.path.join(HERE, "..", "output", "_default", "gallery", "text-names")
SKIP = ("PLAYGOUND", "99 scratch")   # sketches: nothing there is compiled


def text_layers(file: dict) -> dict[str, tuple]:
    """{id: (page id, page name, layer name, text)}"""
    return {i: (page["id"], page["name"], o["name"], P.text_of(o.get("content")) or "")
            for page in P.pages(file) if page["name"] not in SKIP
            for i, o in page["objects"].items() if o.get("type") == "text"}


def named_after_text(name: str, text: str) -> bool:
    """As Penpot does it: the first 280 characters. Compared without white space, which the
    two ways of reading a text of several paragraphs join differently."""
    a, b = re.sub(r"\s+", "", name), re.sub(r"\s+", "", text)
    return bool(a) and (a == b or (len(name) >= 250 and b.startswith(a)))


def main() -> int:
    ap = argparse.ArgumentParser(description="Find text layers that took the name of their text.")
    ap.add_argument("file")
    ap.add_argument("--write", action="store_true", help="give them their names back")
    ap.add_argument("--keep", action="store_true", help="keep the names as they are now")
    args = ap.parse_args()
    api = P.Penpot()
    fid = api.resolve_file(args.file)
    now = text_layers(api.file(fid))
    path = os.path.join(KEPT, f"{fid}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            kept = json.load(fh)
    except FileNotFoundError:
        kept = None
    if args.keep:
        os.makedirs(KEPT, exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as fh:
            json.dump({i: v[2] for i, v in now.items()}, fh)
        os.replace(path + ".new", path)   # whole or not at all, and whoever owns the old one
        print(f"kept: {len(now)} names")
        return 0
    if kept is None:
        print("RENAMED BY THEIR TEXT: 0 layer(s) (no names kept yet: the next clean compile keeps them)")
        return 0
    hits = {i: (kept[i], v) for i, v in now.items() if kept.get(i, v[2]) != v[2] and named_after_text(v[2], v[3])}
    print(f"RENAMED BY THEIR TEXT: {len(hits)} layer(s)")
    for (page, was, name), n in collections.Counter((v[1], was, v[2][:60]) for was, v in hits.values()).most_common():
        print(f"   {page}: {n}x\n         was \"{was}\", is now \"{name}\"")
    if not hits or not args.write:
        return 1 if hits else 0
    api.snapshot(fid, "before the text layers get their names back")
    revn = api.update_transit(fid, [{"~:type": "~:mod-obj", "~:id": f"~u{i}", "~:page-id": f"~u{v[0]}", "~:operations": [
        {"~:type": "~:set", "~:attr": "~:name", "~:val": was, "~:ignore-touched": True}]} for i, (was, v) in hits.items()])
    after = text_layers(api.file(fid))
    bad = [i for i, (was, _) in hits.items() if after[i][2] != was]
    print(f"written: {len(hits)} name(s), revn {revn}" if not bad else f"NOT AS EXPECTED: {len(bad)} name(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
