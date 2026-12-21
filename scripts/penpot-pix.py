#!/usr/bin/env python3
"""Draw a pixel animation's picture at rest into Penpot as an icon component.

Why: an icon of the same name is how the drawing says where a pixel animation runs
(js/pixel-player.js): `ico / loader` placed on a board is played by pixel/loader.json.
The animation is painted in the pixel lab; drawing its first picture a second time, by
hand, in Penpot is work nobody should do, and the two would drift apart. This draws the
icon from the data: one component `ico/<name>` on page `04 icons`, one rectangle per run
of pixels, filled with the ink token (ink.primary, or the animation's own inks). The icon
compiler (penpot-to-icons.py) reads rectangles, so the sprite gets the still as well -
what shows before the player starts and where motion is switched off.

The lab leads. An icon drawn here is a copy of the data: redraw it from the file, do not
edit it in Penpot.

    penpot-pix.py probe FILE NAME [--frame N]   duplicate FILE, draw the icon into the copy
                                                and check it; FILE itself is not touched
"""

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import Penpot, token_lookup, transit_body  # noqa: E402

PIXEL = os.path.join(HERE, "..", "apps", "pilot", "ui", "pixel")
PAGE = "04 icons"


def ports_module():
    """penpot-ports.py draws pixel pictures as components already: its drawing is used as it is."""
    spec = importlib.util.spec_from_file_location("penpot_ports", os.path.join(HERE, "penpot-ports.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def picture(anim: dict, frame: int) -> dict:
    """A frame of an animation in the shape the port drawing takes: pixel rows ('#' on,
    '.' off) and, per pixel, the place of its ink."""
    rows = anim["frames"][frame]["rows"]
    px = ["".join("." if ch in ". " else "#" for ch in row) for row in rows]
    rest = ["".join("0" if ch in ".# " else ch for ch in row) for row in rows]
    return {"px": px, "rest": rest}


def cmd_probe(api: Penpot, args) -> int:
    with open(os.path.join(PIXEL, args.name + ".json"), encoding="utf-8") as fh:
        anim = json.load(fh)
    ports = ports_module()
    src = api.resolve_file(args.file)
    probe_name = f"{args.file} pix-probe"
    copy = next((f for f in api.files() if f["name"] == probe_name), None)   # one copy, however often the probe runs
    if copy is None:
        copy = api.rpc("duplicate-file", {"file-id": src, "name": probe_name})
    fid = copy["id"]
    f = api.rpc("get-file", {"id": fid})
    page = next(p for p in f["data"]["pagesIndex"].values() if p["name"] == PAGE)
    if any(o.get("name", "").replace(" ", "") == f"ico/{args.name}" for o in page["objects"].values()):
        print(f"copy {probe_name!r} already holds ico/{args.name}: nothing drawn (a second one would win over the first by chance)")
        return 1
    x, y = ports.free_place(page)
    inks = ports.inks_of({"inks": anim.get("inks") or ["--ink-primary"]}, token_lookup(f))
    changes, frame_id, comp_id = ports.component(args.name, picture(anim, args.frame), inks, x, y, page["id"], fid)
    revn = api.update_transit(fid, changes)
    # the truth is the transit view: read back what Penpot stored
    body = transit_body(api.file_transit(fid))["~:data"]
    comps = transit_body(body["~:components"])
    stored = transit_body(comps.get(comp_id)) if comp_id in comps else None
    objs = transit_body(next(transit_body(v) for v in transit_body(body["~:pages-index"]).values()
                             if transit_body(v)["~:name"] == PAGE)["~:objects"])
    frame = transit_body(objs.get(frame_id)) if frame_id in objs else None
    kids = [transit_body(objs[k]) for k in (frame or {}).get("~:shapes", []) if k in objs]
    cells = sum(row.count("#") for row in picture(anim, args.frame)["px"])
    drawn = sum(int(k["~:width"]) for k in kids)
    print(f"copy: {copy['name']!r} ({fid}), revn {revn}")
    print(f"component {args.name!r}: {'stored' if stored else 'MISSING'}"
          + (f", path {stored.get('~:path')!r}, main instance {stored.get('~:main-instance-id') == frame_id}" if stored else ""))
    print(f"frame ico/{args.name}: {'stored' if frame else 'MISSING'}"
          + (f", {frame['~:width']} x {frame['~:height']}, component-root {frame.get('~:component-root')}" if frame else ""))
    print(f"pixels: {drawn} of {cells} in {len(kids)} rectangle(s), token on the fill: "
          f"{sorted({transit_body(k.get('~:applied-tokens', {})).get('~:fill') for k in kids})}")
    return 0 if stored and frame and drawn == cells else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="draw the icon into a COPY of the file and check it")
    p.add_argument("file")
    p.add_argument("name", help="the animation's name (pixel/<name>.json)")
    p.add_argument("--frame", type=int, default=0, help="which picture is the icon (default: the first)")
    p.set_defaults(func=cmd_probe)
    args = ap.parse_args()
    return args.func(Penpot(), args)


if __name__ == "__main__":
    sys.exit(main())
