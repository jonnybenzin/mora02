#!/usr/bin/env python3
"""Compile the primitive boards in Penpot into CSS and an interactive gallery.

Why: a Penpot prototype cannot do real hover, keyboard focus or a thumb on an
iPad. The gallery can, and it is the first real code of the design system,
not a throwaway. Each state frame the designer draws on page `01 primitives`
becomes a CSS rule; the gallery shows every state as a still next to one live
element where the states happen for real.

Naming contract on the board `prim/<type>`:
  <type>.<state>              e.g. trigger.default, trigger.hover
  <type>.<state>.<variant>    e.g. trigger.hover.compact, toggle.hover.on
States: default, hover, active, focus, disabled, busy. Parts inside a state
frame are named by role (toggle: track, knob, label). Each type has an
emitter below that knows its HTML element and which part maps to which
selector; a type without an emitter is reported, not compiled.

Every applied token becomes a var(); a value without a token is emitted as a
literal and listed under "findings" so the gap is visible, never silent.
Durations come from motion.<type>.<aspect> number tokens (see MOTION).

Usage: penpot-to-gallery.py FILE [--out-css PATH] [--out-html PATH]
"""

import argparse
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from penpot_api import Penpot, children_index, page_by_name, text_of, token_lookup  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "..", "apps", "pilot", "ui")
PAGE = "01 primitives"
STATES = ["default", "hover", "active", "focus", "disabled", "busy", "open", "filled", "selected"]
SIDES = {"p1": "top", "p2": "right", "p3": "bottom", "p4": "left"}
MARGINS = {"m1": "top", "m2": "right", "m3": "bottom", "m4": "left"}
CORNERS = {"r1": "top-left", "r2": "top-right", "r3": "bottom-right", "r4": "bottom-left"}

# Which CSS properties a motion.<type>.<aspect> token animates. Penpot cannot draw
# motion, so the designer sets durations as number tokens and this table does the rest.
MOTION = {
    "color": ["color"],
    "background": ["background-color"],
    "outline": ["outline-width", "outline-color", "outline-offset"],
    "shadow": ["box-shadow"],
    "radius": ["border-radius"],
    "knob": ["margin-left", "margin-right", "transform"],
    "chevron": ["transform"],
    "menu": ["opacity", "transform"],
}


# --- helpers ----------------------------------------------------------------

def var(token: str) -> str:
    return "var(--" + re.sub(r"[^a-z0-9]+", "-", token.lower()).strip("-") + ")"


def norm(name: str) -> str:
    """Penpot shows `prim / trigger` for `prim/trigger`; the address is the slash form."""
    return re.sub(r"\s*/\s*", "/", name or "").strip()


def color_of(fills: list) -> str | None:
    if fills:
        f = fills[0]
        c = f.get("fillColor")
        op = f.get("fillOpacity", 1)
        if c and op not in (None, 1):
            r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
            return f"rgba({r}, {g}, {b}, {op})"
        return c
    return None


def leaf(text_shape: dict) -> dict:
    n = text_shape.get("content") or {}
    while n.get("children"):
        n = n["children"][0]
    return n


def block(selector: str, decl: dict) -> str:
    decl = {k: v for k, v in decl.items() if not k.startswith("@")}
    if not decl:
        return ""
    return f"{selector} {{" + "".join(f"\n  {k}: {v};" for k, v in decl.items()) + "\n}"


def diff(state: dict, base: dict) -> dict:
    return {k: v for k, v in state.items() if not k.startswith("@") and base.get(k) != v}


def hover_media(rule: str) -> str:
    """Hover rules only for devices that can hover; a tablet never gets a sticky hover."""
    return f"@media (hover: hover) {{\n{rule}\n}}" if rule else ""


def transition(ptype: str, lookup: dict, aspects: list[str]) -> str | None:
    parts = []
    for aspect in aspects:
        name = f"motion.{ptype}.{aspect}"
        if name in lookup:
            parts += [f"{p} {var(name)}" for p in MOTION[aspect]]
    return ", ".join(parts) if parts else None


# --- reading a frame as CSS ------------------------------------------------

