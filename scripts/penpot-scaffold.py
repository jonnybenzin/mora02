#!/usr/bin/env python3
"""Write the taste-free parts of the design system into a Penpot file.

What it writes (and nothing else):
  pages         the page structure of the design-system file
  token-boards  specimen boards on page "00 tokens", generated from the file's
                own token library: palette swatches, typography samples, the
                spacing ladder and the radius steps. Re-running regenerates
                every `tok/*` board, so the boards never drift from the tokens.

Why a script writes these: swatches and specimens carry no design decision,
only the tokens do. Generating them keeps the overview board honest, while
everything with taste (primitives, components, screens) stays with the
designer. Every write takes a snapshot first (Penpot history panel).

Usage:
  penpot-scaffold.py pages            FILE
  penpot-scaffold.py token-boards     FILE
  penpot-scaffold.py primitive-boards FILE   one board per interaction type with a brief
  penpot-scaffold.py icon-boards      FILE   24px boards ico/<name> on page 04 icons
"""

import argparse
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from penpot_api import (  # noqa: E402
    ROOT_ID, Penpot, _geometry, add, children_index, frame, page_by_name, pages, rect, resolve, text, token_lookup,
)

PAGES = ["00 tokens", "01 primitives", "02 components", "03 screens", "04 icons", "99 scratch"]
TOKENS_PAGE = PAGES[0]

# Visual constants of the specimen boards. These are the only numbers in the
# design system that are not tokens, and they are deliberately not: they lay out
# the specimen sheet, they do not appear in any screen.
PAD = 40            # board padding
GUTTER = 80         # distance between boards
SWATCH = 80         # palette square
CELL = SWATCH + 16  # palette column step
GROUND = "surface.panel"   # board fill; resolves through the active theme
INK = "ink.primary"        # fallback text colour for roles without text.<role>.color
INK_DIM = "text.meta.color"  # captions
ACCENT = "ink.accent"      # spacing bars
SAMPLE = "The quick brown fox jumps over the lazy dog"
SAMPLE_PROSE = ("The quick brown fox jumps over the lazy dog, then settles under the fence to "
                "watch the afternoon pass. This is what the model writes: reading text, one size.")
TYPO_ORDER = ["h1", "h2", "h3", "body", "small", "label", "btn", "mi", "input", "meta", "code", "badge",
              "prose.body", "prose.h", "prose.strong", "prose.em", "prose.code", "prose.table"]


# --- token resolution -----------------------------------------------------

class Styles:
    """Turns typography tokens into the flat style dict the text builder wants."""

    def __init__(self, file: dict, font_ids: dict[str, str]):
        self.lookup = token_lookup(file)
        self.font_ids = font_ids

    def color(self, name: str) -> str:
        return resolve(self.lookup[name]["$value"], self.lookup)

    def typo(self, role: str, fill_token: str = INK) -> dict:
        v = self.lookup[f"typo.{role}"]["$value"]
        family = resolve(v["fontFamilies"][0], self.lookup)
        if isinstance(family, list):  # a fontFamilies token is itself a list
            family = family[0]
        if family not in self.font_ids:
            sys.exit(f"font {family!r} is not uploaded to the team; have {sorted(self.font_ids)}")
        weight = str(resolve(v["fontWeights"], self.lookup))          # "400" or "400 Italic"
        case = resolve(v.get("textCase", "none"), self.lookup)
        return {
            "family": family, "font_id": self.font_ids[family],
            "size": resolve(v["fontSizes"], self.lookup),
            "weight": weight.split()[0], "italic": "italic" in weight.lower(),
            "line_height": resolve(v["lineHeights"], self.lookup),
            "letter_spacing": resolve(v.get("letterSpacing", "0"), self.lookup),
            "transform": case if case != "none" else "none",
            "fill": self.color(fill_token),
        }

    def ink_of(self, role: str) -> str:
        """The colour token bound to a typo role (text.<role>.color), else the default ink."""
        name = f"text.{role}.color"
        return name if name in self.lookup else INK

    def describe(self, role: str) -> str:
        s = self.typo(role)
        style = " italic" if s["italic"] else ""
        return f"typo.{role}  ·  {s['family']} {s['size']}/{s['line_height']} {s['weight']}{style}  ·  {self.ink_of(role)}"


