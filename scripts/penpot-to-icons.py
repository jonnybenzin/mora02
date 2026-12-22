#!/usr/bin/env python3
"""Compile the icon boards in Penpot into an SVG sprite.

Why: icons are drawn once, on page `04 icons`, one board `ico/<name>` per icon
on a 24 px grid. Code should never trace them by hand. This reads the paths
straight out of the file and writes one sprite with a <symbol> per icon:

    <svg class="ico"><use href="icons/icons.svg#chevron-down"/></svg>

Rules the boards follow (and this script checks):
- paths only, filled; a stroke is reported ("outline it first"), not traced
- one colour: every fill becomes currentColor, so the icon takes the text ink
- rectangles without a fill are helpers (they keep instances square) and are
  skipped; a filled rectangle is reported, it would be an opaque box
- Penpot stores path data in page coordinates; the board's origin is subtracted
  and the drawing scaled to the 24 grid if the board has another size

A pixel icon (`ico/<name>/2x`) is the exception: its symbol comes from its record, see
pixel_icon.py.

Usage: penpot-to-icons.py FILE [--out PATH]
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pixel_icon  # noqa: E402
from penpot_api import Penpot, children_index, page_by_name  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "..", "apps", "pilot", "ui", "icons", "icons.svg")
PAGE = "04 icons"
GRID = 24
NUM = re.compile(r"-?\d+(?:\.\d+)?(?:e-?\d+)?")


def path_string(content) -> str:
    """Penpot path content: an SVG `d` string, or (older files) a command list."""
    if isinstance(content, str):
        return content
    out = []
    for seg in content or []:
        cmd, p = seg.get("command"), seg.get("params") or {}
        if cmd == "move-to":
            out.append(f"M{p['x']},{p['y']}")
        elif cmd == "line-to":
            out.append(f"L{p['x']},{p['y']}")
        elif cmd == "curve-to":
            out.append(f"C{p['c1x']},{p['c1y']} {p['c2x']},{p['c2y']} {p['x']},{p['y']}")
        elif cmd == "close-path":
            out.append("Z")
    return "".join(out)


def transform_d(d: str, dx: float, dy: float, scale: float) -> str:
    """Shift and scale every coordinate pair of an absolute path. Penpot writes
    absolute commands (M, L, C, Z) only, so a pair-wise pass is enough."""
    def fix(m):
        return f"{(float(m.group(0)) + m.group('off')) * scale:.3f}".rstrip("0").rstrip(".")

    # walk command by command: coordinates alternate x, y
    out, i = [], 0
    for token in re.finditer(r"[MLCZmlcz]|" + NUM.pattern, d):
        t = token.group(0)
        if t.isalpha():
            out.append(t)
            i = 0
            continue
        off = dx if i % 2 == 0 else dy
        v = (float(t) - off) * scale
        out.append(("" if out and out[-1].isalpha() else ",") + f"{v:.3f}".rstrip("0").rstrip("."))
        i += 1
    return "".join(out)


def compile_icons(file: dict, findings: list) -> dict[str, str]:
    page = page_by_name(file, PAGE)
    if page is None:
        sys.exit(f"page {PAGE!r} not found")
    objs = page["objects"]
    kids = children_index(objs)
    symbols = {}
    mains = {}   # icon -> whether the board that gave the symbol is a main component

    def paths_of(shape_id):
        for k in kids.get(shape_id, []):
            o = objs[k]
            if o["type"] == "path":
                yield o
            elif o["type"] == "bool" and o.get("content"):
                # a boolean shape carries its computed result as path data; its children are
                # the operands (the subtracted one would be drawn as a shape of its own)
                yield o
            elif o["type"] in ("group", "frame", "bool"):
                yield from paths_of(k)
            elif o["type"] in ("rect", "circle"):
                if o.get("fills"):
                    yield o  # a filled rect/ellipse is a drawn shape (menu bars, drag dots)
            else:
                findings.append(f"{objs[shape_id].get('name')}: {o['type']} {o.get('name')!r} skipped (paths only)")

    for k in kids.get("00000000-0000-0000-0000-000000000000", []):
        board = objs[k]
        # Penpot shows a path as "ico / radio" and stores it that way when the name comes
        # from the component dialog; the address is the slash form, like in the compiler
        name = re.sub(r"\s*/\s*", "/", (board.get("name") or "").strip()).strip()
        if board["type"] != "frame" or not name.startswith("ico/"):
            continue
        icon = name[4:]
        # a pixel icon (`ico/loader/2x`) is a record; its drawing in Penpot is made from the
        # record (penpot-pix.py) and is not read back: the still comes from where the page's
        # animation comes from
        sized = pixel_icon.SIZE_NAME.fullmatch(name)
        if sized:
            record = pixel_icon.load(sized[1])
            if record:
                symbols[sized[1]] = pixel_icon.symbol(record)
            else:
                findings.append(f"{name}: no record pixel/{sized[1]}.json; the icon has no picture")
            continue
        paths = list(paths_of(board["id"]))
        if not paths:
            continue  # empty board: not drawn yet
        # a square icon is normalised to the 24 grid; a logo keeps its own box (140 x 20)
        square = round(board["width"]) == round(board["height"])
        scale = GRID / float(board["width"] or GRID) if square else 1.0
        viewbox = f"0 0 {GRID} {GRID}" if square else f"0 0 {round(board['width'])} {round(board['height'])}"
        elements = []
        for p in paths:
            if any(s.get("strokeWidth") for s in (p.get("strokes") or [])) and not p.get("fills"):
                findings.append(f"{name}: {p['type']} {p.get('name')!r} is stroked, not filled: outline it first")
                continue
            if p["type"] in ("path", "bool"):  # rotation is already baked into Penpot's path data
                elements.append(f'<path d="{transform_d(path_string(p.get("content")), board["x"], board["y"], scale)}"/>')
            else:
                x, y = (p["x"] - board["x"]) * scale, (p["y"] - board["y"]) * scale
                w, h = p["width"] * scale, p["height"] * scale
                # Penpot stores a rotated rect as its unrotated box plus an angle around the
                # box centre (clockwise, like SVG): the angle travels as a transform
                rot = f' transform="rotate({p["rotation"]:g} {x + w / 2:.3f} {y + h / 2:.3f})"' if p.get("rotation") else ""
                if p["type"] == "rect":
                    rx = (p.get("r1") or 0) * scale
                    elements.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"' + (f' rx="{rx:.3f}"' if rx else "") + rot + "/>")
                else:
                    elements.append(f'<ellipse cx="{x + w / 2:.3f}" cy="{y + h / 2:.3f}" rx="{w / 2:.3f}" ry="{h / 2:.3f}"' + rot + "/>")
        if elements:
            # Two boards with one name: the library's main component is the icon, a loose
            # board of the same name is a leftover. Without this the last one read won - a
            # stray single stroke replaced the arrow of port-out-text (2026-11-18)
            if icon in symbols:
                findings.append(f"{name}: two boards carry this name; the main component is used - rename or remove the other one")
                if mains.get(icon) and not board.get("mainInstance"):
                    continue
            mains[icon] = bool(board.get("mainInstance"))
            symbols[icon] = (viewbox, "".join(elements))
    return symbols


def sprite(symbols: dict[str, str]) -> str:
    lines = ["<!-- GENERATED by scripts/penpot-to-icons.py from the ico/* boards in Penpot. Do not edit. -->",
             '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">']
    for name in sorted(symbols):
        viewbox, body = symbols[name]
        lines.append(f'  <symbol id="{name}" viewBox="{viewbox}" fill="currentColor">{body}</symbol>')
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()
    findings = []
    symbols = compile_icons(Penpot().file(args.file), findings)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write(sprite(symbols))
    print(args.out, "|", len(symbols), "icons:", ", ".join(sorted(symbols)))
    for f in findings:
        print("  finding:", f)


if __name__ == "__main__":
    main()