class Reader:
    def __init__(self, objs: dict, kids: dict, findings: list):
        self.objs, self.kids, self.findings = objs, kids, findings

    def children(self, frame: dict) -> list[dict]:
        return [self.objs[k] for k in self.kids.get(frame["id"], [])]

    def find(self, frame: dict, pred) -> dict | None:
        """First descendant (depth-first) for which pred(shape) is true."""
        for child in self.children(frame):
            if pred(child):
                return child
            if child["type"] in ("frame", "group"):
                found = self.find(child, pred)
                if found:
                    return found
        return None

    def part(self, frame: dict, role: str) -> dict | None:
        """First descendant whose name is the role (depth-first)."""
        for child in self.children(frame):
            if child.get("name") == role:
                return child
            if child["type"] == "frame":
                found = self.part(child, role)
                if found:
                    return found
        return None

    def box(self, frame: dict, label: str, sized: bool = False) -> dict:
        """CSS of a frame: fill, padding, radius, shadow, stroke, (size)."""
        tok = frame.get("appliedTokens") or {}
        css = {}

        def put(prop, token, literal, note):
            if token:
                css[prop] = var(token)
            elif literal is not None:
                css[prop] = literal
                if literal != "0":  # a zero needs no token
                    self.findings.append(f"{label}: {prop} = {literal} ({note}, no token)")

        put("background", tok.get("fill"), color_of(frame.get("fills") or []), "fill")
        pad = frame.get("layoutPadding") or {}
        for key, side in SIDES.items():
            value = round(pad.get(key, 0) or 0)
            put(f"padding-{side}", tok.get(key), f"{value}px" if value else "0", "padding")
        for key, corner in CORNERS.items():
            value = frame.get(key, 0)
            put(f"border-{corner}-radius", tok.get(key), f"{value}px" if value else "0", "radius")
        shadows = [s for s in (frame.get("shadow") or []) if not s.get("hidden")]
        if tok.get("shadow"):
            css["box-shadow"] = var(tok["shadow"])
        elif shadows:
            s = shadows[0]
            css["box-shadow"] = f"{s['offsetX']}px {s['offsetY']}px {s['blur']}px {s.get('spread', 0)}px {s['color']['color']}"
            self.findings.append(f"{label}: box-shadow drawn without a token")
        else:
            css["box-shadow"] = "none"
        # A stroke becomes an outline: it never takes layout space, so a border that
        # appears on hover does not push the neighbours. Alignment maps to the offset.
        strokes = [s for s in (frame.get("strokes") or []) if s.get("strokeWidth")]
        if tok.get("strokeWidth") or tok.get("strokeColor") or strokes:
            s = strokes[0] if strokes else {}
            width_px = s.get("strokeWidth", 0)
            width = var(tok["strokeWidth"]) if tok.get("strokeWidth") else f"{width_px}px"
            if tok.get("strokeColor"):
                color = var(tok["strokeColor"])
            elif strokes and width_px:
                color = s.get("strokeColor", "transparent")
                self.findings.append(f"{label}: stroke colour {color} without a token")
            else:  # no stroke drawn: transparent, never currentColor (it flashed white on release)
                color = "transparent"
            if not tok.get("strokeWidth") and width_px:
                self.findings.append(f"{label}: stroke width {width_px}px without a token")
            css["outline"] = f"{width} solid {color}"
            align = s.get("strokeAlignment", "center")
            css["outline-offset"] = {"outer": "0", "inner": f"calc(-1 * {width})"}.get(align, f"calc(-0.5 * {width})")
        else:
            css["outline"] = "0 solid transparent"
        if sized:  # fixed-size parts (a toggle track) keep their drawn size; sizes are geometry, not tokens
            css["width"] = f"{round(frame['width'])}px"
            css["height"] = f"{round(frame['height'])}px"
        elif frame.get("layoutItemVSizing") == "fix" or frame.get("height"):
            css["min-height"] = f"{round(frame['height'])}px"
        margin = frame.get("layoutItemMargin") or {}
        for key, side in MARGINS.items():
            value = round(margin.get(key, 0) or 0)
            if tok.get(key):
                css[f"margin-{side}"] = var(tok[key])
            elif value:
                css[f"margin-{side}"] = f"{value}px"  # knob positions: geometry
        return css

    def text(self, shape: dict, label: str) -> dict:
        """CSS of a text: ink + typography class + margins."""
        tok = shape.get("appliedTokens") or {}
        css = {}
        if tok.get("fill"):
            css["color"] = var(tok["fill"])
        else:
            lit = color_of(leaf(shape).get("fills") or [])
            if lit:
                css["color"] = lit
                self.findings.append(f"{label}: text colour {lit} without a token")
        if tok.get("typography"):
            css["@typo"] = tok["typography"]
        margin = shape.get("layoutItemMargin") or {}
        for key, side in MARGINS.items():
            if tok.get(key):
                css[f"margin-{side}"] = var(tok[key])
            elif margin.get(key):
                css[f"margin-{side}"] = f"{round(margin[key])}px"
                self.findings.append(f"{label}: text margin-{side} {round(margin[key])}px without a token")
        css["@label"] = text_of(shape.get("content"))
        return css