def fit(board: dict, w: float, h: float) -> None:
    """Resize a board after its children are known."""
    board.update(_geometry(board["x"], board["y"], w, h))
    board["proportion"] = w / h if h else 1


# --- pages ----------------------------------------------------------------

def cmd_pages(api: Penpot, args):
    file_id = api.resolve_file(args.file)
    file = api.rpc("get-file", {"id": file_id})
    existing = {p["name"]: p["id"] for p in pages(file)}
    changes = []
    # The default page becomes the scratch page instead of a sixth one.
    if "Page 1" in existing and "99 scratch" not in existing:
        changes.append({"type": "mod-page", "id": existing["Page 1"], "name": "99 scratch"})
        existing["99 scratch"] = existing.pop("Page 1")
    for name in PAGES:
        if name not in existing:
            pid = str(uuid.uuid4())
            existing[name] = pid
            changes.append({"type": "add-page", "id": pid, "name": name})
    bg = next((p.get("background") for p in pages(file) if p.get("background")), None)
    for index, name in enumerate(PAGES):
        changes.append({"type": "mov-page", "id": existing[name], "index": index})
        if bg:  # every page on the same ground as the rest
            changes.append({"type": "mod-page", "id": existing[name], "background": bg})
    api.snapshot(file_id, "scaffold: pages")
    print("revn", api.update(file_id, changes))
    for p in pages(api.rpc("get-file", {"id": file_id})):
        print("  ", p["name"])


# --- token boards ---------------------------------------------------------

