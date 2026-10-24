#!/usr/bin/env python3
"""Read-only inspector for Penpot files via the RPC API.

Why: the frontend workflow is "Penpot leads, code follows". This script lets an
agent (or a human) read what the designer built — the board tree, the applied
design tokens, layout settings — as structured data instead of guessing pixels
from screenshots. It never writes to Penpot (see penpot-scaffold.py for that).

Usage:
  penpot-inspect.py files                      list every file the token can see
  penpot-inspect.py pages  FILE                pages of a file (by name or id)
  penpot-inspect.py tree   FILE [--page P] [--board NAME] [--depth N]
  penpot-inspect.py usage  FILE                token usage counts + orphan tokens
  penpot-inspect.py tokens FILE [--out DIR]    dump the token sets as DTCG JSON
  penpot-inspect.py raw    FILE [--out PATH]   save the full file JSON

Setup and auth: see penpot_api.py. Stdlib only, runs on the host without a venv.
"""

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from penpot_api import ROOT_ID, Penpot, children_index, page_by_name, pages, text_of, token_names  # noqa: E402

# Layout attributes worth showing; the rest of the shape is noise for a reader.
LAYOUT_KEYS = (
    "layout", "layoutFlexDir", "layoutGap", "layoutPadding", "layoutAlignItems",
    "layoutJustifyContent", "layoutWrapType", "layoutItemMargin",
    "layoutItemHSizing", "layoutItemVSizing",
)


def pick_page(file: dict, name: str | None) -> dict:
    if name is None:
        return pages(file)[0]
    page = page_by_name(file, name)
    if page is None:
        sys.exit(f"page {name!r} not found; have {[p['name'] for p in pages(file)]}")
    return page


def cmd_files(api: Penpot, _args):
    for f in api.files():
        print(f"{f['id']}  {f['team']} / {f['project']} / {f['name']}")


def cmd_pages(api: Penpot, args):
    file = api.file(args.file)
    print(f"{file['name']}  revn={file['revn']}")
    for p in pages(file):
        print(f"  {p['id']}  {p['name']}  ({len(p['objects'])} objects)")


def cmd_tree(api: Penpot, args):
    file = api.file(args.file)
    page = pick_page(file, args.page)
    objs = page["objects"]
    kids = children_index(objs)

    def line(o: dict, depth: int):
        bits = [f"{o['type']}: {o.get('name')}"]
        if o["type"] == "text":
            bits.append(json.dumps(text_of(o.get("content"))[:50]))
        bits.append(f"[{int(o.get('width') or 0)}x{int(o.get('height') or 0)}]")
        if o.get("appliedTokens"):
            bits.append("tokens=" + json.dumps(o["appliedTokens"], sort_keys=True))
        lay = {k: o[k] for k in LAYOUT_KEYS if k in o}
        if lay:
            bits.append("layout=" + json.dumps(lay, sort_keys=True))
        print("  " * depth + "  ".join(bits))

    def walk(oid: str, depth: int):
        o = objs[oid]
        line(o, depth)
        if depth >= args.depth:
            return
        paths = [k for k in kids.get(oid, []) if objs[k]["type"] == "path"]
        for k in kids.get(oid, []):
            if objs[k]["type"] != "path":
                walk(k, depth + 1)
        if paths:  # icons are hundreds of paths; summarise them
            print("  " * (depth + 1) + f"... {len(paths)} paths")

    top = kids.get(ROOT_ID, [])
    if args.board:
        top = [k for k in top if objs[k].get("name", "").lower() == args.board.lower()]
        if not top:
            sys.exit(f"board {args.board!r} not found on page {page['name']!r}")
    for k in top:
        walk(k, 0)


def cmd_usage(api: Penpot, args):
    file = api.file(args.file)
    defined = token_names(file)
    used = collections.Counter()
    orphans = []
    for p in pages(file):
        for o in p["objects"].values():
            for attr, tok in (o.get("appliedTokens") or {}).items():
                used[tok] += 1
                if tok not in defined:
                    orphans.append((p["name"], o.get("name"), attr, tok))
    print(f"defined tokens: {len(defined)}   used: {len(used)}")
    for tok, n in sorted(used.items()):
        print(f"  {n:4d}  {tok}")
    unused = sorted(defined - set(used))
    if unused:
        print(f"unused ({len(unused)}): " + ", ".join(unused))
    if orphans:
        print("ORPHANS (applied but not defined):")
        for page_name, shape, attr, tok in orphans:
            print(f"  page {page_name!r} shape {shape!r} {attr} -> {tok}")


def cmd_tokens(api: Penpot, args):
    """Dump the token library as the same multifile layout Penpot exports."""
    file = api.file(args.file)
    lib = file["data"].get("tokensLib") or {}
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name, body in lib.items():
            path = os.path.join(args.out, f"{name}.json")  # grouped sets ("theme/dark") become subfolders
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump(body, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            print(path)
    else:
        print(json.dumps(lib, indent=2, ensure_ascii=False))


def cmd_raw(api: Penpot, args):
    file = api.file(args.file)
    out = args.out or f"{file['name']}.json"
    with open(out, "w") as fh:
        json.dump(file, fh)
    print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("files")
    sub.add_parser("pages").add_argument("file")
    p = sub.add_parser("tree")
    p.add_argument("file")
    p.add_argument("--page")
    p.add_argument("--board")
    p.add_argument("--depth", type=int, default=4)
    sub.add_parser("usage").add_argument("file")
    p = sub.add_parser("tokens")
    p.add_argument("file")
    p.add_argument("--out")
    p = sub.add_parser("raw")
    p.add_argument("file")
    p.add_argument("--out")
    args = ap.parse_args()
    globals()[f"cmd_{args.cmd}"](Penpot(), args)


if __name__ == "__main__":
    main()
