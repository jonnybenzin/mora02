#!/usr/bin/env python3
"""The port keys (assets/ports/ports.json) as pixel animations the UI can play.

Why: the ports are painted in the key lab and kept as one file: per type and side the
pixels of the picture and their colour at rest and once the port is joined. The UI plays
pixel animations from apps/pilot/ui/pixel/<name>.json (js/pixel-player.js). A port is
such an animation with two pictures, `rest` and `joined`, that does not run by itself:
the page moves it when two steps are put together. This writes one file per port,
`port-<type>-<side>` (port-aud-out, port-txt-in, ...), and lists them in the index.

The key lab's file leads: run this again after painting, the files are written anew.
Nothing else is touched (no `use` entry: where the ports stand is said by the page).

    pixel-from-ports.py            write the files
    pixel-from-ports.py --check    say what would be written
"""

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.join(HERE, "..", "assets", "ports", "ports.json")

# the joining: every pixel stays where it is and takes its other colour, a few at a time
MOTION = {"style": "morph", "duration": 320, "hold": 0, "stagger": 0.6, "zDepth": 0, "focal": 24, "alphaVar": 0,
          "depthFade": 0, "appearFade": 0, "colorVar": 0, "blur": 0, "turn": 0, "snap": False, "seed": 1, "glow": 0, "glowSize": 0.5}


def rows_of(pic: dict, key: str) -> list[str]:
    """The picture's rows with the place of each pixel's ink ('.' where there is none)."""
    return ["".join("." if px == "." else ink for px, ink in zip(shape, tone)) for shape, tone in zip(pic["px"], pic[key])]


def main() -> int:
    spec = importlib.util.spec_from_file_location("pixel_add", os.path.join(HERE, "pixel-add.py"))
    add = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(add)
    with open(PORTS, encoding="utf-8") as fh:
        data = json.load(fh)
    w, h = data["grid"]
    dry = "--check" in sys.argv
    ix = add.read_index()
    for kind, sides in data["ports"].items():
        for side, pic in sides.items():
            name = f"port-{kind.lower()}-{side}"
            anim = {"name": name, "grid": {"W": w, "H": h}, "cell": 4, "inks": data["inks"],
                    "frames": [{"name": "rest", "rows": rows_of(pic, "rest")}, {"name": "joined", "rows": rows_of(pic, "lit")}],
                    "motion": MOTION, "play": "still"}
            wrong = add.check(anim)
            if wrong:
                print(f"{name}: " + "; ".join(wrong))
                return 1
            if not dry:
                os.makedirs(add.PIXEL, exist_ok=True)
                with open(os.path.join(add.PIXEL, name + ".json"), "w", encoding="utf-8") as fh:
                    json.dump(anim, fh, indent=1, ensure_ascii=False)
                    fh.write("\n")
                ix["animations"].append(name)
            print(("would write " if dry else "written: ") + f"pixel/{name}.json")
    if not dry:
        add.write_index(ix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