# --- emitters: one per primitive type ---------------------------------------

def emit_trigger(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A trigger is a <button>: the state frame is the button, its text the label."""
    css, stills = [], []
    styles = {}
    for variant, states in variants.items():
        for state, frame in states.items():
            s = rd.box(frame, frame["name"])
            texts = [c for c in rd.children(frame) if c["type"] == "text"]
            if texts:
                s.update(rd.text(texts[0], frame["name"]))
            styles[(variant, state)] = s
    base = styles.get(("", "default"), {})
    for variant in variants:
        cls = f".{ptype}" + (f"--{variant}" if variant else "")
        default = styles.get((variant, "default"), {})
        decl = dict(default) if not variant else diff(default, base)
        decl.pop("@label", None)
        if not variant:
            t = transition(ptype, lookup, ["color", "background", "outline", "shadow", "radius"])
            if t:
                decl["transition"] = t
        css.append(block(cls, decl))
        for state in STATES[1:]:
            if (variant, state) not in styles:
                continue
            d = diff(styles[(variant, state)], default)
            if state == "hover":
                css.append(block(f"{cls}.is-hover", d))
                css.append(hover_media(block(f"{cls}:hover:where(:not(.is-settled)):where(:not(:disabled))", d)))
                continue
            pseudo = {"active": ":active", "focus": ":focus-visible", "disabled": ":disabled"}.get(state)
            sel = f"{cls}.is-{state}" + (f", {cls}{pseudo}" if pseudo else "")
            css.append(block(sel, d))
    # stills + live
    for variant, states in variants.items():
        cls = f"{ptype}" + (f" {ptype}--{variant}" if variant else "")
        typo = next((s.get("@typo") for s in styles.values() if s.get("@typo")), None)
        tcls = f" {typo.replace('.', '-')}" if typo else ""
        label = html.escape(next((s.get("@label") for s in styles.values() if s.get("@label")), ptype))
        # only live elements: the states themselves live in Penpot and show up here when used
        live = (f"<div class=\"cell\"><button class=\"prim-reset {cls}{tcls}\">{label}</button>"
                f"<span class=\"cap typo-meta\">hover, press, Tab</span></div>"
                f"<div class=\"cell\"><button class=\"prim-reset {cls}{tcls}\" disabled>{label}</button>"
                f"<span class=\"cap typo-meta\">disabled</span></div>")
        stills.append((variant or "base", live))
    return "\n".join(c for c in css if c), stills


def emit_toggle(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A toggle is <label><input type=checkbox><span track><span knob/></span><span label/></label>.
    Variants are the value (off/on), states the interaction. Base = default.off."""
    css, stills = [], []
    parts = {}  # (variant, state) -> {"track": css, "knob": css, "label": css}
    for variant, states in variants.items():
        for state, frame in states.items():
            track, knob, label = (rd.part(frame, r) for r in ("track", "knob", "label"))
            if not (track and knob):
                rd.findings.append(f"{frame['name']}: needs parts named track and knob")
                continue
            text = next((c for c in rd.children(label) if c["type"] == "text"), None) if label else None
            parts[(variant, state)] = {
                "track": rd.box(track, f"{frame['name']}/track", sized=True),
                "knob": rd.box(knob, f"{frame['name']}/knob", sized=True),
                "label": rd.text(text, f"{frame['name']}/label") if text else {},
            }
    if ("off", "default") not in parts:
        rd.findings.append(f"{ptype}: no toggle.default.off frame; nothing compiled")
        return "", []
    base = parts[("off", "default")]
    root = f".{ptype}"
    inp = f"{root}-input"
    css.append(block(root, {"display": "inline-flex", "align-items": "center", "cursor": "pointer", "position": "relative"}))
    css.append(block(f"{inp}", {"position": "absolute", "opacity": "0", "width": "0", "height": "0", "margin": "0"}))
    track_decl = {"display": "flex", "align-items": "center", "box-sizing": "border-box", **base["track"]}
    t = transition(ptype, lookup, ["background", "outline", "shadow"])
    if t:
        track_decl["transition"] = t
    css.append(block(f"{root} .track", track_decl))
    knob_decl = dict(base["knob"])
    t = transition(ptype, lookup, ["knob", "background"])
    if t:
        knob_decl["transition"] = t
    css.append(block(f"{root} .knob", knob_decl))
    label_decl = dict(base["label"])
    t = transition(ptype, lookup, ["color"])
    if t:
        label_decl["transition"] = t
    css.append(block(f"{root} .label", label_decl))

    def selectors(variant: str, state: str) -> dict:
        """Real + forced selector for each part."""
        # off rules must never touch an on toggle (cascade trap), hence :not(:checked)
        checked = ":checked" if variant == "on" else ":not(:checked)"
        real_prefix = {"default": f"{inp}{checked}", "hover": f"{root}:hover:where(:not(.is-settled)) {inp}:where(:not(:disabled)){checked}",
                       "focus": f"{inp}:focus-visible{checked}", "disabled": f"{inp}:disabled{checked}",
                       "active": f"{root}:active {inp}{checked}", "busy": None}[state]
        forced_prefix = f"{root}" + (f".is-{state}" if state != "default" else "") + f" {inp}{checked}"
        out = {}
        for part in ("track", "label"):
            out[part] = ([f"{real_prefix} ~ .{part}"] if real_prefix else [], f"{forced_prefix} ~ .{part}")
        out["knob"] = ([r + " .knob" for r in out["track"][0]], out["track"][1] + " .knob")
        return out

    for variant in ("off", "on"):
        for state in STATES:
            if (variant, state) == ("off", "default") or (variant, state) not in parts:
                continue
            sels = selectors(variant, state)
            # a state restates what differs from ITS variant's default (on.hover vs on.default)
            against = parts.get((variant, "default"), base) if state != "default" else base
            for part in ("track", "knob", "label"):
                d = diff(parts[(variant, state)][part], against[part])
                real, forced = sels[part]
                if state == "hover":  # forced still outside, real hover behind the media guard
                    css.append(block(forced, d))
                    css.append(hover_media(block(", ".join(real), d)))
                else:
                    css.append(block(", ".join(real + [forced]), d))
    # stills + live
    typo = next((p["label"].get("@typo") for p in parts.values() if p["label"].get("@typo")), None)
    tcls = f" {typo.replace('.', '-')}" if typo else ""
    text = html.escape(next((p["label"].get("@label") for p in parts.values() if p["label"].get("@label")), "Toggle"))

    def markup(variant, state="default", live=False):
        force = f" is-{state}" if state != "default" and not live else ""
        attrs = (" checked" if variant == "on" else "") + (" disabled" if state == "disabled" else "")
        tab = "" if live else " tabindex=\"-1\""
        return (f"<label class=\"{ptype}{force}\"><input type=\"checkbox\" class=\"{ptype}-input\"{attrs}{tab}>"
                f"<span class=\"track\"><span class=\"knob\"></span></span><span class=\"label{tcls}\">{text}</span></label>")

    live = (f"<div class=\"cell\">{markup('off', live=True)}<span class=\"cap typo-meta\">click, hover, Tab + Space</span></div>"
            f"<div class=\"cell\">{markup('off', 'disabled', live=True)}<span class=\"cap typo-meta\">disabled off</span></div>"
            f"<div class=\"cell\">{markup('on', 'disabled', live=True)}<span class=\"cap typo-meta\">disabled on</span></div>")
    stills.append(("", live))
    return "\n".join(c for c in css if c), stills


def emit_select_pulldown(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict):
    """A pulldown is <div.select-pulldown><button.field><span.value/><svg.chevron/></button><ul.menu><li.option/>…</ul></div>.
    Field states come from select-pulldown.<state>, option rows from select-pulldown-option.<state>
    on the same board. The drawn `open` frame is one box (field + list); in code the menu is a
    second box glued under the field with the same fill and stroke."""
    css = []
    root = f".{ptype}"
    states = variants.get("", {})
    if "default" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []

    def field_parts(frame):
        box = rd.box(frame, frame["name"])
        # the field's own row: anything that is not an option row (the open frame holds both)
        own = lambda c: not c.get("name", "").startswith(f"{ptype}-option")
        chevron = rd.find(frame, lambda c: own(c) and c.get("name", "").startswith("ico/"))
        value = rd.find(frame, lambda c: own(c) and c["type"] == "text" and not c.get("name", "").startswith(f"{ptype}-option")
                        and not (rd.objs.get(c["parentId"], {}).get("name", "").startswith(f"{ptype}-option")))
        ch = {}
        if chevron:
            t = chevron.get("appliedTokens") or {}
            ch["width"] = var(t["width"]) if t.get("width") else f"{round(chevron['width'])}px"
            ch["height"] = var(t["height"]) if t.get("height") else f"{round(chevron['height'])}px"
            ch["@icon"] = chevron["name"][4:]
            ch["@rotation"] = float(chevron.get("rotation") or 0)  # Penpot and CSS both turn clockwise
            if not (t.get("width") and t.get("height")):
                rd.findings.append(f"{frame['name']}: chevron size without icon.* token")
        return box, (rd.text(value, f"{frame['name']}/value") if value else {}), ch

    parts = {st: field_parts(fr) for st, fr in states.items()}
    base_box, base_val, base_ch = parts["default"]
    # width is geometry: the drawn field width becomes the minimum
    base_box = {**base_box, "min-width": f"{round(states['default']['width'])}px", "display": "flex",
                "align-items": "center", "width": "100%", "text-align": "left", "box-sizing": "border-box"}
    t = transition(ptype, lookup, ["color", "background", "outline", "shadow"])
    if t:
        base_box["transition"] = t
    css.append(block(root, {"position": "relative", "display": "inline-flex", "flex-direction": "column", "vertical-align": "top"}))
    css.append(block(f"{root} .field", base_box))
    # a place may give the pulldown a fixed width; then the value truncates, the list stays full
    css.append(block(f"{root} .value", {"flex": "1", "min-width": "0", "overflow": "hidden",
                                         "text-overflow": "ellipsis", "white-space": "nowrap", **base_val}))
    ch_decl = {"flex": "none", **{k: v for k, v in base_ch.items() if not k.startswith("@")}}
    t = transition(ptype, lookup, ["chevron"])
    if t:
        ch_decl["transition"] = t
    css.append(block(f"{root} .chevron", ch_decl))
    # chevron direction: the designer rotates the instance per state; the open
    # angle is taken the short way round from the closed one so the turn never spins
    r0 = base_ch.get("@rotation", 0.0)
    if r0:
        ch_decl["transform"] = f"rotate({r0:g}deg)"
        css[-1] = block(f"{root} .chevron", ch_decl)
    if "open" in parts and parts["open"][2]:
        r1 = parts["open"][2].get("@rotation", 0.0)
        r1 = min((r1 + k * 360 for k in (-1, 0, 1)), key=lambda r: abs(r - r0))
        if r1 != r0:
            css.append(block(f"{root}.is-open .chevron", {"transform": f"rotate({r1:g}deg)"}))
        elif parts["open"][2].get("@icon") != base_ch.get("@icon"):
            rd.findings.append(f"{ptype}: open uses another icon than default; rotate the instance instead, the code turns one icon")
    sel = {"hover": (f"{root}:hover:where(:not(.is-settled)) .field:where(:not(:disabled))", True),
           "focus": (f"{root} .field:focus-visible", False), "disabled": (f"{root} .field:disabled", False),
           "filled": (f"{root}.is-filled .field", False), "open": (f"{root}.is-open .field", False)}
    for state, (selector, is_hover) in sel.items():
        if state not in parts:
            continue
        box, val, ch = parts[state]
        d = diff(box, parts["default"][0])
        d.pop("min-height", None)
        if state == "open":  # the open frame is the whole list box; only fill/stroke/radius belong to the field
            d = {k: v for k, v in d.items() if k.startswith(("background", "outline", "border-"))}
            d["border-bottom-left-radius"] = "0"
            d["border-bottom-right-radius"] = "0"
        rule = block(selector, d)
        css.append(hover_media(rule) if is_hover else rule)
        vd = diff(val, base_val)
        if vd:
            vsel = selector + " .value"  # the value sits inside the field, so the field's state selector prefixes it
            css.append(hover_media(block(vsel, vd)) if is_hover else block(vsel, vd))
    # the menu: the open frame's box, glued under the field
    if "open" in states:
        open_frame = states["open"]
        mbox = rd.box(open_frame, open_frame["name"])
        for k in ("min-height", "box-shadow"):
            mbox.pop(k, None)
        spacer = rd.part(open_frame, "bottomspacer")
        if spacer:
            st = spacer.get("appliedTokens") or {}
            mbox["padding-top"] = var(st["m1"]) if st.get("m1") else f"{round((spacer.get('layoutItemMargin') or {}).get('m1', 0))}px"
            mbox["padding-bottom"] = var(st["m3"]) if st.get("m3") else f"{round((spacer.get('layoutItemMargin') or {}).get('m3', 0))}px"
        mbox.update({"position": "relative", "min-width": "100%", "width": "max-content", "margin": "0",
                     "list-style": "none", "z-index": "10", "box-sizing": "border-box",
                     "border-top-left-radius": "0", "border-top-right-radius": "0"})
        stroke = mbox.get("outline", "").split(" ")[0]
        if stroke and stroke != "0":
            mbox["margin-top"] = f"calc(-1 * {stroke})"  # one continuous stroke around field + menu
        css.append(block(f"{root} .menu", mbox))
        # closed: zero height but still in flow, so its width sizes the whole pulldown
        # (like a native select). open: the same zero-height box overflows below.
        css.append(block(f"{root} .menu-slot", {"height": "0", "overflow": "hidden", "visibility": "hidden"}))
        css.append(block(f"{root}.is-open .menu-slot", {"overflow": "visible", "visibility": "visible"}))
    # options
    opt_states = siblings.get(f"{ptype}-option", {}).get("", {})
    if opt_states.get("default"):
        def opt(frame):
            box = rd.box(frame, frame["name"])
            text = next((c for c in rd.children(frame) if c["type"] == "text"), None)
            txt = rd.text(text, f"{frame['name']}/label") if text else {}
            return box, {k: v for k, v in txt.items() if not k.startswith("margin-")}  # the row box owns the spacing
        obase_box, obase_txt = opt(opt_states["default"])
        obase = {**obase_box, **obase_txt, "display": "flex", "align-items": "center", "cursor": "pointer", "white-space": "nowrap"}
        t = transition(ptype, lookup, ["color", "background"])
        if t:
            obase["transition"] = t
        css.append(block(f"{root} .option", obase))
        osel = {"hover": f"{root} .option:hover:where(:not(.is-disabled)), {root} .option.is-focus",
                "focus": f"{root} .option.is-focus", "selected": f"{root} .option.is-selected",
                "disabled": f"{root} .option.is-disabled", "active": f"{root} .option:active"}
        for state, selector in osel.items():
            if state not in opt_states:
                continue
            b, tx = opt(opt_states[state])
            d = {**diff(b, obase_box), **diff(tx, obase_txt)}
            if state == "disabled":
                d["cursor"] = "not-allowed"
            css.append(block(selector, d))
        option_typo = obase_txt.get("@typo")
    else:
        rd.findings.append(f"{ptype}: no {ptype}-option.default frame; the menu has no rows")
        option_typo = None
    # gallery: one live pulldown with the drawn option labels, one disabled
    labels = []
    if "open" in states:
        for c in rd.children(states["open"]):
            if c.get("name", "").startswith(f"{ptype}-option"):
                tx = next((t for t in rd.children(c) if t["type"] == "text"), None)
                if tx:
                    labels.append(text_of(tx.get("content")).strip())
    if not labels:
        labels = ["First option", "Second option", "Third option"]
    seen = {}
    for i, l in enumerate(labels):  # drawn rows often repeat one label; number them so the demo reads
        seen[l] = seen.get(l, 0) + 1
        if seen[l] > 1:
            labels[i] = f"{l} {seen[l]}"
    placeholder = html.escape(base_val.get("@label", "Select"))
    icon = base_ch.get("@icon", "chevron-down")
    vtypo = f" {base_val['@typo'].replace('.', '-')}" if base_val.get("@typo") else ""
    otypo = f" {option_typo.replace('.', '-')}" if option_typo else ""

    def markup(disabled=False):
        opts = "".join(f"<li class=\"option{otypo}\" role=\"option\" aria-selected=\"false\">{html.escape(l)}</li>" for l in labels)
        return (f"<div class=\"{ptype}\"><button type=\"button\" class=\"prim-reset field\" aria-haspopup=\"listbox\" aria-expanded=\"false\""
                f"{' disabled' if disabled else ''}><span class=\"value{vtypo}\">{placeholder}</span>"
                f"<svg class=\"chevron ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg></button>"
                f"<div class=\"menu-slot\"><ul class=\"menu\" role=\"listbox\">{opts}</ul></div></div>")

    live = (f"<div class=\"cell\">{markup()}<span class=\"cap typo-meta\">click, arrows, Enter, Esc</span></div>"
            f"<div class=\"cell\">{markup(True)}<span class=\"cap typo-meta\">disabled</span></div>")
    return "\n".join(c for c in css if c), [("", live)]


def emit_consumed(ptype, variants, rd, lookup, siblings):
    """Rows that another emitter reads (select-pulldown-option): nothing of their own."""
    return "", []


EMITTERS = {"trigger": emit_trigger, "toggle": emit_toggle,
            "select-pulldown": emit_select_pulldown, "select-pulldown-option": emit_consumed}


# --- page ---------------------------------------------------------------------

HEADER = """/* GENERATED by scripts/penpot-to-gallery.py from the prim/* boards — do not edit.
   Penpot leads: draw the state, re-run the compiler. Resets live in base.css. */
"""

GALLERY_CSS = """
body { margin: 0; background: var(--surface-page); color: var(--text-body-color); padding: var(--space-40) var(--space-24); }
h1 { margin: 0 0 var(--space-8); color: var(--text-h1-color); }
h2 { margin: var(--space-40) 0 var(--space-16); color: var(--text-h2-color); }
h3 { margin: var(--space-24) 0 var(--space-8); color: var(--text-h3-color); }
.lead { max-width: 70ch; margin: 0 0 var(--space-24); }
.row { display: flex; flex-wrap: wrap; gap: var(--space-24); align-items: flex-start; }
.cell { display: flex; flex-direction: column; gap: var(--space-8); align-items: flex-start; }
.cell .cap { color: var(--text-meta-color); }
.on-page, .on-panel { padding: var(--space-16); border-radius: var(--radius-md); margin-top: var(--space-8); position: relative; }
.on-page { background: var(--surface-page); }
.on-panel { background: var(--surface-panel); }
.ground { position: absolute; right: var(--space-8); top: var(--space-4); color: var(--text-meta-color); }
.findings { color: var(--text-small-color); max-width: 90ch; }
.findings li { margin-bottom: var(--space-4); }
.bar { display: flex; gap: var(--space-16); align-items: center; margin-bottom: var(--space-24); }
.ico { fill: currentColor; vertical-align: middle; }
.ico-cell { display: inline-flex; align-items: center; gap: var(--space-8); color: var(--text-body-color); }
"""


def gallery_html(sections: list, findings: list) -> str:
    parts = ["<!doctype html>", "<html lang=\"en\" data-theme=\"dark\">", "<head>", "<meta charset=\"utf-8\">",
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
             "<title>Primitives gallery</title>",
             "<link rel=\"stylesheet\" href=\"css/fonts.css\">", "<link rel=\"stylesheet\" href=\"css/base.css\">",
             "<link rel=\"stylesheet\" href=\"css/tokens.css\">", "<link rel=\"stylesheet\" href=\"css/primitives.css\">",
             "<script src=\"js/base.js\" defer></script>",
             f"<style>{GALLERY_CSS}</style>", "</head>",
             "<body class=\"typo-body\">",
             "<div class=\"bar\"><h1 class=\"typo-h1\">Primitives</h1>"
             "<button class=\"prim-reset typo-small\" style=\"color:var(--text-small-color)\" "
             "onclick=\"var h=document.documentElement;h.dataset.theme=h.dataset.theme==='dark'?'light':'dark'\">"
             "toggle light / dark</button></div>",
             "<p class=\"lead typo-small\">Compiled from the prim/* boards in Penpot. Every element is live: the states you "
             "draw there appear here when you hover, press, Tab or click. Each row once on the page ground, once in a panel.</p>"]
    for ptype, stills in sections:
        parts.append(f"<h2 class=\"typo-h2\">{html.escape(ptype)}</h2>")
        for title, inner in stills:
            # every row twice: on the page ground and inside a panel, because an
            # element may sit directly on the page or in a box, and must work on both
            if title:
                parts.append(f"<h3 class=\"typo-h3\">{html.escape(title)}</h3>")
            parts.append(f"<div class=\"row on-page\">{inner}<span class=\"ground typo-meta\">on surface.page</span></div>"
                         f"<div class=\"row on-panel\">{inner}<span class=\"ground typo-meta\">on surface.panel</span></div>")
    sprite_path = os.path.join(UI, "icons", "icons.svg")
    if os.path.exists(sprite_path):
        names = re.findall(r'<symbol id="([^"]+)"', open(sprite_path).read())
        if names:
            parts.append("<h2 class=\"typo-h2\">icons</h2>")
            for size, cap in (("icon.sm", "typo-small"), ("icon.md", "typo-body"), ("icon.lg", "typo-h3")):
                row = "".join(f"<span class=\"ico-cell {cap}\"><svg class=\"ico\" style=\"width:{var(size)};height:{var(size)}\">"
                              f"<use href=\"icons/icons.svg#{n}\"/></svg>{html.escape(n)}</span>" for n in names)
                parts.append(f"<div class=\"row on-page\">{row}<span class=\"ground typo-meta\">{size} beside {cap[5:]}</span></div>")
    if findings:
        parts.append("<h2 class=\"typo-h2\">Findings</h2><ul class=\"findings typo-small\">")
        parts += [f"<li>{html.escape(f)}</li>" for f in findings]
        parts.append("</ul>")
    # auto-reload: follow the compiler (gallery-sync.py --watch) without touching the tablet
    parts.append("<script>(function(){var seen=null;setInterval(function(){fetch(location.href,{method:'HEAD',cache:'no-store'})"
                 ".then(function(r){var m=r.headers.get('Last-Modified');if(seen&&m&&m!==seen){location.reload();}seen=m;})"
                 ".catch(function(){});},2000);})();</script>")
    parts += ["</body>", "</html>"]
    return "\n".join(parts) + "\n"


def parse_states(board: dict, rd: Reader) -> dict:
    """{type: {variant: {state: frame}}} for one prim/<family> board.

    A board holds a family; a frame's first dot-segment is its type, which must
    start with the family name: `select-pulldown.open` and `select-chip.selected`
    both live on prim/select. Hyphens say which thing, dots say which state."""
    family = norm(board["name"]).split("/", 1)[1]
    out = {}
    for o in rd.children(board):
        if o["type"] != "frame":
            continue
        parts = o["name"].split(".")
        ptype = parts[0]
        if not ptype.startswith(family) or len(parts) < 2:
            rd.findings.append(f"{family}: frame {o['name']!r} ignored (expected {family}[-kind].<state>[.<variant>])")
            continue
        state, variant = parts[1], ".".join(parts[2:])
        if state not in STATES:
            rd.findings.append(f"{ptype}: unknown state {state!r} in {o['name']!r}")
            continue
        variants = out.setdefault(ptype, {})
        if state in variants.setdefault(variant, {}):
            rd.findings.append(f"{ptype}: {o['name']!r} exists twice; the first one wins")
            continue
        variants[variant][state] = o
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--out-css", default=os.path.join(UI, "css", "primitives.css"))
    ap.add_argument("--out-html", default=os.path.join(UI, "gallery.html"))
    args = ap.parse_args()

    file = Penpot().file(args.file)
    page = page_by_name(file, PAGE)
    if page is None:
        sys.exit(f"page {PAGE!r} not found")
    objs = page["objects"]
    findings = []
    rd = Reader(objs, children_index(objs), findings)
    lookup = token_lookup(file)
    css, sections = [HEADER], []
    for k in rd.kids.get("00000000-0000-0000-0000-000000000000", []):
        board = objs[k]
        if board["type"] != "frame" or not norm(board["name"]).startswith("prim/"):
            continue
        types = parse_states(board, rd)
        for ptype, variants in types.items():
            if ptype not in EMITTERS:
                findings.append(f"{ptype}: drawn, but the compiler has no emitter for this type yet")
                continue
            rules, stills = EMITTERS[ptype](ptype, dict(sorted(variants.items(), key=lambda kv: (kv[0] != "", kv[0]))), rd, lookup, types)
            if rules:
                css.append(f"/* {ptype} */\n{rules}")
            if stills:
                sections.append((ptype, stills))
    with open(args.out_css, "w") as fh:
        fh.write("\n\n".join(css) + "\n")
    with open(args.out_html, "w") as fh:
        fh.write(gallery_html(sections, findings))
    print(args.out_css, "|", args.out_html, "|", [s[0] for s in sections])
    for f in findings:
        print("  finding:", f)


if __name__ == "__main__":
    main()
