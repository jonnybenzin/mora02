#!/usr/bin/env python3
"""Draw the port keys into Penpot as icon components.

Why: a port (the key of an out port, the mould of an in port) is painted in the key lab
(apps/pilot/ui/key-lab.html) and kept as data in assets/ports/ports.json: per picture the
rows of its pixels ('#' shape, '+' the line to the port's own step, '.' nothing) and the
rows of their colours, each a place in the file's list of colour tokens. Painting there is
far easier than in Penpot, and the names follow from the data, so nobody renames by hand.
The boards still need the ports as components, to place them on a step. This script draws
them: one component `ico / port-<type>-<out|in>` per picture on page `04 icons`, one
rectangle per run of pixels of one colour, named `shape` or `line`, filled with the token
the pixel has at rest.

The lab leads. A component drawn here is a copy of the data: redraw it from the file,
do not edit it in Penpot.

Usage:
  penpot-ports.py probe FILE [--port AUD-out]   duplicate FILE, draw ONE component into the
                                                copy and check it; FILE itself is not touched
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from penpot_api import Penpot, resolve, t_add, t_geom, t_uuid, token_lookup, transit_body  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.join(HERE, "..", "assets", "ports", "ports.json")
PAGE = "04 icons"
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"   # a colour in the data: the place of its token in `inks`
ROOT = "~u00000000-0000-0000-0000-000000000000"


def css_name(token: str) -> str:
    """The custom property a token is in css/tokens.css; the lab names colours that way."""
    return "--" + re.sub(r"[^a-z0-9]+", "-", token.lower()).strip("-")


def inks_of(data: dict, lookup: dict) -> list[tuple]:
    """(token name, hex) for every entry of the file's `inks`: the lab holds the custom
    property, Penpot wants the token and what it is worth."""
    by_css = {css_name(name): name for name in lookup}
    out = []
    for prop in data.get("inks") or ["--ink-primary"]:
        name = by_css.get(prop)
        if name is None:
            sys.exit(f"{prop}: no token of the Penpot file is written that way")
        out.append((name, str(resolve(lookup[name]["$value"], lookup))))
    return out


def picture(pic) -> tuple[list[str], list[str]]:
    """(pixel rows, colour rows at rest) of a picture; rows alone are a picture in the first ink."""
    if isinstance(pic, list):
        return pic, [row.replace("#", "0").replace("+", "0") for row in pic]
    return pic["px"], pic["rest"]


def runs(px: list[str], rest: list[str]) -> list[tuple]:
    """(x, y, length, kind, ink) for every horizontal run of one kind and colour: a row of
    ten pixels is one rectangle, not ten."""
    out = []
    for y, row in enumerate(px):
        x = 0
        while x < len(row):
            ch, tone = row[x], rest[y][x]
            n = 1
            while x + n < len(row) and row[x + n] == ch and rest[y][x + n] == tone:
                n += 1
            if ch in "#+":
                out.append((x, y, n, "shape" if ch == "#" else "line", max(0, DIGITS.find(tone))))
            x += n
    return out


def component(name: str, pic, inks: list[tuple], x: float, y: float, page_id: str, file_id: str) -> tuple[list[dict], str, str]:
    """The changes that draw one port as a component: its frame (a plain board, one unit per
    pixel, no layout: the pixels lie where the data says), its rectangles, and the entry
    in the file's components. Returns (changes, frame id, component id)."""
    px, rest = picture(pic)
    w, h = len(px[0]), len(px)
    comp = t_uuid()
    frame = {"~:id": t_uuid(), "~:name": f"ico/{name}", "~:type": "~:frame", **t_geom(x, y, w, h),
             "~:parent-id": ROOT, "~:frame-id": ROOT, "~:hide-fill-on-export": True, "~:hide-in-viewer": False,
             "~:proportion-lock": True, "~:proportion": w / h, "~:strokes": [], "~:fills": [], "~:shapes": [],
             "~:r1": 0, "~:r2": 0, "~:r3": 0, "~:r4": 0, "~:applied-tokens": {},
             # component-file: the file the component lives in. Without it the frame is stored as a
             # main instance, but the editor does not list the component (probe 2026-11-28)
             "~:component-id": comp, "~:component-file": f"~u{file_id}", "~:component-root": True, "~:main-instance": True}
    shapes = []
    for rx, ry, n, kind, tone in runs(px, rest):
        token, colour = inks[tone] if tone < len(inks) else inks[0]
        shapes.append({"~:id": t_uuid(), "~:name": kind, "~:type": "~:rect", **t_geom(x + rx, y + ry, n, 1),
                       "~:parent-id": frame["~:id"], "~:frame-id": frame["~:id"], "~:proportion-lock": False, "~:proportion": n,
                       "~:strokes": [], "~:fills": [{"~:fill-color": colour, "~:fill-opacity": 1}],
                       "~:r1": 0, "~:r2": 0, "~:r3": 0, "~:r4": 0, "~:grow-type": "~:fixed", "~:hide-in-viewer": False,
                       "~:constraints-h": "~:scale", "~:constraints-v": "~:scale", "~:applied-tokens": {"~:fill": token}})
    frame["~:shapes"] = [s["~:id"] for s in shapes]
    changes = t_add([frame] + shapes, page_id)
    changes.append({"~:type": "~:add-component", "~:id": comp, "~:name": name, "~:path": "ico",
                    "~:main-instance-id": frame["~:id"], "~:main-instance-page": f"~u{page_id}"})
    return changes, frame["~:id"], comp


