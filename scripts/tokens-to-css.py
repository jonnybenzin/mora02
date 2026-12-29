#!/usr/bin/env python3
"""Generate CSS custom properties and typography classes from assets/tokens.

Why: the token files are pulled from Penpot (penpot-inspect.py tokens); this
script is the only way values reach CSS, so the stylesheet can never drift
from the design file. Run it after every token pull. Output is overwritten.

Mapping:
  color.gray.85           -> --color-gray-85: #dadada
  space.8 / radius.md     -> --space-8: 8px / --radius-md: 8px
  shadow.1                -> --shadow-1: 0 0 8px 0 rgba(...)
  theme/dark              -> :root            (dark is the default mode)
  theme/light             -> [data-theme=light]
  semantic text.h1.color  -> --text-h1-color: var(--ink-primary)
  typo.h1                 -> .typo-h1 { font: ... }
  motion.base (number)    -> --motion-base: 300ms   (motion.* numbers are milliseconds)
  delay.short (number)    -> --delay-short: 60ms    (delay.* numbers too)
  curve.spring.x1..y2     -> --curve-spring: cubic-bezier(x1, y1, x2, y2)
  alpha.disabled (opacity)-> --alpha-disabled: 0.4  (Penpot stores 0..1 or a percentage)
References `{a.b.c}` become var(--a-b-c), so the layering survives in CSS.

Usage: tokens-to-css.py [--tokens DIR] [--out FILE]
"""

import argparse
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def line_height(size: float, factor) -> str:
    """The line height of a role in whole pixels, rounded up. 13 px at 1.2 is 15.6 px: no
    screen draws that, the browser makes the rows of a list 15 and 16 px in turn. Penpot
    draws a one-line text as high as the rounded-up line (16), so this is the drawn height.
    The token keeps its factor; a value that is no plain factor is passed on as it is."""
    try:
        return f"{math.ceil(size * float(factor) - 1e-6)}px"
    except (TypeError, ValueError):
        return str(factor)
DEFAULT_TOKENS = os.path.join(HERE, "..", "assets", "tokens")
DEFAULT_OUT = os.path.join(HERE, "..", "apps", "pilot", "ui", "css", "tokens.css")

PX_TYPES = {"spacing", "borderRadius", "fontSizes", "dimension", "sizing", "borderWidth", "strokeWidth"}


def var_name(token: str) -> str:
    return "--" + re.sub(r"[^a-z0-9]+", "-", token.lower()).strip("-")


def ref_or_value(value, unit: str = "") -> str:
    """`{a.b}` -> var(--a-b); literal -> literal + unit."""
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        return f"var({var_name(value[1:-1])})"
    return f"{value}{unit}"


def flatten(node, path=()):
    if isinstance(node, dict):
        if "$value" in node:
            yield ".".join(path), node
        # Keep descending: the UI forbids a token that is also a group, the API does not; never lose one silently.
        for k, v in node.items():
            if not k.startswith("$"):
                yield from flatten(v, path + (k,))


def shadow_css(value) -> str:
    """Each field may reference another token (glow.blue: blur {glow.blur}, colour
    {color.blue.40}); a reference becomes var(), a literal gets its unit."""
    layers = value if isinstance(value, list) else [value]
    out = []
    for s in layers:
        inset = "inset " if s.get("inset") else ""
        px = [ref_or_value(s.get(k, 0), "px") for k in ("offsetX", "offsetY", "blur", "spread")]
        out.append(f"{inset}{' '.join(px)} {ref_or_value(s['color'])}")
    return ", ".join(out)


def shadow_filter_css(value) -> str:
    """The same shadow as filter: drop-shadow(). CSS takes the standard deviation
    there, and Penpot renders a shadow with stdDeviation = blur / 2 (filters.cljs),
    so half the blur gives the same halo as the box-shadow form. No spread."""
    layers = value if isinstance(value, list) else [value]
    out = []
    for s in layers:
        x, y = (ref_or_value(s.get(k, 0), "px") for k in ("offsetX", "offsetY"))
        blur = ref_or_value(s.get("blur", 0), "px")
        out.append(f"drop-shadow({x} {y} calc({blur} / 2) {ref_or_value(s['color'])})")
    return " ".join(out)


def opacity_css(v) -> str:
    """Penpot stores an opacity token as 0..1 or as a percentage; CSS opacity wants 0..1."""
    s = str(v).strip()
    if s.startswith("{"):
        return ref_or_value(s)
    return f"{float(s[:-1]) / 100:g}" if s.endswith("%") else f"{float(s):g}"