def palette_board(st: Styles, page_id: str, x: float, y: float) -> list[dict]:
    palette = st.lookup  # names like color.gray.15
    groups = {}
    for name in palette:
        if name.startswith("color."):
            _, hue, step = name.split(".")
            groups.setdefault(hue, []).append(step)
    order = ["gray"] + [h for h in groups if h != "gray"]
    cols = max(len(v) for v in groups.values())
    board = frame("tok/palette", x, y, 10, 10, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    cy = y + PAD
    for hue in order:
        steps = sorted(groups[hue], key=int)
        caption = text(f"caption {hue}", x + PAD, cy, 400, f"color.{hue}", parent=board["id"],
                       style=st.typo("label", INK_DIM), tokens={"typography": "typo.label", "fill": INK_DIM})
        objs.append(caption)
        cy += caption["height"] + 8
        for i, step in enumerate(steps):
            name = f"color.{hue}.{step}"
            cx = x + PAD + i * CELL
            objs.append(rect(f"swatch {hue}.{step}", cx, cy, SWATCH, SWATCH, parent=board["id"],
                             fill=st.color(name), radius=4, tokens={"fill": name}))
            objs.append(text(f"label {hue}.{step}", cx, cy + SWATCH + 4, SWATCH, f"{hue}.{step}", parent=board["id"],
                             style=st.typo("meta"), tokens={"typography": "typo.meta", "fill": INK}))
        cy += SWATCH + 4 + 16 + 24
    fit(board, PAD * 2 + cols * CELL - 16, cy - y - 24 + PAD)
    return objs


def typography_board(st: Styles, page_id: str, x: float, y: float) -> list[dict]:
    board = frame("tok/typography", x, y, 10, 10, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    width = 960
    cy = y + PAD
    for role in TYPO_ORDER:
        if f"typo.{role}" not in st.lookup:
            continue
        caption = text(f"caption {role}", x + PAD, cy, width - 2 * PAD, st.describe(role), parent=board["id"],
                       style=st.typo("meta", INK_DIM), tokens={"typography": "typo.meta", "fill": INK_DIM})
        objs.append(caption)
        cy += caption["height"] + 6
        ink = st.ink_of(role)
        sample = text(f"sample {role}", x + PAD, cy, width - 2 * PAD,
                      SAMPLE_PROSE if role == "prose.body" else SAMPLE, parent=board["id"],
                      style=st.typo(role, ink), tokens={"typography": f"typo.{role}", "fill": ink})
        objs.append(sample)
        cy += sample["height"] + 28
    fit(board, width, cy - y - 28 + PAD)
    return objs


def spacing_board(st: Styles, page_id: str, x: float, y: float) -> list[dict]:
    board = frame("tok/spacing", x, y, 10, 10, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    steps = sorted((n for n in st.lookup if n.startswith("space.")), key=lambda n: float(st.lookup[n]["$value"]))
    cy = y + PAD
    label_w, bar_x = 180, x + PAD + 200
    for name in steps:
        px = float(st.lookup[name]["$value"])
        objs.append(text(f"label {name}", x + PAD, cy, label_w, f"{name}  ·  {px:g} px", parent=board["id"],
                         style=st.typo("meta"), tokens={"typography": "typo.meta", "fill": INK}))
        if px > 0:
            objs.append(rect(f"bar {name}", bar_x, cy, px, 16, parent=board["id"],
                             fill=st.color(ACCENT), tokens={"fill": ACCENT}))
        cy += 32
    fit(board, PAD * 2 + 200 + 48 + max(float(st.lookup[n]["$value"]) for n in steps), cy - y - 32 + 16 + PAD)
    return objs


def radius_board(st: Styles, page_id: str, x: float, y: float) -> list[dict]:
    board = frame("tok/radius", x, y, 10, 10, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    steps = sorted((n for n in st.lookup if n.startswith("radius.")), key=lambda n: float(st.lookup[n]["$value"]))
    size = 96
    for i, name in enumerate(steps):
        px = float(st.lookup[name]["$value"])
        cx = x + PAD + i * (size + 24)
        objs.append(rect(f"square {name}", cx, y + PAD, size, size, parent=board["id"], fill=st.color("color.gray.30"),
                         radius=min(px, size / 2), tokens={"fill": "color.gray.30", "r1": name, "r2": name, "r3": name, "r4": name}))
        objs.append(text(f"label {name}", cx, y + PAD + size + 4, size, f"{name} · {px:g}", parent=board["id"],
                         style=st.typo("meta"), tokens={"typography": "typo.meta", "fill": INK}))
    fit(board, PAD * 2 + len(steps) * (size + 24) - 24, PAD * 2 + size + 4 + 16)
    return objs


def cmd_token_boards(api: Penpot, args):
    file_id = api.resolve_file(args.file)
    file = api.rpc("get-file", {"id": file_id})
    page = page_by_name(file, TOKENS_PAGE)
    if page is None:
        sys.exit(f"page {TOKENS_PAGE!r} missing; run `pages` first")
    st = Styles(file, api.font_ids(file["teamId"]))

    # Regenerate: drop the boards this script owns, keep everything else.
    kids = children_index(page["objects"])
    changes = [{"type": "del-obj", "id": k, "pageId": page["id"]}
               for k in kids.get(ROOT_ID, []) if page["objects"][k].get("name", "").startswith("tok/")]

    palette = palette_board(st, page["id"], 0, 0)
    pal_w, pal_h = palette[0]["width"], palette[0]["height"]
    typo = typography_board(st, page["id"], pal_w + GUTTER, 0)
    spacing = spacing_board(st, page["id"], 0, pal_h + GUTTER)
    radius = radius_board(st, page["id"], spacing[0]["width"] + GUTTER, pal_h + GUTTER)
    for obj in palette + typo + spacing + radius:
        changes.append(add(obj, page["id"]))

    api.snapshot(file_id, "scaffold: token boards")
    print("revn", api.update(file_id, changes), "objects", len(changes))


# --- primitive boards -----------------------------------------------------

PRIMITIVES_PAGE = PAGES[1]
PRIM_W, PRIM_H = 1200, 720

# One board per interaction type (plan note, section 2). Each brief says what
# belongs on the board, which states to show, and where the thing lives in the
# Pilot UI today, so the designer can look at the real thing while drawing.
PRIMITIVES = [
    ("prim/trigger", "Trigger  ·  \u201csomething happens now\u201d",
     "Buttons that fire an action and hold no state. Variants: primary (filled; blue = local), "
     "paid (pink = costs money), secondary (outline), destructive (red), icon-only. "
     "Geist, no mono, no caps. Rule: a trigger never looks like a select.",
     "States: default, hover, active, focus, disabled, busy (progress). Sizes: default, compact.",
     "Today: every tool page (Gifer, Typer, Image Gen \u2018Generate\u2019), Flows \u2018Run\u2019; "
     "45 button classes in tools.css (fb-btn-*, tool-btn-*, px-btn-*, sp-btn-*)."),
    ("prim/select", "Select  ·  \u201cwhich one of these\u201d",
     "Chooses one or several from a set and shows the choice: pulldown (field look + chevron, "
     "never button look), chips / segmented control, radio, checkbox list. Never an accent fill.",
     "States: closed / open, selected / unselected, hover, focus, disabled; with and without label.",
     "Today: six different <select> styles (Tools, Flows, Agents, Image Gen model pick); "
     "bucket chips; the LLM chooser in the chat header (actually a setting, see prim/setting)."),
    ("prim/toggle", "Toggle  ·  \u201con or off\u201d",
     "A switch with immediate effect and exactly two states. Not a button, not a select.",
     "States: off, on, hover, focus, disabled; label left or right; optional short help text.",
     "Today: Dashboard service switches; Image Gen px-toggle rows; Pixel Text sp-toggle."),
    ("prim/input", "Input  ·  \u201center something\u201d",
     "Text field, textarea, number, search, file drop zone. Floating label as in today\u2019s tools. "
     "typo.input is 16 px so iPad Safari does not zoom on focus.",
     "States: empty, placeholder, filled, focus, error + message, disabled, read-only; textarea growth.",
     "Today: tool forms (Typer text, Gifer times), the chat composer, the Upload page drop zone; "
     "floating label = --fl-label-* in design-tokens.css."),
    ("prim/view", "View  ·  \u201cshow me more of the same\u201d",
     "Changes what is visible, never the data: expander / accordion (chevron), tabs, overlay / layer, "
     "lightbox, drawer, tooltip.",
     "States: collapsed / expanded; tab active / inactive; overlay open / closed with scrim; drawer from edge.",
     "Today: tabs on the Wiki page (Kompendium) and the Style Guide; expanders in Image Gen, Expander, "
     "Agents, Files; lightbox in Chat and Image Gen; the Bucket panel."),
    ("prim/nav", "Navigation  ·  \u201ctake me elsewhere\u201d",
     "Sidebar section and item (typo.mi), collapsed icon rail, back link, breadcrumb, external-link marker. "
     "Text, no button shape. One source for the open and the collapsed sidebar.",
     "States: default, hover, active page, section header, collapsed rail, external (icon), badge count.",
     "Today: left sidebar with five sections and 23 pages, Settings in the footer; external links to "
     "Penpot / ComfyUI listed as pages (bot_feedback #57)."),
    ("prim/setting", "Setting  ·  \u201cbehave like this from now on\u201d",
     "A persistent preference; produces no result by itself. Gear entry, settings drawer or panel. "
     "Inside it, toggles, selects and inputs reuse the other primitives. Never placed between triggers.",
     "States: drawer closed / open; row = label + control + help text; grouped sections; \u2018saved\u2019 feedback.",
     "Today: the Settings page (footer); the LLM / profile chooser in the chat header (#39) belongs "
     "into a drawer at the chat composer: one local/cloud toggle, then one pulldown each."),
]


def primitive_board(st: Styles, name: str, title: str, what: str, states: str, today: str, x: float, y: float) -> list[dict]:
    board = frame(name, x, y, PRIM_W, PRIM_H, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    w = PRIM_W - 2 * PAD
    cy = y + PAD
    for label, role, content in (("title", "h3", title), ("what", "body", what), ("states", "small", states), ("today", "meta", today)):
        ink = st.ink_of(role)
        t = text(f"brief {label}", x + PAD, cy, w, content, parent=board["id"], style=st.typo(role, ink),
                 tokens={"typography": f"typo.{role}", "fill": ink})
        objs.append(t)
        cy += t["height"] + (16 if label == "title" else 8)
    return objs


def cmd_primitive_boards(api: Penpot, args):
    file_id = api.resolve_file(args.file)
    file = api.rpc("get-file", {"id": file_id})
    page = page_by_name(file, PRIMITIVES_PAGE)
    if page is None:
        sys.exit(f"page {PRIMITIVES_PAGE!r} missing; run `pages` first")
    st = Styles(file, api.font_ids(file["teamId"]))
    existing = {o.get("name") for o in page["objects"].values() if o["type"] == "frame"}
    changes = []
    for i, (name, title, what, states, today) in enumerate(PRIMITIVES):
        if name in existing:  # the designer's work lives here; never regenerate
            print("keep", name)
            continue
        col, row = i % 2, i // 2
        for obj in primitive_board(st, name, title, what, states, today,
                                   col * (PRIM_W + GUTTER), row * (PRIM_H + GUTTER)):
            changes.append(add(obj, page["id"]))
        print("add ", name)
    if changes:
        api.snapshot(file_id, "scaffold: primitive boards")
        print("revn", api.update(file_id, changes), "objects", len(changes))


# --- icon boards ------------------------------------------------------------

ICONS_PAGE = "04 icons"
ICON = 24          # the grid every icon is drawn on
ICON_STEP = 96     # board step in the sheet
# Starter set, from what the Pilot UI needs today. Add boards freely; the icon
# compiler takes every board named ico/<name>.
ICON_NAMES = [
    "chevron-down", "chevron-up", "chevron-left", "chevron-right", "close", "check", "plus", "minus",
    "search", "settings", "menu", "external-link", "info", "warning", "error", "bell",
    "play", "pause", "stop", "refresh", "upload", "download", "copy", "trash",
    "edit", "eye", "filter", "more", "inbox", "image", "video", "audio",
    "folder", "file", "lock", "user", "link", "drag", "pin", "star",
]


def cmd_icon_boards(api: Penpot, args):
    file_id = api.resolve_file(args.file)
    file = api.rpc("get-file", {"id": file_id})
    page = page_by_name(file, ICONS_PAGE)
    if page is None:
        sys.exit(f"page {ICONS_PAGE!r} missing; run `pages` first")
    st = Styles(file, api.font_ids(file["teamId"]))
    existing = {o.get("name") for o in page["objects"].values() if o["type"] == "frame"}
    changes = []
    cols = 8
    for i, name in enumerate(ICON_NAMES):
        board_name = f"ico/{name}"
        if board_name in existing:
            continue
        x, y = PAD + (i % cols) * ICON_STEP, PAD + (i // cols) * ICON_STEP
        board = frame(board_name, x, y, ICON, ICON, fill="#000000")
        board["fills"] = []          # icons sit on nothing; the sprite has no background
        board["hideFillOnExport"] = True
        changes.append(add(board, page["id"]))
        # helper square: grouped with the drawn path and set to "fill", it keeps an
        # instance square when it is resized; it has no fill and never renders
        helper = rect("frame", x, y, ICON, ICON, parent=board["id"], fill="#000000")
        helper["fills"] = []
        changes.append(add(helper, page["id"]))
        caption = text(f"caption {name}", x - 24, y + ICON + 8, ICON + 48, name, parent=ROOT_ID,
                       style=st.typo("meta"), tokens={"typography": "typo.meta", "fill": "text.meta.color"})
        changes.append(add(caption, page["id"]))
        print("add ", board_name)
    if changes:
        api.snapshot(file_id, "scaffold: icon boards")
        print("revn", api.update(file_id, changes), "objects", len(changes))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("pages", "token-boards", "primitive-boards", "icon-boards"):
        sub.add_parser(name).add_argument("file")
    args = ap.parse_args()
    globals()[f"cmd_{args.cmd.replace('-', '_')}"](Penpot(), args)


if __name__ == "__main__":
    main()
