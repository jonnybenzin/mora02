#!/usr/bin/env python3
"""Build the raw form of a vocabulary in Penpot: the rows its parameters need, named.

    penpot-form-build.py FILE VOCAB            show what would be built
    penpot-form-build.py FILE VOCAB --write    build it (the file's tab must be closed)
    penpot-form-build.py FILE pattern --replace --write
                                               the pattern form in the frame as it is drawn now:
                                               its rows move over, the old one is renamed
    penpot-form-build.py FILE VOCAB --replace --write
                                               build it again after the vocabulary changed:
                                               the form this script built goes, the new one
                                               comes, in one write. Never for a form that
                                               was arranged by hand: one that differs from
                                               what would be built now (a row moved, a line
                                               added, a part hidden) is the designer's and
                                               stays - the script says where it differs.

What a designer does by hand for every new form - copy a form, delete rows, copy the
right ones in, rename, sort - done from the vocabulary:

  skeleton   a clone of a detached form (`--like`, default image.render): the plain frames
             form, panel, header, cols, col, advanced, expander, content, with the copies
             they hold (ports, title, dot, divider, chevron). Its rows are left out.
  rows       one per parameter, in the vocabulary's order: a clone of the row its kind has
             in the pattern form `vocab.default.large (pattern)` (the same table the lists
             on the board use, penpot-vocab-list.ROW_OF_KIND), named
             `<row>.default (<parameter>)`. A row stays a copy of its main component, so it
             can be swapped as any other.
  where      parameters marked `advanced` go into the expander's content with side margin 0
             (token space.000), the others into the first column with 20 (space.020) - the
             arrangement penpot-sizing-repair.py holds. An expander needs two rows: a single
             advanced parameter stands in the column, after the others, as in the lab.

Nothing existing is changed: every change is an add-obj. Penpot does not lay out what a
script adds, so the positions are worked out here (the frames of the skeleton are stacks:
top padding, a child's margins, the row gap) and every clone is moved as a whole, its
paths and text positions included.

  texts      the title is the vocabulary's label, a row's label the parameter's, and the
             options of a radio row or a switch read the parameter's choices (more drawn
             options than choices: the rest is hidden; choices asked at run time: left as
             drawn). The option of the parameter's start is the chosen one: it is swapped
             for a copy of the chosen kind, as "swap component" does. The
             vocabulary fills all of these at run time anyway - they are written so the
             form can be read on the board. A changed text loses its position data, the
             editor measures it again; its width here is an estimate from the old text.

  shared     the designer's call, said on the command line: two numbers in one row
             (--double A,B), three toggles or three numbers (--triple A,B,C), another row
             for a parameter than its kind has (--row A=row-pulldown-third), dials as sliders one below the
             other (--many [TITLE:]A,B,...; `A=Label` gives a label of its own), a choice as the keys of a switch instead of
             radios (--switch A,B), a preview with its trigger on top of the second column
             (--preview). Each needs a copy of its row in the pattern form; a row drawn
             with more sliders or keys than needed has the rest hidden, never added.

Not done here, on purpose: a start in a bracket (`(steps=25)`), the type of the two ports
(they stay the skeleton's).
"""
import argparse
import base64
import copy
import importlib.util
import os
import struct
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))

from penpot_api import Penpot, t_add, t_set, t_uuid, transit_body   # noqa: E402
from mora02_core.pipeline import vocab   # noqa: E402

PAGE = "02 components"
PATTERN = "vocab.default.large (pattern)"
SHELL = "vocab.default.large"   # the main every form's frame is taken from
GAP_TO_NEIGHBOUR = 100


# rows that several parameters share; their copies in the pattern carry no bracket
DOUBLE_ROW = "row-value-double.default"    # --double: two numbers, a cell each
COLOR_ROW = "row-color-double.default"     # --double: two colours, a cell each
TRIPLE_ROW = "row-toggle-tripple.default"  # --triple: three toggles, a cell each
VALUE_TRIPLE = "row-value-tripple.default"  # --triple: three numbers, a cell each
MANY_ROW = "row-slider-many.default"       # --many: sliders one below the other, each with its own label
FILTER_ROW = "row-filter-full.default"     # --filter: field, comparison and value of one condition, a cell each
CELLS = {2: ("cell-left", "cell-right"), 3: ("cell-left", "cell-middle", "cell-right")}
# --switch: the options of a choice as the keys of a switch instead of radios
SWITCH_ROW = "row-select-switch-fourth.default"
# --preview: a picture of what the step makes and the trigger that asks for it, on top of the second column
PREVIEW_ROWS = ("row-preview-full.default", "row-trigger-full_compact.default")
PREVIEW_TRIGGER = "Render Preview"

# what the old pattern form is called once the new one stands: `playground` frames are
# skipped by the compiler and the watchers, and nothing is deleted without being asked
OLD_PATTERN = "playground pattern (old)"

