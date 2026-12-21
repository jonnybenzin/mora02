#!/usr/bin/env python3
"""Put a pixel animation where the UI plays it.

Why: an animation is painted in the pixel lab (apps/pilot/ui/pixel-lab.html) and comes
out of the browser as a download - a page served as static files cannot write into the
repository. This takes the downloaded file, checks that it is one, puts it into
apps/pilot/ui/pixel/<name>.json and lists it in pixel/index.json, which is what the
player (js/pixel-player.js) and the lab read.

    pixel-add.py FILE [--name NAME] [--use SELECTOR]   add or replace an animation
    pixel-add.py --list                                what the UI has, and where it plays
    pixel-add.py --unuse SELECTOR                      a part gets its drawn look back

--use names a part by its CSS selector (".static-loader"): the animation plays in that
part's place. It is the stand-in for saying so in the drawing; an element that names an
animation itself (data-pix) needs no entry. Nothing is deleted here: an animation that
is replaced is overwritten by the new file of the same name.
"""

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PIXEL = os.path.join(HERE, "..", "apps", "pilot", "ui", "pixel")
INDEX = os.path.join(PIXEL, "index.json")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
PLAY = ("loop", "once", "random", "still")


def read_index() -> dict:
    try:
        with open(INDEX, encoding="utf-8") as fh:
            ix = json.load(fh)
    except FileNotFoundError:
        ix = {}
    ix.setdefault("animations", [])
    ix.setdefault("use", {})
    return ix


def write_index(ix: dict) -> None:
    ix["animations"] = sorted(set(ix["animations"]))
    with open(INDEX, "w", encoding="utf-8") as fh:
        json.dump(ix, fh, indent=1, ensure_ascii=False)
        fh.write("\n")


def check(data: dict) -> list[str]:
    """What keeps the file from being an animation the player can run."""
    wrong = []
    grid = data.get("grid") or {}
    w, h = grid.get("W"), grid.get("H")
    if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
        return ["grid: needs W and H, whole numbers above 0"]
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        return ["frames: needs at least one"]
    inks = data.get("inks") or []
    for i, frame in enumerate(frames):
        rows = frame.get("rows") if isinstance(frame, dict) else None
        if not isinstance(rows, list) or len(rows) != h or any(not isinstance(r, str) or len(r) != w for r in rows):
            wrong.append(f"frame {i + 1}: needs {h} rows of {w} characters")
            continue
        for row in rows:
            for ch in row:
                if ch in ".#":
                    continue
                if not re.match(r"[0-9a-z]", ch) or (inks and int(ch, 36) >= len(inks)):
                    wrong.append(f"frame {i + 1}: {ch!r} is no pixel ('.', '#' or the place of an ink)")
                    break
    if data.get("play", "loop") not in PLAY:
        wrong.append(f"play: one of {', '.join(PLAY)}")
    return wrong


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--name")
    ap.add_argument("--use")
    ap.add_argument("--unuse")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    ix = read_index()
    if args.list:
        for name in ix["animations"]:
            where = [sel for sel, n in ix["use"].items() if (n.get("name") if isinstance(n, dict) else n) == name]   # an entry may say more than the name
            print(name + ("   plays on " + ", ".join(where) if where else ""))
        return 0
    if args.unuse:
        if ix["use"].pop(args.unuse, None) is None:
            print(f"{args.unuse!r} had no animation")
            return 1
        write_index(ix)
        print(f"{args.unuse!r} shows its drawn look again")
        return 0
    if not args.file:
        ap.error("a file, --list or --unuse")
    with open(args.file, encoding="utf-8") as fh:
        data = json.load(fh)
    name = args.name or data.get("name") or os.path.splitext(os.path.basename(args.file))[0]
    if not NAME.match(name):
        print(f"name {name!r}: lowercase letters, digits and dashes (it is a file name)")
        return 1
    wrong = check(data)
    if wrong:
        print("not an animation:\n  " + "\n  ".join(wrong))
        return 1
    data["name"] = name
    os.makedirs(PIXEL, exist_ok=True)
    target = os.path.join(PIXEL, name + ".json")
    replaced = os.path.exists(target)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    ix["animations"].append(name)
    if args.use:
        ix["use"][args.use] = name
    write_index(ix)
    print(f"{'replaced' if replaced else 'added'}: pixel/{name}.json ({len(data['frames'])} frame(s), {data['grid']['W']}x{data['grid']['H']}, {data.get('play', 'loop')})"
          + (f"; plays on {args.use}" if args.use else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