def declaration(name: str, tok: dict) -> str | None:
    t, v = tok["$type"], tok["$value"]
    if t == "typography":  # handled as a class, see typo_class()
        return None
    if t == "shadow":   # plus a filter twin: a frame without fill casts the shadow of its content
        return f"{var_name(name)}: {shadow_css(v)};\n  {var_name(name)}-filter: {shadow_filter_css(v)};"
    if t == "fontFamilies":
        fam = v[0] if isinstance(v, list) else v
        return f"{var_name(name)}: '{fam}';"
    if t == "fontWeights":  # "400" or "400 Italic": weight only; style lives in the typo class
        return f"{var_name(name)}: {str(v).split()[0]};"
    if t == "opacity":
        return f"{var_name(name)}: {opacity_css(v)};"
    if t == "number" and name.startswith(("motion.", "delay.")):  # durations and waits: ms by convention
        unit = "" if str(v).startswith("{") else "ms"
        return f"{var_name(name)}: {ref_or_value(v, unit)};"
    if t in PX_TYPES:
        # a zero keeps its unit: `calc(var(--space-000) + 12px)` is invalid with a bare 0
        unit = "" if str(v).startswith("{") else "px"
        return f"{var_name(name)}: {ref_or_value(v, unit)};"
    return f"{var_name(name)}: {ref_or_value(v)};"


def typo_class(name: str, tok: dict, lookup: dict) -> str:
    """One class per typography role; letter spacing is stored in px in Penpot
    and emitted in em so it scales with the role's size."""
    v = tok["$value"]
    cls = "." + var_name(name)[2:]

    def deref(x):
        while isinstance(x, str) and x.startswith("{"):
            x = lookup[x[1:-1]]["$value"]
        return x

    size = float(deref(v["fontSizes"]))
    weight = str(deref(v["fontWeights"]))
    style = "italic" if "italic" in weight.lower() else "normal"
    ls_px = float(deref(v.get("letterSpacing", "0")) or 0)
    ls = f"{ls_px / size:.3f}em" if ls_px else "0"
    fam = deref(v["fontFamilies"][0] if isinstance(v["fontFamilies"], list) else v["fontFamilies"])
    fam = fam[0] if isinstance(fam, list) else fam
    case = deref(v.get("textCase", "none"))
    lines = [
        f"{cls} {{",
        f"  font-family: {ref_or_value(v['fontFamilies'][0]) if isinstance(v['fontFamilies'], list) else ref_or_value(v['fontFamilies'])};",
        f"  font-size: {ref_or_value(v['fontSizes'], 'px')};",
        f"  font-weight: {ref_or_value(v['fontWeights']) if str(v['fontWeights']).startswith('{') else weight.split()[0]};",
        f"  font-style: {style};",
        f"  line-height: {line_height(size, deref(v['lineHeights']))};",
        f"  letter-spacing: {ls};",
        f"  text-transform: {case};",
        "}",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tokens", default=DEFAULT_TOKENS)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    meta = json.load(open(os.path.join(args.tokens, "$metadata.json")))
    sets = {}
    for name in meta["tokenSetOrder"]:
        sets[name] = json.load(open(os.path.join(args.tokens, f"{name}.json")))
    lookup = {n: t for body in sets.values() for n, t in flatten(body)}

    root, light, classes = [], [], []
    for set_name, body in sets.items():
        target = light if set_name == "theme/light" else root
        target.append(f"  /* set: {set_name} */")
        for name, tok in flatten(body):
            if tok["$type"] == "typography":
                classes.append(typo_class(name, tok, lookup))
        # the declarations of a set in the order a reader looks for them: by name, a number
        # in the name by its value (gray-00, gray-10, gray-15), not as Penpot happens to list them
        for name, tok in sorted(flatten(body), key=lambda nt: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", nt[0])]):
            if name.startswith("studio."):   # settings for motion-to-css.py, which makes rules of them: no page asks for one by name
                continue
            d = declaration(name, tok) if tok["$type"] != "typography" else None
            if d:
                target.append("  " + d)

    # A curve is four numbers and a token holds one: curve.<name>.x1/y1/x2/y2 are edited
    # one by one in Penpot and meet here as the curve a transition can name
    curves = sorted({n.split(".")[1] for n in lookup if n.startswith("curve.") and n.count(".") == 2
                     and all(f"curve.{n.split('.')[1]}.{k}" in lookup for k in ("x1", "y1", "x2", "y2"))})
    if curves:
        root.append("  /* curves: four number tokens each */")
        root += [f"  --curve-{c}: cubic-bezier({', '.join(f'var(--curve-{c}-{k})' for k in ('x1', 'y1', 'x2', 'y2'))});" for c in curves]

    header = ("/* GENERATED by scripts/tokens-to-css.py from assets/tokens — do not edit.\n"
              "   Penpot leads: tune tokens there, pull them, regenerate. */\n")
    css = [header, ":root {", *root, "}", "", "[data-theme=light] {", *light, "}", "", *classes, ""]
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write("\n".join(css))
    print(args.out, f"({len(root)} + {len(light)} declarations, {len(classes)} typo classes)")


if __name__ == "__main__":
    main()