def row_of_kind() -> dict:
    """ROW_OF_KIND of penpot-vocab-list.py (its name has hyphens, so no plain import)."""
    spec = importlib.util.spec_from_file_location("vocab_list", os.path.join(HERE, "penpot-vocab-list.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ROW_OF_KIND


def all_objects(api: Penpot, fid: str) -> dict:
    """{id: shape} of every page, read in transit: where a main component lives is not the
    page a form is built on."""
    index = transit_body(transit_body(api.file_transit(fid))["~:data"]["~:pages-index"])
    out = {}
    for page in index.values():
        out.update({k: transit_body(v) for k, v in transit_body(page)["~:objects"].items()})
    return out


def page_objects(api: Penpot, fid: str) -> tuple[str, dict]:
    """(page id, {id: shape}) of the components page, read in transit. The page is found
    by its name with runs of spaces read as one: a slip of the hand in the page list
    (`02  components`) must not stop the build."""
    index = transit_body(transit_body(api.file_transit(fid))["~:data"]["~:pages-index"])
    for pid, page in index.items():
        page = transit_body(page)
        if " ".join(str(page.get("~:name", "")).split()) == PAGE:
            return pid[2:], {k: transit_body(v) for k, v in page["~:objects"].items()}
    sys.exit(f"no page named {PAGE!r}")


# --- geometry ----------------------------------------------------------------

def rect_of(o: dict) -> dict:
    return transit_body(o["~:selrect"])


def shift_path(content, dx: float, dy: float):
    """A path's segments, moved. Penpot stores them packed: 28 bytes each, a type
    (1 move, 2 line, 3 curve, 4 close) and six floats c1x c1y c2x c2y x y."""
    if not (isinstance(content, tuple) and content[1] == "penpot/path-data"):
        return content
    raw = bytearray(base64.b64decode(content[2][2:]))
    if len(raw) % 28:
        sys.exit(f"path data of {len(raw)} bytes is not a row of 28-byte segments; not moved, nothing written")
    for at in range(0, len(raw), 28):
        kind = struct.unpack_from("<H", raw, at)[0]
        vals = list(struct.unpack_from("<6f", raw, at + 4))
        if kind == 3:
            vals = [vals[0] + dx, vals[1] + dy, vals[2] + dx, vals[3] + dy, vals[4] + dx, vals[5] + dy]
        elif kind in (1, 2):
            vals[4] += dx
            vals[5] += dy
        struct.pack_into("<6f", raw, at + 4, *vals)
    return ("TAG", "penpot/path-data", "~b" + base64.b64encode(bytes(raw)).decode())


def move(objs: dict, sid: str, dx: float, dy: float) -> None:
    """Move a shape and everything in it, as one piece."""
    if not dx and not dy:
        return
    o = objs[sid]
    for k, d in (("~:x", dx), ("~:y", dy)):   # a group or a path may carry none of its own
        if isinstance(o.get(k), (int, float)):
            o[k] += d
    r = rect_of(o)
    for k, d in (("~:x", dx), ("~:x1", dx), ("~:x2", dx), ("~:y", dy), ("~:y1", dy), ("~:y2", dy)):
        r[k] += d
    for p in o.get("~:points", []):
        p = transit_body(p)
        p["~:x"] += dx
        p["~:y"] += dy
    for p in o.get("~:position-data") or []:
        p = transit_body(p)
        p["~:x"] += dx
        p["~:y"] += dy
    if o["~:type"] in ("~:path", "~:bool"):
        o["~:content"] = shift_path(o.get("~:content"), dx, dy)
    for c in o.get("~:shapes", []):
        move(objs, c, dx, dy)


def set_height(o: dict, h: float) -> None:
    r = rect_of(o)
    o["~:height"] = h
    r["~:height"] = h
    r["~:y2"] = r["~:y1"] + h
    pts = [transit_body(p) for p in o["~:points"]]
    pts[2]["~:y"] = pts[3]["~:y"] = r["~:y1"] + h


def set_width(o: dict, w: float) -> None:
    r = rect_of(o)
    o["~:width"] = w
    r["~:width"] = w
    r["~:x2"] = r["~:x1"] + w
    pts = [transit_body(p) for p in o["~:points"]]
    pts[1]["~:x"] = pts[2]["~:x"] = r["~:x1"] + w


def fit(objs: dict, o: dict, w: float) -> None:
    """Give a part another width and set what it holds again, the way its flex layout
    does: what fills shares the difference, what does not keeps its width and moves with
    the edge or the middle it is justified to. A row cloned from the pattern has the
    width the pattern happens to be drawn at; the column it goes into has its own."""
    by = w - rect_of(o)["~:width"]
    if abs(by) < 0.01:
        return
    set_width(o, w)
    if o.get("~:shape-ref"):
        o["~:touched"] = touched_with(o, "~:geometry-group")
    if str(o.get("~:layout", "")) != "~:flex":
        return
    items = []
    for q in (objs[c] for c in o.get("~:shapes", [])):
        if q.get("~:layout-item-absolute"):   # outside the flow: it hangs on the edge its constraint names
            move(objs, q["~:id"], {"right": by, "center": by / 2}.get(str(q.get("~:constraints-h", "")).split(":")[-1], 0), 0)
        elif not q.get("~:hidden"):
            items.append(q)

    def fills(q):
        return str(q.get("~:layout-item-h-sizing", "")).endswith("fill")

    way = str(o.get("~:layout-flex-dir", "~:row")).split(":")[-1]
    if way.startswith("column"):
        for q in items:
            if fills(q):
                fit(objs, q, rect_of(q)["~:width"] + by)
            else:   # the part's own word (align-self) goes before the frame's
                side = str(q.get("~:layout-item-align-self") or o.get("~:layout-align-items", "")).split(":")[-1]
                move(objs, q["~:id"], {"center": by / 2, "end": by}.get(side, 0), 0)
        return
    justify = str(o.get("~:layout-justify-content", "")).split(":")[-1]
    if way.endswith("reverse"):
        justify = {"start": "end", "end": "start"}.get(justify, justify)
    lines = {}
    for q in items:   # a frame that wraps holds several lines; each is set on its own
        lines.setdefault(round(rect_of(q)["~:y1"] + rect_of(q)["~:height"] / 2), []).append(q)
    for line in lines.values():
        line.sort(key=lambda q: rect_of(q)["~:x1"])
        filling = [q for q in line if fills(q)]
        n, moved = len(line), 0
        for i, q in enumerate(line):
            if filling:
                move(objs, q["~:id"], moved, 0)
                if fills(q):
                    fit(objs, q, rect_of(q)["~:width"] + by / len(filling))
                    moved += by / len(filling)
            else:
                move(objs, q["~:id"], {"end": by, "center": by / 2, "space-between": by * i / (n - 1) if n > 1 else 0,
                                       "space-around": by * (i + 0.5) / n, "space-evenly": by * (i + 1) / (n + 1)}.get(justify, 0), 0)


# --- measuring a text ----------------------------------------------------------
# Penpot keeps the measured box of every line of a text (position-data) and draws the
# line stretched to exactly that width. A text this script rewrites needs the width of
# its new words, or it stands squeezed (or, without a box, in a stand-in face) until the
# layer is entered in the editor (user 2026-12-12). The widths are read from the font
# files the system is built with (assets/fonts): the advance of every glyph, added up.
# Penpot's own boxes come out about 3 % narrower than that sum (the editor's browser
# measures the face it loaded, with kerning), so the sum is scaled by what the file
# itself says: the boxes of the texts no script wrote, face by face (calibrate).

FONTS = os.path.join(HERE, "..", "assets", "fonts")
WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold",
                700: "Bold", 800: "ExtraBold", 900: "Black"}
_ADVANCES = {}   # font file -> (units per em, {code point: advance}) or None
_SCALE = {}      # (family, weight) -> Penpot's width / the sum of the advances; "" -> over all faces


def calibrate(shapes) -> None:
    """Learn from texts the editor measured (one box each) how its widths relate to the sum
    of the advances, per face. `shapes`: text shapes no script wrote."""
    found = {}
    for o in shapes:
        boxes = o.get("~:position-data") or []
        if o.get("~:type") != "~:text" or len(boxes) != 1:
            continue
        box = transit_body(boxes[0])
        words = str(box.get("~:text", ""))
        if len(words.strip()) < 4 or str(box.get("~:text-transform", "none")) != "none" or str(box.get("~:letter-spacing", "normal")) not in ("normal", "0", "0px"):
            continue
        try:
            raw = text_width(words, str(box.get("~:font-family", "")), box.get("~:font-weight"), float(str(box["~:font-size"]).replace("px", "")),
                             italic=str(box.get("~:font-style")) == "italic", scaled=False)
        except (KeyError, ValueError):
            raw = None
        if raw:
            found.setdefault((str(box.get("~:font-family")), str(box.get("~:font-weight"))), []).append(box["~:width"] / raw)
    for face, ratios in found.items():
        ratios = sorted(r for r in ratios if 0.9 < r < 1.1)   # a box that is far off is no measurement of this face
        if len(ratios) >= 3:
            _SCALE[face] = ratios[len(ratios) // 2]
    if _SCALE:
        every = sorted(_SCALE.values())
        _SCALE[""] = every[len(every) // 2]


def font_file(family: str, weight, italic: bool = False) -> str | None:
    """The TTF of a face: assets/fonts/<family-in-kebab>/<Family>-<Weight>.ttf."""
    try:
        name = WEIGHT_NAMES[int(float(weight))]
    except (KeyError, TypeError, ValueError):
        return None
    if italic:
        name = "Italic" if name == "Regular" else name + "Italic"
    path = os.path.join(FONTS, family.lower().replace(" ", "-"), f"{family.replace(' ', '')}-{name}.ttf")
    return path if os.path.exists(path) else None


def advances(path: str):
    """(units per em, {code point: advance width}) of a TrueType file: head, hhea, hmtx and
    the Unicode cmap (format 4 or 12), read by hand - no font library on this machine."""
    if path in _ADVANCES:
        return _ADVANCES[path]
    data = open(path, "rb").read()
    tables = {}
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        tag, _, at, length = struct.unpack_from(">4sLLL", data, 12 + 16 * i)
        tables[tag.decode("latin-1")] = (at, length)
    try:
        em = struct.unpack_from(">H", data, tables["head"][0] + 18)[0]
        long_metrics = struct.unpack_from(">H", data, tables["hhea"][0] + 34)[0]
        hmtx = tables["hmtx"][0]
        widths = [struct.unpack_from(">H", data, hmtx + 4 * g)[0] for g in range(long_metrics)]
        cmap = tables["cmap"][0]
        subs = [struct.unpack_from(">HHL", data, cmap + 4 + 8 * i) for i in range(struct.unpack_from(">H", data, cmap + 2)[0])]
        glyph_of = {}
        for platform, encoding, off in sorted(subs, key=lambda t: (t[0] == 3 and t[1] == 10, t[0] == 0)):
            at = cmap + off
            fmt = struct.unpack_from(">H", data, at)[0]
            if fmt == 4 and (platform, encoding) in ((3, 1), (0, 3), (0, 4)):
                n = struct.unpack_from(">H", data, at + 6)[0] // 2
                ends = struct.unpack_from(f">{n}H", data, at + 14)
                starts = struct.unpack_from(f">{n}H", data, at + 16 + 2 * n)
                deltas = struct.unpack_from(f">{n}h", data, at + 16 + 4 * n)
                ranges_at = at + 16 + 6 * n
                offsets = struct.unpack_from(f">{n}H", data, ranges_at)
                for k in range(n):
                    for code in range(starts[k], min(ends[k], 0xFFFE) + 1):
                        if offsets[k]:
                            g = struct.unpack_from(">H", data, ranges_at + 2 * k + offsets[k] + 2 * (code - starts[k]))[0]
                            g = (g + deltas[k]) & 0xFFFF if g else 0
                        else:
                            g = (code + deltas[k]) & 0xFFFF
                        glyph_of[code] = g
            elif fmt == 12:
                for k in range(struct.unpack_from(">L", data, at + 12)[0]):
                    first, last, g0 = struct.unpack_from(">LLL", data, at + 16 + 12 * k)
                    for code in range(first, min(last, first + 70000) + 1):
                        glyph_of[code] = g0 + code - first
        out = (em, {code: widths[min(g, long_metrics - 1)] for code, g in glyph_of.items()})
    except (KeyError, struct.error, IndexError):
        out = None
    _ADVANCES[path] = out
    return out


def text_width(words: str, family: str, weight, size: float, spacing: float = 0, italic: bool = False, scaled: bool = True) -> float | None:
    """How wide a line of text is in a face, in px, as Penpot would measure it - None when
    the face cannot be measured (no file for it, a character the font does not hold, or
    nothing to calibrate against)."""
    path = font_file(family, weight, italic)
    table = advances(path) if path else None
    if not table:
        return None
    em, width_of = table
    if any(ord(ch) not in width_of for ch in words):
        return None
    raw = sum(width_of[ord(ch)] for ch in words) * size / em
    if not scaled:
        return raw
    scale = _SCALE.get((family, str(weight)), _SCALE.get(""))
    return raw * scale + spacing * len(words) if scale else None


def text_of(o: dict) -> str:
    return "".join(str(leaf.get("~:text", "")) for ps in o["~:content"].get("~:children", [])
                   for para in ps.get("~:children", []) for leaf in para.get("~:children", []))


def set_text(o: dict, words: str) -> float:
    """Write a text into a text layer of a copy, as an override. Returns by how much the
    layer grew wider (only a one-line text that hugs its words changes its width)."""
    was = text_of(o)
    if was == words:
        return 0
    para = o["~:content"]["~:children"][0]["~:children"][0]
    para["~:children"] = [{**para["~:children"][0], "~:text": words}]
    o["~:content"]["~:children"][0]["~:children"] = [para]
    o["~:content"]["~:children"] = o["~:content"]["~:children"][:1]
    leaf = para["~:children"][0]
    # the glyphs the page shows: a text set in capitals is measured in capitals
    transform = str(leaf.get("~:text-transform", "none") or "none")
    shown = {"none": words, "uppercase": words.upper(), "lowercase": words.lower()}.get(transform)
    spacing = 0
    try:
        spacing = float(str(leaf.get("~:letter-spacing", 0) or 0).replace("px", ""))
        measured = text_width(shown, str(leaf.get("~:font-family", "")), leaf.get("~:font-weight", 400),
                              float(str(leaf.get("~:font-size", 0)).replace("px", "")), spacing,
                              str(leaf.get("~:font-style", "")) == "italic") if shown is not None else None
    except ValueError:
        measured = None
    groups, grew = ["~:content-group", "~:text-content-text"], 0
    hugs = str(o.get("~:grow-type", "")).endswith("auto-width")
    old = rect_of(o)["~:width"]
    if hugs and (measured is not None or was):
        # the editor's box of a spaced text is its glyphs and one spacing more, rounded up
        # (read off 27 labels of the file: box = ceil(glyphs + letter-spacing))
        new = max(1, -(-(measured + spacing) // 1)) if measured is not None else max(1, round(old / len(was) * len(words)))
        grew = new - old
        set_width(o, new)
        groups.append("~:geometry-group")
    # the one measured box of a one-line text, with the new words at their own width; a text
    # that cannot be measured (or has several lines) loses its boxes and is measured by
    # the editor when the layer is entered
    boxes = o.get("~:position-data") or []
    align = str(para.get("~:text-align", "left"))
    if len(boxes) == 1 and measured is not None:
        box = transit_body(boxes[0])
        r = rect_of(o)
        room = r["~:width"] - measured
        box["~:text"] = words
        box["~:width"] = measured
        box["~:x"] = r["~:x1"] + (room if align == "right" else room / 2 if align == "center" else 0)
        if "~:x1" in box:   # not every box carries its edges beside x and width
            box["~:x1"] = box["~:x"]
            box["~:x2"] = box["~:x"] + measured
    else:
        o.pop("~:position-data", None)
    o["~:touched"] = touched_with(o, *groups)
    return grew


def kids(objs: dict, o: dict, name: str = "", kind: str = "") -> list:
    """Children top-down, optionally those whose name starts with `name` / of a type."""
    return [objs[c] for c in reversed(o.get("~:shapes", []))
            if str(objs[c].get("~:name", "")).startswith(name) and (not kind or objs[c]["~:type"] == f"~:{kind}")]


def grow_hug(objs: dict, o: dict, by: float) -> None:
    """A frame that hugs its content follows a text in it that grew."""
    if by and str(o.get("~:layout-item-h-sizing", "")).endswith("auto"):
        set_width(o, rect_of(o)["~:width"] + by)
        o["~:touched"] = touched_with(o, "~:geometry-group")


def flow_row(objs: dict, frame: dict) -> float:
    """Place the visible children of a row frame again after their widths changed: in
    lines (when the frame wraps), each line set as the frame justifies. Returns by how
    much the frame grew higher."""
    items = [o for o in kids(objs, frame) if not o.get("~:hidden")]
    if not items:
        return 0
    r, pad, gaps = rect_of(frame), frame.get("~:layout-padding") or {}, frame.get("~:layout-gap") or {}
    left, right = r["~:x1"] + pad.get("~:p4", 0), r["~:x2"] - pad.get("~:p2", 0)
    gap, row_gap = gaps.get("~:column-gap", 0), gaps.get("~:row-gap", 0)
    wraps = str(frame.get("~:layout-wrap-type", "")).endswith(":wrap")
    lines, line, used = [], [], 0
    for o in items:
        w = rect_of(o)["~:width"]
        if line and wraps and used + gap + w > right - left + 0.5:
            lines.append(line)
            line, used = [], 0
        used += (gap if line else 0) + w
        line.append(o)
    lines.append(line)
    line_h = max(rect_of(o)["~:height"] for o in items)
    top = min(rect_of(o)["~:y1"] for o in items)
    justify = str(frame.get("~:layout-justify-content", "")).split(":")[-1]
    align = str(frame.get("~:layout-align-items", "")).split(":")[-1]
    for n, line in enumerate(lines):
        total = sum(rect_of(o)["~:width"] for o in line) + gap * (len(line) - 1)
        x = {"end": right - total, "center": (left + right - total) / 2}.get(justify, left)
        # space-between: the room that is left goes between the items, a single one stands left
        between = gap + (right - left - total) / (len(line) - 1) if justify == "space-between" and len(line) > 1 else gap
        for o in line:
            orr = rect_of(o)
            # an item lower than its line stands where the frame aligns it
            down = {"center": (line_h - orr["~:height"]) / 2, "end": line_h - orr["~:height"]}.get(align, 0)
            move(objs, o["~:id"], x - orr["~:x1"], top + n * (line_h + row_gap) + down - orr["~:y1"])
            x += orr["~:width"] + between
    extra = (len(lines) - 1) * (line_h + row_gap)
    if extra:
        set_height(frame, r["~:height"] + extra)
    return extra


def hide(o: dict) -> None:
    o["~:hidden"] = True
    o["~:touched"] = touched_with(o, "~:visibility-group")


def is_chosen(option: dict) -> bool:
    """An option drawn as the chosen one: the lit key of a switch, the radio that is on."""
    name = str(option.get("~:name", "")).split(" (")[0]
    return ".selected" in name or name.endswith(".on")


def label_row(objs: dict, head: dict, p, swap=None) -> None:
    """The texts of a row: its label, and for a row of options (radios, or the keys of a
    switch) its options and which of them is chosen. `swap(option, sample)` puts a copy of
    the sample's component in the option's place and returns it."""
    for cell in kids(objs, head, "cell-label"):
        for label in kids(objs, cell, "label", "text"):
            grow_hug(objs, cell, set_text(label, vocab.param_label(p)))
    if vocab.param_kind(p) != "few" or not p.choices:
        return
    for cell in kids(objs, head, "cell-field"):
        rail = (kids(objs, cell, "select-switch") or [None])[0]   # the keys of a switch stand in its rail
        holder = rail or cell
        options = kids(objs, holder, "select-switch-option" if rail else "select-radio-option")
        if rail and len(options) < len(p.choices):
            sys.exit(f"{head.get('~:name')}: the switch is drawn with {len(options)} keys, {p.name} has {len(p.choices)} "
                     f"choices; draw more keys in the main (the rest is hidden per form)")
        # Which option is the chosen one is the parameter's start. A row is drawn with one
        # chosen option (`...selected...`, `....on`) and plain ones, in an order a copy cannot
        # change, so the option at the start's place is swapped for a copy of the chosen kind
        # and the drawn chosen one, where it stands elsewhere, for a plain one - what "swap
        # component" does in the editor (swap, see main). Without a start nothing is chosen.
        samples = {}
        for option in options:
            samples.setdefault(is_chosen(option), option)
        for i, option in enumerate(options):
            if i >= len(p.choices):
                hide(option)
                continue
            want = p.default not in (None, "") and str(p.choices[i]) == str(p.default)
            if is_chosen(option) != want and swap and want in samples:
                option = options[i] = swap(option, samples[want])
            if option.get("~:hidden"):
                option["~:hidden"] = False
                option["~:touched"] = touched_with(option, "~:visibility-group")
            for label in kids(objs, option, "label", "text"):
                grow_hug(objs, option, set_text(label, str(p.choices[i])))
        extra = flow_row(objs, holder) if options else 0
        if rail and options:
            # the rail hugs its keys: as wide as the ones that show, then placed again in its cell
            shown = [o for o in options if not o.get("~:hidden")]
            pad = rail.get("~:layout-padding") or {}
            set_width(rail, max(rect_of(o)["~:x2"] for o in shown) - rect_of(rail)["~:x1"] + pad.get("~:p2", 0))
            rail["~:touched"] = touched_with(rail, "~:geometry-group")
            extra = flow_row(objs, cell)
        if extra:   # a second line of options: the row is that much higher
            set_height(head, rect_of(head)["~:height"] + extra)


def stack(objs: dict, sid: str, stacks: set, rows: set, beside=frozenset()) -> None:
    """Lay a frame out as the column it is: children from the top, each after its
    margins and the gap; the frame is then as high as what it holds. Frames inside that
    are stacks themselves come first, so their height is known. A frame in `beside`
    holds columns that stand side by side (a wrapping row that is wide enough): each
    gets its share of the width, all start at the same top, the tallest is the height."""
    o = objs[sid]
    r = rect_of(o)
    pad = o.get("~:layout-padding") or {}
    gaps = o.get("~:layout-gap") or {}
    shown = [c for c in reversed(o.get("~:shapes", [])) if not objs[c].get("~:hidden")]
    if sid in beside and shown:
        gap_x = gaps.get("~:column-gap", 0)
        share = (r["~:width"] - pad.get("~:p2", 0) - pad.get("~:p4", 0) - gap_x * (len(shown) - 1)) / len(shown)
        x, tall = r["~:x1"] + pad.get("~:p4", 0), 0
        for c in shown:
            ch = objs[c]
            set_width(ch, share)
            if ch.get("~:shape-ref"):
                ch["~:touched"] = touched_with(ch, "~:geometry-group")
            cr = rect_of(ch)
            move(objs, c, x - cr["~:x1"], r["~:y1"] + pad.get("~:p1", 0) - cr["~:y1"])
            if c in stacks:
                stack(objs, c, stacks, rows, beside)
            tall = max(tall, rect_of(ch)["~:height"])
            x += share + gap_x
        if str(o.get("~:layout-item-v-sizing", "")).endswith("auto"):
            set_height(o, pad.get("~:p1", 0) + tall + pad.get("~:p3", 0))
        return
    gap = gaps.get("~:row-gap", 0)
    y = r["~:y1"] + pad.get("~:p1", 0)
    for i, c in enumerate(shown):
        if c in stacks:
            stack(objs, c, stacks, rows, beside)
        ch = objs[c]
        cr = rect_of(ch)
        m = ch.get("~:layout-item-margin") or {}
        y += m.get("~:m1", 0)
        dx = (r["~:x1"] + pad.get("~:p4", 0) + m.get("~:m4", 0) - cr["~:x1"]) if c in rows else 0
        move(objs, c, dx, y - cr["~:y1"])
        y += cr["~:height"] + m.get("~:m3", 0) + (gap if i < len(shown) - 1 else 0)
    if shown and str(o.get("~:layout-item-v-sizing", "")).endswith("auto"):
        set_height(o, y + pad.get("~:p3", 0) - r["~:y1"])


LINKS = ("~:main-instance", "~:component-root", "~:component-id", "~:component-file", "~:shape-ref", "~:touched")


def detach(new: dict, everything: dict, o: dict) -> None:
    """Loose a copy from its main the way Penpot's own detach does: its plain layers
    lose every link; a copy placed inside (the chevron, a row) becomes a copy of its own
    and points one main further, at the component it is a copy of. `new` holds the
    shapes being built, `everything` every shape of the file (the mains)."""
    for k in LINKS:
        o.pop(k, None)
    for c in o.get("~:shapes", []):
        child = new[c]
        if child.get("~:component-id"):
            child["~:component-root"] = True
            todo = [child]
            while todo:
                q = todo.pop()
                further = everything.get(q.get("~:shape-ref"), {}).get("~:shape-ref")
                if further:
                    q["~:shape-ref"] = further
                todo.extend(new[x] for x in q.get("~:shapes", []))
        else:
            detach(new, everything, child)


# --- cloning -----------------------------------------------------------------

def clone(objs: dict, root: str, parent: str, frame: str, leave_out=lambda o: False) -> tuple[list, dict]:
    """A deep copy of a shape tree under new ids: (shapes, parents first; {old id: new id}).
    Links to main components (shape-ref, component-id) stay as they are - that is what
    makes the clone a copy of the same component, as Penpot's own duplicate does."""
    ids, order = {}, []

    def walk(sid):
        o = objs[sid]
        ids[sid] = t_uuid()
        order.append(sid)
        for c in o.get("~:shapes", []):
            if not leave_out(objs[c]):
                walk(c)

    walk(root)
    out = []
    for sid in order:
        o = copy.deepcopy(objs[sid])
        o["~:id"] = ids[sid]
        o["~:parent-id"] = ids.get(o["~:parent-id"], parent)
        o["~:frame-id"] = ids.get(o["~:frame-id"], frame)
        if "~:shapes" in o:
            o["~:shapes"] = [ids[c] for c in o["~:shapes"] if c in ids]
        out.append(o)
    return out, ids


def is_row(o: dict) -> bool:
    return o.get("~:type") == "~:frame" and str(o.get("~:name", "")).startswith("row-")


def touched_with(o: dict, *groups: str) -> tuple:
    """The overrides of a copy's head, without the swap slot of the place it came from."""
    was = transit_body(o["~:touched"]) if isinstance(o.get("~:touched"), tuple) else []
    keep = [t for t in was if not str(t).startswith("~:swap-slot")]
    return ("TAG", "set", keep + [g for g in groups if g not in keep])


def frame_named(objs: dict, name: str) -> dict:
    hits = [o for o in objs.values() if o.get("~:name") == name and o.get("~:type") == "~:frame"]
    if len(hits) != 1:
        sys.exit(f"{len(hits)} frame(s) named {name!r} on page {PAGE!r}; one is needed")
    return hits[0]


def child_named(objs: dict, parent: dict, name: str, nth: int = 0) -> dict:
    hits = [objs[c] for c in reversed(parent.get("~:shapes", [])) if str(objs[c].get("~:name", "")).startswith(name)]
    if len(hits) <= nth:
        sys.exit(f"{parent.get('~:name')!r} holds no {name!r} (number {nth + 1}); the skeleton is not built as expected")
    return hits[nth]


# --- a form that was arranged by hand ------------------------------------------

def arrangement(objs: dict, form: dict) -> dict:
    """How a form is arranged, down to its rows and their cells: {path: (hidden, place
    among its siblings, x, width)}, x measured from the form's left edge. A path names
    the frames from the form to the part (`panel / cols / col#2 / row-… (ratio)`). What
    a row holds inside is its component's business, but for the cells that stand for a
    parameter; another copy of a component (the title, a port) is a part with a place -
    its size follows its words. What is hidden is switched off: nothing in it is looked
    at. Heights and the places down the form are left out on purpose: they follow the
    words in the rows, which the editor measures and this script only estimates."""
    base, out = rect_of(form), {}

    def walk(o, path, in_row):
        seen, at = {}, 0
        for c in reversed(o.get("~:shapes", [])):
            q = objs.get(c)
            if q is None:
                continue
            n = str(q.get("~:name", ""))
            seen[n] = seen.get(n, 0) + 1
            if in_row and "(" not in n:
                continue
            here = path + (n if seen[n] == 1 else f"{n}#{seen[n]}",)
            r, copy_ = rect_of(q), bool(q.get("~:component-id")) and not is_row(q)
            out[" / ".join(here)] = (bool(q.get("~:hidden")), at, None if copy_ else r["~:x1"] - base["~:x1"], None if copy_ else r["~:width"])
            at += 1
            if q.get("~:hidden") or in_row or copy_:
                continue
            walk(q, here, is_row(q))

    walk(form, (), False)
    return out


def marks_of_hand(stands: dict, built: dict) -> list[str]:
    """What tells a form that stands apart from the one this script would build now -
    the marks of a hand: a part moved to another place in the order or into another
    column, set in or out, hidden or shown, added or taken out. Where the vocabulary has
    moved on since the form was built (a parameter more or less), a row that only one
    of the two holds is the vocabulary's doing and no mark - unless the other holds it
    too, somewhere else."""
    said = []
    home = lambda path: path.rsplit(" / ", 1)[0] if " / " in path else ""   # noqa: E731
    last = lambda path: path.rsplit(" / ", 1)[-1].split("#")[0]            # noqa: E731
    both = [path for path in stands if path in built]
    for path in both:
        a, b = stands[path], built[path]
        if a[0] != b[0]:
            said.append(f"{'hidden' if a[0] else 'shown'}: {path}")
        elif not a[0] and a[2] is not None and b[2] is not None and (abs(a[2] - b[2]) > 1.5 or abs(a[3] - b[3]) > 1.5):
            said.append(f"set in or out: {path} (x {a[2]:.0f}, {a[3]:.0f} wide; built x {b[2]:.0f}, {b[3]:.0f} wide)")
    for parent in sorted({home(path) for path in both}):
        kids = [path for path in both if home(path) == parent]
        if sorted(kids, key=lambda k: stands[k][1]) != sorted(kids, key=lambda k: built[k][1]):
            said.append(f"another order in: {parent or 'the form'}")
    names = lambda held: {last(path) for path in held if "(" in last(path)}   # noqa: E731
    same_parameters = names(stands) == names(built)
    for path in sorted(set(stands) - set(built)):
        elsewhere = "(" in last(path) and any(last(other) == last(path) for other in set(built) - set(stands))
        if elsewhere:
            said.append(f"in another column or part: {last(path)} (stands in {home(path)})")
        elif same_parameters or "(" not in last(path):
            said.append(f"added: {path}")
    for path in sorted(set(built) - set(stands)):
        elsewhere = "(" in last(path) and any(last(other) == last(path) for other in set(stands) - set(built))
        if not elsewhere and (same_parameters or "(" not in last(path)):
            said.append(f"not there: {path}")
    return said

def settle_overrides(api, fid) -> None:
    """Last step of a write: the override guard notes what this script set in copies
    (see penpot-override-guard.settle). A check, never a reason to fail the build."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("penpot_override_guard", os.path.join(HERE, "penpot-override-guard.py"))
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        print(guard.settle(api, fid))
    except Exception as exc:   # noqa: BLE001 - see above
        print(f"guard: could not run ({exc}); run scripts/penpot-doctor.py check")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("vocab")
    ap.add_argument("--left", type=int, default=0, metavar="N",
                    help="how many rows of the parameters stand in the first column (default: half of them)")
    ap.add_argument("--advanced-left", type=int, default=0, metavar="N",
                    help="how many rows of the advanced settings stand in the expander's first column "
                         "(default: half of them)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--replace", action="store_true", help="delete the form this script built before, then build it anew")
    ap.add_argument("--hand-drawn-too", action="store_true",
                    help="with --replace: also a form that was arranged by hand - what the hand did to it is gone")
    ap.add_argument("--wide", action="store_true",
                    help="the two columns side by side instead of one below the other: the form is twice a column "
                         "wide plus the gap between them. For a form that is too tall as one stack (pixeltext.render)")
    ap.add_argument("--double", action="append", default=[], metavar="A,B",
                    help="two number parameters that stand next to each other in the vocabulary share one row "
                         "(row-value-double: `cell-left (A)`, `cell-right (B)`); may be given several times")
    ap.add_argument("--triple", action="append", default=[], metavar="A,B,C",
                    help="three on/off parameters next to each other share one row (row-toggle-tripple), "
                         "or three numbers (row-value-tripple)")
    ap.add_argument("--many", action="append", default=[], metavar="[TITLE:]A,B,...",
                    help="dials next to each other in the vocabulary share one row, one slider below the other "
                         "(row-slider-many: `input-slider-labeled (A)`); without a title the row's label is hidden")
    ap.add_argument("--filter", action="append", default=[], metavar="[TITLE:]A,B,C",
                    help="a field, how it is compared and the value share one row under one label (row-filter-full)")
    ap.add_argument("--switch", action="append", default=[], metavar="A[,B...]",
                    help="choices that get the keys of a switch (row-select-switch-fourth) instead of radios")
    ap.add_argument("--row", action="append", default=[], metavar="A=ROW[,B=ROW]",
                    help="another row for a parameter than its kind has (`model=row-pulldown-third`)")
    ap.add_argument("--start", action="append", default=[], metavar="A=VALUE[,B=VALUE]",
                    help="the value the form proposes for a parameter (`steps=25`), written into its bracket")
    ap.add_argument("--preview", action="store_true",
                    help="a preview and its trigger on top of the second column (needs advanced parameters)")
    args = ap.parse_args()

    # `pattern`: not a vocabulary's form but the pattern form itself, put into the frame as
    # it is drawn now - every row the old pattern holds in its columns, in the same column
    # and order; the expander keeps the sample rows the frame is drawn with. The old
    # pattern is not deleted: it is renamed (OLD_PATTERN) and stays where it is.
    is_pattern = args.vocab == "pattern"
    op = types.SimpleNamespace(name="pattern", label="Pattern", params=()) if is_pattern else \
        next((o for o in vocab.all_ops() if o.name == args.vocab), None)
    if not op:
        sys.exit(f"no vocabulary named {args.vocab!r}")
    kinds = row_of_kind()
    api = Penpot()
    fid = api.resolve_file(args.file)
    page_id, objs = page_objects(api, fid)

    name = f"vocab.default.large ({op.name})"
    drawn = [o for o in objs.values() if o.get("~:name") == name and o.get("~:type") == "~:frame"]
    if drawn and not args.replace:
        sys.exit(f"{name!r} is drawn already; this script builds new forms only")
    if len(drawn) > 1:
        sys.exit(f"{name!r} is not replaced: {len(drawn)} frames carry the name")
    old_form = []   # the old form, children before their parents

    def fell(sid):
        for c in objs[sid].get("~:shapes", []):
            if c in objs:
                fell(c)
        old_form.append(sid)

    if drawn and not is_pattern:
        fell(drawn[0]["~:id"])
        # out of the picture before anything is planned: the new form must not be placed around the old one
        host_of_old = objs[drawn[0]["~:parent-id"]]
        host_of_old["~:shapes"] = [c for c in host_of_old["~:shapes"] if c != drawn[0]["~:id"]]
    like = frame_named(objs, SHELL)
    pattern = frame_named(objs, PATTERN)
    pattern_rows = {}
    frozen = set()   # rows of the pattern itself: a copy of the same name elsewhere does not replace them

    def collect(sid):
        for c in objs[sid].get("~:shapes", []):
            if is_row(objs[c]):
                # a row that stands on its own (component-root) beats one of the same name
                # inside the expander's copy: that one is a layer of the expander's main
                known = pattern_rows.get(objs[c]["~:name"])
                if not (frozen and objs[c]["~:name"] in frozen) and not (known and known.get("~:component-root") and not objs[c].get("~:component-root")):
                    pattern_rows[objs[c]["~:name"]] = objs[c]
            else:
                collect(c)

    collect(pattern["~:id"])
    # A row placed in the pattern that was there before the frame changed (OLD_PATTERN) still
    # counts, and is said: it belongs into the pattern that is read.
    frozen.update(pattern_rows)
    for old in [o for o in objs.values() if o.get("~:name") == OLD_PATTERN and o.get("~:type") == "~:frame"]:
        collect(old["~:id"])
    stray = sorted(set(pattern_rows) - frozen)

    plain = [p for p in op.params if not p.advanced]
    adv = [p for p in op.params if p.advanced]
    if len(adv) < 2:   # an expander for one row hides more than it tidies: it stands with the others, last
        plain, adv = plain + adv, []
    plan = []
    for p in op.params:
        kind = vocab.param_kind(p)
        src = f"{kinds[kind]}.default ({kind})"
        if src not in pattern_rows and kind == "color":
            src = f"{kinds['text']}.default (text)"   # no row for one colour yet: typed as text
        if src not in pattern_rows:
            sys.exit(f"the pattern has no row {src!r} for {p.name} ({kind})")
        plan.append((p, kind, src))
    # Parameters that share a row (--double length,fps; --triple; --many). Which ones is the
    # designer's call, not the vocabulary's, so it is said on the command line. The row is
    # cloned from its copy in the pattern, which carries no bracket of its own: the brackets
    # go on its cells (or, in a row of sliders, on each slider).
    names = [q.name for q in op.params]
    shared = {}   # first parameter of a shared row -> (row, its parameters, title)
    labels = {}   # parameter -> the label it gets in this form instead of the vocabulary's

    def kind_of(raw):
        first = raw.rpartition(":")[2].split(",")[0].partition("=")[0].strip()
        return vocab.param_kind(op.params[names.index(first)]) if first in names else ""

    def share(option, raw, row, kinds_, sizes):
        # `Title:a,b` names the row (--many); `a=Label` gives a parameter a label of its own in
        # this form, where the vocabulary's is too long for its cell (`motion_blur=Blur`)
        title, _, listed = raw.rpartition(":")
        want = []
        for item in listed.split(","):
            name_, _, own = item.strip().partition("=")
            want.append(name_.strip())
            if own:
                labels[name_.strip()] = own.strip()
        # the row stands where its first parameter stands in the vocabulary; the others join it
        # there, wherever they are declared (seed, steps and cfg of a generator)
        if any(n not in names for n in want) or len(set(want)) != len(want):
            sys.exit(f"{option} {raw}: all must be parameters of {op.name}, each once")
        ps = [op.params[names.index(n)] for n in want]
        if len(ps) not in sizes:
            sys.exit(f"{option} {raw}: {len(ps)} parameters do not fit {row}")
        if any(vocab.param_kind(q) not in kinds_ for q in ps) or len({q in adv for q in ps}) != 1:
            sys.exit(f"{option} {raw}: parameters of the kind {' or '.join(kinds_)} in the same part of the form (column or expander) "
                     f"are needed; these are {[vocab.param_kind(q) for q in ps]}")
        if row not in pattern_rows:
            sys.exit(f"the pattern has no row {row!r}; place a copy of it there")
        shared[want[0]] = (row, ps, title)

    numbers = ("number", "dial")   # a dial is a number with a range: it may stand in a number's cell
    for raw in args.double:   # two numbers or two colours: the kind of the first says which row
        colours = kind_of(raw) == "color"
        share("--double", raw, COLOR_ROW if colours else DOUBLE_ROW, ("color",) if colours else numbers, (2,))
    for raw in args.triple:   # three toggles or three numbers
        toggles = kind_of(raw) == "bool"
        share("--triple", raw, TRIPLE_ROW if toggles else VALUE_TRIPLE, ("bool",) if toggles else numbers, (3,))
    for raw in args.many:
        share("--many", raw, MANY_ROW, ("dial",), range(2, 99))
    for raw in args.filter:   # a field, how it is compared, the value: three cells under one label
        share("--filter", raw, FILTER_ROW, ("many", "few", "text", "number"), (3,))
    # --row: the designer takes another row for a parameter than its kind has in the pattern
    # (a pulldown at a third, a list for a text). The row is the pattern's copy of that
    # name without a bracket; what the field in it offers stays the vocabulary's.
    # --start: the value a form proposes where the designer wants another one than the
    # vocabulary's own start. It is written behind the parameter in the bracket
    # (`cell-middle (steps=25)`): the compiler reads it from there into the defaults the
    # runner lays over the vocabulary (vocab_defaults.json), so it has to survive a rebuild.
    starts = {}
    for raw in args.start:
        for item in raw.split(","):
            n, _, value = (x.strip() for x in item.partition("="))
            if n not in names or value == "":
                sys.exit(f"--start {item}: PARAMETER=VALUE with a parameter of {op.name} is needed")
            starts[n] = value

    def tag(q):
        return f"{q.name}={starts[q.name]}" if q.name in starts else q.name

    row_for = {}
    for raw in args.row:
        for item in raw.split(","):
            n, _, row = (x.strip() for x in item.partition("="))
            row = row if row.endswith(".default") else row + ".default"
            if n not in names:
                sys.exit(f"--row {item}: {n!r} is no parameter of {op.name}")
            # the pattern's copy of that name, or the one that stands there for a kind (`row (takes)`)
            row = row if row in pattern_rows else next((k for k in pattern_rows if k.startswith(row + " (")), row)
            if row not in pattern_rows:
                sys.exit(f"--row {item}: the pattern has no row {row!r}; place a copy of it there")
            row_for[n] = row
    followers = {q.name for _, ps, _ in shared.values() for q in ps[1:]}
    switched = {n.strip() for raw in args.switch for n in raw.split(",")}
    for n in switched:
        if n not in names or vocab.param_kind(op.params[names.index(n)]) != "few":
            sys.exit(f"--switch {n}: a parameter of {op.name} with a few fixed choices is needed")
        if SWITCH_ROW not in pattern_rows:
            sys.exit(f"the pattern has no row {SWITCH_ROW!r}; place a copy of it there")
    if args.preview:
        if not adv:
            sys.exit("--preview stands on top of the second column; this vocabulary has none (no advanced parameters)")
        for row in PREVIEW_ROWS:
            if row not in pattern_rows:
                sys.exit(f"the pattern has no row {row!r}; place a copy of it there")

    # The skeleton: the frame every step has (`vocab.default.large`: ports, panel, header,
    # cols, advanced with its expander, footer) without the sample rows it is drawn with.
    # It is taken from the main and stands on its own afterwards - a form holds other rows
    # than the main, so it cannot be its copy; what the main holds as copies (ports, title,
    # expander, the footer's trigger row) stay copies. The forms stand on another board
    # than the main: where this vocabulary's list is, or where the forms are.
    others = [o for o in objs.values() if o.get("~:type") == "~:frame" and str(o.get("~:name", "")).startswith("vocab.default.large (")
              and o.get("~:name") != PATTERN and o["~:id"] not in old_form]
    lists = [o for o in objs.values() if o.get("~:name") == f"playground list ({op.name})"]
    stands = drawn[0] if drawn else (others[0] if others else None)
    if not (lists or stands):
        sys.exit(f"no place for the form: neither a list `playground list ({op.name})` nor another form is on the page")
    parent = (lists[0] if lists else stands)["~:parent-id"]
    board = (stands or lists[0])["~:frame-id"]

    def in_expander(o):
        while o is not None and not str(o.get("~:name", "")).startswith("form-expander"):
            o = objs.get(o.get("~:parent-id")) if o.get("~:parent-id") != o.get("~:id") else None
        return o is not None

    def leave_out(o):
        held_by = str(objs[o["~:parent-id"]].get("~:name", ""))
        if is_pattern and in_expander(o):
            return False   # the pattern shows how a row sits in the expander: its sample rows stay
        return is_row(o) and held_by != "footer"   # the footer's trigger row is part of the frame

    shapes, ids = clone(objs, like["~:id"], parent, board, leave_out)
    new = {o["~:id"]: o for o in shapes}
    form = new[ids[like["~:id"]]]
    form["~:name"] = name
    for k in ("~:main-instance", "~:component-root", "~:component-id", "~:component-file", "~:shape-ref"):
        form.pop(k, None)
    panel = child_named(new, form, "panel")
    header = child_named(new, panel, "header")
    cols = child_named(new, panel, "cols")
    col_a = child_named(new, cols, "col", 0)
    col_b = child_named(new, cols, "col", 1)
    advanced = child_named(new, panel, "advanced")
    expander = child_named(new, advanced, "form-expander")
    ecols = child_named(new, expander, "cols")
    ecol_a = child_named(new, ecols, "col", 0)
    ecol_b = child_named(new, ecols, "col", 1)
    footer = child_named(new, panel, "footer")
    for title in kids(new, header, "input-title"):
        for words in kids(new, title, "", "text"):
            grow_hug(new, title, set_text(words, op.label or op.name))

    def drop(o):
        """Take a part of the skeleton out, with all it holds."""
        gone = set()

        def walk(sid):
            gone.add(sid)
            for c in new[sid].get("~:shapes", []):
                walk(c)

        walk(o["~:id"])
        holder = new[o["~:parent-id"]]
        holder["~:shapes"] = [c for c in holder["~:shapes"] if c != o["~:id"]]
        shapes[:] = [x for x in shapes if x["~:id"] not in gone]
        for sid in gone:
            new.pop(sid)

    row_ids = set()
    head_of = {}   # parameter -> the row it stands in
    everything = all_objects(api, fid)   # the mains of the primitives live on another page
    calibrate(o for sid, o in everything.items() if sid not in objs)   # the page of the forms is where scripts write

    if adv and advanced.get("~:hidden"):
        advanced.pop("~:hidden")   # the frame may be drawn with the part switched off; a form with advanced parameters shows it
    if not is_pattern:
        # The expander of a form holds this vocabulary's rows, not the sample rows of its
        # main: as a copy it was put back to the main's rows when the main changed, and the
        # form's rows were gone (2026-12-12, four forms). So it stands on its own here, as
        # the form's other frames do.
        detach(new, everything, expander)

    def swap(option, sample):
        """Put a copy of the component `sample` is a copy of in the place of `option`, both
        nested copies in a row that is being built. The new copy is made from the main, as
        the editor's "swap component" makes it: every layer points at its twin in the main
        (shape-ref), the head names the component and carries the swap slot - the layer of
        the row's main whose place it takes - so Penpot knows the copy was swapped and
        "reset overrides" brings the drawn option back. Nothing that exists is changed:
        the row is not written yet."""
        main_ = next((o for o in everything.values() if o.get("~:main-instance")
                      and o.get("~:component-id") == sample.get("~:component-id")), None)
        if main_ is None:
            return option
        parent = new[option["~:parent-id"]]
        fresh, twins = clone(everything, main_["~:id"], parent["~:id"], parent["~:id"])
        twin_of = {v: k for k, v in twins.items()}
        for o in fresh:
            o["~:shape-ref"] = twin_of[o["~:id"]]
            for k in ("~:main-instance", "~:component-root", "~:touched"):
                o.pop(k, None)
        head_ = fresh[0]
        was = transit_body(option["~:touched"]) if isinstance(option.get("~:touched"), tuple) else []
        slot = next((t for t in was if str(t).startswith("~:swap-slot")), None) or f"~:swap-slot-{str(option['~:shape-ref'])[2:]}"
        head_["~:touched"] = ("TAG", "set", [slot])
        # the place among its neighbours is the old one's; what a main carries for its own place on its board is not
        for k in [k for k in head_ if k.startswith("~:layout-item-")]:
            head_.pop(k)
        for k in [k for k in option if k.startswith("~:layout-item-")]:
            head_[k] = option[k]
        for o in fresh:
            new[o["~:id"]] = o
        was_at, now_at = rect_of(option), rect_of(head_)
        move(new, head_["~:id"], was_at["~:x1"] - now_at["~:x1"], was_at["~:y1"] - now_at["~:y1"])
        gone = set()

        def fell_(sid):
            gone.add(sid)
            for c in new[sid].get("~:shapes", []):
                fell_(c)

        fell_(option["~:id"])
        for sid in gone:
            new.pop(sid)
        shapes[:] = [o for o in shapes if o["~:id"] not in gone] + fresh
        parent["~:shapes"] = [head_["~:id"] if c == option["~:id"] else c for c in parent["~:shapes"]]
        swapped.append(str(head_.get("~:name")))
        return head_

    swapped = []

    def place(source, into, in_expander):
        """A clone of a pattern row under `into`, with the side margin of its place."""
        rs, _ = clone(objs, pattern_rows[source]["~:id"], into["~:id"], into["~:id"])
        head = rs[0]
        head["~:component-root"] = True
        side = 0 if in_expander else 20
        for o in rs:
            new[o["~:id"]] = o
        # the pattern may be drawn at any width; the row gets the width of its place
        fit(new, head, rect_of(into)["~:width"] - 2 * side)
        head["~:layout-item-margin"] = {**(head.get("~:layout-item-margin") or {}), "~:m2": side, "~:m4": side}
        token = "space.000" if in_expander else "space.020"
        head["~:applied-tokens"] = {**(head.get("~:applied-tokens") or {}), "~:m2": token, "~:m4": token}
        head["~:touched"] = touched_with(head, "~:name-group", *(["~:layout-item-margin"] if in_expander else []))
        shapes.extend(rs)
        row_ids.add(head["~:id"])
        return head

    def add_rows(params, into, in_expander):
        heads = []
        for p, kind, src in [t for p_ in params for t in plan if t[0] is p_]:
            if p.name in followers:
                continue   # stands in the row of a parameter before it
            row, ps, title = shared.get(p.name, (None, [p], ""))
            source = row or (SWITCH_ROW if p.name in switched else row_for.get(p.name, src))
            head = place(source, into, in_expander)
            head["~:name"] = row or f"{source.split('.')[0]}.default ({tag(p)})"
            for q in ps:
                head_of[q.name] = head["~:id"]
            if row == MANY_ROW:
                field = kids(new, head, "cell-field")[0]
                sliders = kids(new, field, "input-slider")
                if len(sliders) < len(ps):
                    sys.exit(f"{MANY_ROW} is drawn with {len(sliders)} sliders, {len(ps)} are asked for; "
                             f"draw more in the main (the rest is hidden per form)")
                for i, slider in enumerate(sliders):
                    if i >= len(ps):
                        hide(slider)
                        continue
                    # without the state: the compiler reads `type (parameter)` on a copy as the field of
                    # that parameter, and `type.default (word)` as a content sample
                    slider["~:name"] = f"{str(slider['~:name']).split(' (')[0].split('.')[0]} ({tag(ps[i])})"
                    slider["~:touched"] = touched_with(slider, "~:name-group")
                    for part in kids(new, slider, "head"):
                        for label in kids(new, part, "label", "text"):
                            set_text(label, labels.get(ps[i].name) or vocab.param_label(ps[i]))
                for cell in kids(new, head, "cell-label"):
                    if title:
                        for label in kids(new, cell, "label", "text"):
                            grow_hug(new, cell, set_text(label, title))
                    else:
                        hide(cell)
                # the row is a stack itself: fewer sliders or no label make it lower
                stack(new, head["~:id"], {head["~:id"], field["~:id"]}, set())
            elif row:
                if row == FILTER_ROW:   # one label for the three: the title, or the first parameter's
                    for held in kids(new, head, "cell-label"):
                        for label in kids(new, held, "label", "text"):
                            grow_hug(new, held, set_text(label, title or labels.get(ps[0].name) or vocab.param_label(ps[0])))
                for side, q in zip(CELLS[len(ps)], ps):
                    # the cells stand in the row itself or one frame further in (row-filter-full: `row`)
                    cell = (kids(new, head, side) or [c for inner in kids(new, head) for c in kids(new, inner, side)])[0]
                    cell["~:name"] = f"{side} ({tag(q)})"
                    cell["~:touched"] = touched_with(cell, "~:name-group")
                    for held in kids(new, cell, "cell-label"):
                        for label in kids(new, held, "label", "text"):
                            grow_hug(new, held, set_text(label, labels.get(q.name) or vocab.param_label(q)))
            else:
                label_row(new, head, p, swap)
            heads.append(head["~:id"])
        # a frame lists its children bottom-up: what is there (the divider) stays on top
        into["~:shapes"] = list(reversed(heads)) + into["~:shapes"]

    # Where the rows go. The frame is drawn with two columns for the parameters and two for
    # the advanced ones, in rows that wrap: at the width of a step the second column stands
    # below the first, pulled wider they stand side by side. Both columns are filled, so a
    # form keeps that behaviour: the first half of the rows left, the second half right
    # (--left / --advanced-left say otherwise). With a preview the parameters stay left
    # and the preview is the right column.
    def heads_of(params):
        return [p for p in params if p.name not in followers]

    def with_followers(heads):
        return [q for p in heads for q in shared.get(p.name, (None, [p], ""))[1]]

    wide = args.wide
    heads = heads_of(plain)
    left = len(heads) if args.preview else (args.left or (len(heads) + 1) // 2)
    plain_a, plain_b = with_followers(heads[:left]), with_followers(heads[left:])
    add_rows(plain_a, col_a, False)
    add_rows(plain_b, col_b, False)
    if is_pattern:
        old_cols = kids(objs, child_named(objs, child_named(objs, pattern, "panel"), "cols"), "col")
        for old, col in zip(old_cols, (col_a, col_b)):
            heads = []
            for row in [r for r in kids(objs, old) if is_row(r)]:
                rs, _ = clone(objs, row["~:id"], col["~:id"], col["~:id"])
                for o in rs:
                    new[o["~:id"]] = o
                shapes.extend(rs)
                row_ids.add(rs[0]["~:id"])
                heads.append(rs[0]["~:id"])
            col["~:shapes"] = list(reversed(heads)) + col["~:shapes"]
    if adv:
        heads = heads_of(adv)
        left = args.advanced_left or (len(heads) + 1) // 2
        add_rows(with_followers(heads[:left]), ecol_a, True)
        add_rows(with_followers(heads[left:]), ecol_b, True)
    if args.preview:
        # on top of the second column: the picture, then the trigger that asks for it.
        # Neither stands for a parameter. The trigger row is drawn with two triggers and a
        # label: one trigger with its words is enough here.
        picture = place(PREVIEW_ROWS[0], col_b, False)
        ask = place(PREVIEW_ROWS[1], col_b, False)
        for cell in kids(new, ask, "cell-label"):
            hide(cell)
        field = kids(new, ask, "cell-field")[0]
        triggers = kids(new, field, "trigger")
        for extra in triggers[:-1]:
            hide(extra)
        for words in kids(new, triggers[-1], "", "text"):
            grow_hug(new, triggers[-1], set_text(words, PREVIEW_TRIGGER))
        flow_row(new, field)
        stack(new, ask["~:id"], {ask["~:id"]}, set())
        lines = [c for c in col_b["~:shapes"] if "static-divider" in str(new[c].get("~:name", ""))]
        col_b["~:shapes"] = [c for c in col_b["~:shapes"] if c not in lines] + [ask["~:id"], picture["~:id"]] + lines

    def rows_in(col):
        return [c for c in col.get("~:shapes", []) if c in row_ids]

    # what stays empty goes: a second column without rows (a single parameter), the advanced
    # settings of a vocabulary that has none (with the line above them)
    if not rows_in(col_b):
        drop(col_b)
        col_b = None
    if adv and not rows_in(ecol_b):
        drop(ecol_b)
        ecol_b = None
    if not is_pattern:
        # The footer holds the trigger of a command. A step of a flow has none - the run
        # starts it - so the footer and the line above it are switched off here and can be
        # switched on where a form becomes a command (user 2026-12-12).
        parts = list(reversed(panel["~:shapes"]))
        above = new[parts[parts.index(footer["~:id"]) - 1]]
        for o in [footer] + ([above] if "static-divider" in str(above.get("~:name", "")) else []):
            o["~:hidden"] = True
            if o.get("~:shape-ref"):
                o["~:touched"] = touched_with(o, "~:visibility-group")
    if not adv and not is_pattern:
        # no advanced parameters: the part and the line above it are switched off, not taken
        # out - every form keeps the whole frame, as it does with the footer
        parts = list(reversed(panel["~:shapes"]))
        above = new[parts[parts.index(advanced["~:id"]) - 1]]
        for o in [advanced] + ([above] if "static-divider" in str(above.get("~:name", "")) else []):
            o["~:hidden"] = True
            if o.get("~:shape-ref"):
                o["~:touched"] = touched_with(o, "~:visibility-group")
        advanced = expander = ecols = ecol_a = ecol_b = None

    # Place: where the form it replaces stands; else in the column of the vocabulary's own list (`playground list (<op>)`, written by
    # penpot-vocab-list.py at the place where the form gets built), on the height the forms
    # stand on; without a list, or wide (the lists stand 612 apart), right of everything on
    # the board's content frame.
    host = objs[parent]
    lr = rect_of(like)
    if drawn:   # built again: it takes the place of the form it replaces, wherever that was moved to
        left = rect_of(drawn[0])["~:x1"]
    elif lists and not wide:
        left = rect_of(lists[0])["~:x1"]
    else:
        left = max(rect_of(objs[c])["~:x2"] for c in host["~:shapes"]) + GAP_TO_NEIGHBOUR
    top = rect_of(stands)["~:y1"] if stands else rect_of(lists[0])["~:y2"] + GAP_TO_NEIGHBOUR
    move(new, form["~:id"], left - lr["~:x1"], top - lr["~:y1"])

    beside = set()
    if wide:
        # Side by side. `cols` is a row that wraps, each column fills and is at least 320
        # wide: at twice a column plus the gap the two stand side by side - what Penpot
        # does by itself once the frame is that wide. Worked out here, as everything else:
        # every part that fills the width grows by a column and the gap, what hangs on the
        # right edge (the dot in the header, the expander's chevron) or the middle (the
        # ports) moves along. A row keeps the width it was cloned at; in a column that
        # came out wider (the expander's) Penpot fits it at the next touch.
        grow = rect_of(col_a)["~:width"] + (cols.get("~:layout-gap") or {}).get("~:column-gap", 0)
        lines = [new[c] for c in panel["~:shapes"] if "static-divider" in str(new[c].get("~:name", ""))]
        exp_head = child_named(new, expander, "header") if expander else None
        for o in [form, panel, header, cols, footer] + lines + ([advanced, expander, exp_head, ecols] if expander else []):
            set_width(o, rect_of(o)["~:width"] + grow)
            if o.get("~:shape-ref"):
                o["~:touched"] = touched_with(o, "~:geometry-group")
        for c in list(reversed(header.get("~:shapes", [])))[1:]:   # all but the title: they sit at the right edge
            move(new, c, grow, 0)
        if exp_head:
            label, *rest = [new[c] for c in reversed(exp_head.get("~:shapes", []))]
            set_width(label, rect_of(label)["~:width"] + grow)
            label["~:touched"] = touched_with(label, "~:geometry-group")
            for o in rest:
                move(new, o["~:id"], grow, 0)
        for c in form.get("~:shapes", []):
            if str(new[c].get("~:name", "")).startswith("static-port-"):
                move(new, c, grow / 2, 0)
        beside = {o["~:id"] for o in (cols, ecols) if o and len([c for c in o["~:shapes"] if not new[c].get("~:hidden")]) > 1}
    stacks = {o["~:id"] for o in (form, panel, cols, col_a, col_b, advanced, expander, ecols, ecol_a, ecol_b, footer) if o}
    stack(new, form["~:id"], stacks, row_ids, beside)

    fr = rect_of(form)
    print(f"{name}  ({op.label})")
    print(f"  skeleton of {SHELL}: {len(shapes) - sum(1 for o in shapes if o['~:id'] in row_ids)} layers besides the row heads")
    for title, params in (("column", plain), ("expander", adv)):
        print(f"  {title}:")
        for p, kind, src in [t for p_ in params for t in plan if t[0] is p_]:
            if p.name in followers:
                continue
            o = new[head_of[p.name]]
            shown = o["~:name"]
            if p.name in shared:
                shown += ": " + " | ".join(f"({q.name})" for q in shared[p.name][1])
            print(f"    {shown:<46} {kind:<7} y {rect_of(o)['~:y1']:.0f}  h {rect_of(o)['~:height']:.0f}")
    if args.preview:
        print("  on top of the second column: " + ", ".join(PREVIEW_ROWS))
    if swapped:
        print(f"  {len(swapped)} options swapped so the start is the chosen one: " + ", ".join(sorted(set(swapped))))
    print(f"  {len(shapes)} layers, at x {fr['~:x1']:.0f} y {fr['~:y1']:.0f}, {fr['~:width']:.0f} x {fr['~:height']:.0f}")
    if old_form:
        print(f"  replaces the form that is there: {len(old_form)} layers go")
    if is_pattern and drawn:
        print(f"  the pattern that is there stays and is renamed {OLD_PATTERN!r}")
    used_stray = [k for k in stray if any(str(new[i].get("~:name", "")).split(" (")[0] == k.split(" (")[0] for i in row_ids)]
    if used_stray:
        print(f"  taken from {OLD_PATTERN!r}, move a copy into the pattern: {', '.join(used_stray)}")
    # A form that stands and is not the one this script would build has been arranged by
    # hand - moved rows, a line more, a row hidden. It is the designer's and is not
    # replaced (user 2026-12-16: what is rearranged in Penpot holds, a rebuild months
    # later must not bring an older state back). No list to keep: the form itself says so.
    marks = []
    if drawn and not is_pattern:
        marks = marks_of_hand(arrangement(objs, drawn[0]), arrangement(new, form))
    if marks:
        print(f"  ARRANGED BY HAND - it differs from what would be built in {len(marks)} place(s):")
        for m in marks[:12]:
            print(f"    {m}")
        if len(marks) > 12:
            print(f"    ... and {len(marks) - 12} more")
        if not args.hand_drawn_too:
            sys.exit(f"\n{name!r} is not replaced: arranged by hand (--hand-drawn-too replaces it all the same - "
                     "what the hand did to it is gone then)")
    if not args.write:
        print("\n[shown only] --write builds it")
        return

    api.snapshot(fid, f"before form-build {op.name}")
    changes = [{"~:type": "~:del-obj", "~:id": sid, "~:page-id": f"~u{page_id}"} for sid in old_form] + t_add(shapes, page_id)
    if is_pattern and drawn:
        changes.append(t_set(drawn[0]["~:id"], page_id, name=OLD_PATTERN))
    host_now = [c for c in host["~:shapes"]]
    revn = api.update_transit(fid, changes)
    after = page_objects(api, fid)[1]
    missing = [o["~:name"] for o in shapes if o["~:id"] not in after]
    wrong = [o["~:name"] for o in shapes if o["~:id"] in after and after[o["~:id"]].get("~:parent-id") != o["~:parent-id"]]
    order_off = [o["~:name"] for o in shapes if o["~:id"] in after and "~:shapes" in o
                 and after[o["~:id"]].get("~:shapes") != o["~:shapes"]]
    print(f"\nwritten, revision {revn}: {len(shapes) - len(missing)} of {len(shapes)} layers are there")
    settle_overrides(api, fid)
    for label, names in (("missing", missing), ("under another parent", wrong), ("children in another order", order_off)):
        if names:
            print(f"  NOT AS EXPECTED, {label}: {names[:8]}{' ...' if len(names) > 8 else ''}")
    if form["~:id"] not in after[parent].get("~:shapes", []):
        print(f"  NOT AS EXPECTED: {host.get('~:name')!r} does not list the form (it had {len(host_now)} children)")
    left = [sid for sid in old_form if sid in after]
    if left:
        print(f"  NOT AS EXPECTED: {len(left)} layers of the old form are still there")
    if not (missing or wrong or order_off or left):
        print("  parents and order as planned (read back in transit)")


if __name__ == "__main__":
    main()
