#!/usr/bin/env python3
"""Put a pixel animation where the UI plays it.

Why: an animation is painted in the pixel lab (apps/pilot/ui/pixel-lab.html) and is
saved from there with its SAVE button. This is the way for a file that came as a
download (Pilot not running, or painted on another machine): it checks the file, puts
it into apps/pilot/ui/pixel/<name>.json and lists it in pixel/index.json, which is
what the player (js/pixel-player.js) and the lab read.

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
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PIXEL = os.path.join(HERE, "..", "apps", "pilot", "ui", "pixel")
sys.path.insert(0, os.path.join(HERE, "..", "apps", "pilot"))

import pixel_store  # noqa: E402  - the same rules as the lab's SAVE button


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--name")
    ap.add_argument("--use")
    ap.add_argument("--unuse")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    ix = pixel_store.read_index(PIXEL)
    if args.list:
        for name in ix["animations"]:
            where = [sel for sel, n in ix["use"].items() if (n.get("name") if isinstance(n, dict) else n) == name]   # an entry may say more than the name
            print(name + ("   plays on " + ", ".join(where) if where else ""))
        return 0
    if args.unuse:
        if ix["use"].pop(args.unuse, None) is None:
            print(f"{args.unuse!r} had no animation")
            return 1
        pixel_store.write_index(PIXEL, ix)
        print(f"{args.unuse!r} shows its drawn look again")
        return 0
    if not args.file:
        ap.error("a file, --list or --unuse")
    with open(args.file, encoding="utf-8") as fh:
        data = json.load(fh)
    name = args.name or data.get("name") or os.path.splitext(os.path.basename(args.file))[0]
    if not pixel_store.name_ok(name):
        print(f"name {name!r}: lowercase letters, digits and dashes (it is a file name)")
        return 1
    wrong = pixel_store.check(data)
    if wrong:
        print("not an animation:\n  " + "\n  ".join(wrong))
        return 1
    os.makedirs(PIXEL, exist_ok=True)
    replaced = pixel_store.put(PIXEL, name, data, args.use)
    print(f"{'replaced' if replaced else 'added'}: pixel/{name}.json ({len(data['frames'])} frame(s), {data['grid']['W']}x{data['grid']['H']}, {data.get('play', 'loop')})"
          + (f"; plays on {args.use}" if args.use else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