def free_place(page: dict) -> tuple[float, float]:
    """Below everything that lies on the page, at its left edge."""
    roots = [o for o in page["objects"].values() if o.get("parentId") == ROOT[2:] and o.get("id") != ROOT[2:]
             and all(isinstance(o.get(k), (int, float)) for k in ("x", "y", "height"))]   # a rotated path has no x of its own
    if not roots:
        return 40.0, 40.0
    return float(min(o["x"] for o in roots)), float(max(o["y"] + o["height"] for o in roots) + 80)


def cmd_probe(api: Penpot, args) -> None:
    data = json.load(open(args.ports))
    kind, side = args.port.rsplit("-", 1)
    pic = data["ports"][kind][side]
    name = args.name or f"port-{kind.lower()}-{side}"
    src = api.resolve_file(args.file)
    probe_name = f"{args.file} ports-probe"
    copy = next((f for f in api.files() if f["name"] == probe_name), None)   # one copy, however often the probe runs
    if copy is None:
        copy = api.rpc("duplicate-file", {"file-id": src, "name": probe_name})
    fid = copy["id"]
    f = api.rpc("get-file", {"id": fid})
    page = next(p for p in f["data"]["pagesIndex"].values() if p["name"] == PAGE)
    x, y = free_place(page)
    changes, frame_id, comp_id = component(name, pic, inks_of(data, token_lookup(f)), x, y, page["id"], fid)
    revn = api.update_transit(fid, changes)
    # the truth is the transit view (see penpot_api.update): read back what Penpot stored
    body = transit_body(api.file_transit(fid))["~:data"]
    comps = transit_body(body["~:components"])
    stored = transit_body(comps.get(comp_id)) if comp_id in comps else None
    objs = transit_body(next(transit_body(v) for v in transit_body(body["~:pages-index"]).values()
                             if transit_body(v)["~:name"] == PAGE)["~:objects"])
    frame = transit_body(objs.get(frame_id)) if frame_id in objs else None
    kids = [transit_body(objs[k]) for k in (frame or {}).get("~:shapes", []) if k in objs]
    print(f"copy: {copy['name']!r} ({fid}), revn {revn}")
    print(f"component {name!r}: {'stored' if stored else 'MISSING'}"
          + (f", path {stored.get('~:path')!r}, main instance {stored.get('~:main-instance-id') == frame_id}" if stored else ""))
    print(f"frame ico/{name}: {'stored' if frame else 'MISSING'}"
          + (f" at {frame['~:x']}, {frame['~:y']}, {frame['~:width']} x {frame['~:height']}, main-instance {frame.get('~:main-instance')}, "
             f"component-root {frame.get('~:component-root')}" if frame else ""))
    print(f"rectangles: {len(kids)} of {len(changes) - 2} (shape {sum(1 for k in kids if k['~:name'] == 'shape')}, "
          f"line {sum(1 for k in kids if k['~:name'] == 'line')}), token on the fill: "
          f"{sorted({transit_body(k.get('~:applied-tokens', {})).get('~:fill') for k in kids})}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="draw one port into a COPY of the file and check it")
    p.add_argument("file")
    p.add_argument("--port", default="AUD-out", help="<TYPE>-<out|in>, e.g. AUD-out, IMG-in, ANY-in")
    p.add_argument("--ports", default=PORTS)
    p.add_argument("--name", help="the component's name, when it should not be port-<type>-<side>")
    p.set_defaults(func=cmd_probe)
    args = ap.parse_args()
    args.func(Penpot(), args)


if __name__ == "__main__":
    main()
