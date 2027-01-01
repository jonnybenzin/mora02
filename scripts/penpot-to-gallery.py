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
Scale per state comes from scale.<type>.<state> number tokens (1.1 = 110 %):
the state rule gets `transform: scale(var(--scale-…))`, the neighbours keep
their place; motion.<type>.scale is its duration. Penpot has no scale token
and cannot draw a transform, so, like motion, the value lives in the library
and is read by name.

Opacity tokens (alpha.*) compile to `opacity: var(--alpha-…)`. On a state
frame itself (trigger.disabled, toggle.disabled.off, select-pulldown.disabled)
the token fades the whole primitive in that state - the designer draws the
disabled state as usual and applies `alpha.disabled` to the frame, so the rule
"disabled = the same, fainter" lives in Penpot, not here. On a part (a knob)
it fades that part. A literal opacity slider value is emitted and reported.

Page `02 components` holds the comp/<family> boards (card, list-row, ...). The
same naming applies (`card-tile.default.flow`), plus a content sample in
parentheses: `card-tile.default (long)` is the same state and variant with
other text, shown beside it so a line budget and a growing body can be seen.
Components compile through one generic tree emitter: every child of a state
frame is a part named by its role; frames become flex boxes, texts become
text parts. How a text behaves is read the way Penpot renders it (TEXT panel):
  auto-height  wraps and grows, the container grows with it
  auto-width   one line, never wraps, ellipsis when too long
  fixed        a line budget: height / line-height lines, then ellipsis
  flex 100 %   fills the rest; the budget is the drawn remainder
The flex-element "Fix" that Penpot shows on a text means nothing here: the
text engine resizes an auto text anyway (commit-resize-text, 2.17.2).

Usage: penpot-to-gallery.py FILE [--out-css PATH] [--out-html PATH] [--out-components-css PATH]
"""

import argparse
import html
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pixel_icon  # noqa: E402
from penpot_api import Penpot, children_index, page_by_name, resolve, text_of, token_lookup  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "..", "apps", "pilot", "ui")
PAGES = [("01 primitives", "prim/", "Primitives"), ("02 components", "comp/", "Components")]
SAMPLE = re.compile(r"^(.*?)\s*\(([\w .-]+)\)\s*$")   # `card-tile.default (long)`, `(no media)` -> name, sample tag


SAY_FONTS = False   # a text without a typography token states its font: on screens, where a figure is drawn large once


def drop_stale_spacing_tokens(file: dict, lookup: dict) -> list[str]:
    """Take a margin or padding token off every layer that no longer holds its value.

    Penpot keeps a spacing token applied to a copy after the copy's own value was changed:
    a row placed in an expander with its margin set to 0 still says `m2: space.020`. The
    editor shows and lays out the value (0); a compiler that trusts the token writes 20.
    The value is what the designer sees, so it wins: the token entry goes before anything
    reads the layer, and every reader keeps its one rule (token, else number). Told once,
    with a count - it is Penpot's bookkeeping, nothing to repair in the drawing."""
    worth, count, boards = {}, 0, set()

    def value(name):
        if name not in worth:
            try:
                worth[name] = float(resolve(lookup[name]["$value"], lookup))
            except (KeyError, TypeError, ValueError):
                worth[name] = None
        return worth[name]

    for page in file["data"]["pagesIndex"].values():
        for o in page["objects"].values():
            tok = o.get("appliedTokens")
            if not tok:
                continue
            for group, attr in (("m", "layoutItemMargin"), ("p", "layoutPadding")):
                held = o.get(attr) or {}
                for key in [group + i for i in "1234"]:
                    if key in tok and value(tok[key]) is not None and round(value(tok[key])) != round(held.get(key, 0) or 0):
                        del tok[key]
                        count += 1
                        boards.add(page["name"])
    return [f"spacing: {count} margin/padding token(s) stood on layers that hold another value (a copy whose spacing was changed "
            f"keeps its main's token in Penpot); the value is compiled - pages: {', '.join(sorted(boards))}"] if count else []


# a row in an expander's content, directly or in one of its columns
EXPANDER_ROW = re.compile(r"^(.* > \.view-expander > \.content > \.content-inner(?: > \.col(?::nth-child\(\d+\))?)?) > \.row-[\w-]+$")
EXPANDER_ANY = re.compile(r" > \.content-inner(?: > \.col(?::nth-child\(\d+\))?)? > \*$")
PATTERN = "pattern"   # the tag of the pattern form: `vocab.default.large (pattern)`
# A vocabulary called by hand - a slash command in the chat - is a run with faces, each
# drawn as a frame `command.<face>.large (<vocabulary>)` (scripts/penpot-command-build.py).
# There is no type `command`: a face is the vocabulary's step with its triggers on, so it
# compiles as a form of COMMAND_OF, told against the state the face shows. Its address is
# its own (`.vocab--command[data-command][data-face]`), not data-form: the rules of the
# vocabulary's form must not reach it, nor its rules that form.
# The faces that look the same whatever the command (running, done) are drawn once, under the
# tag ALL_COMMANDS: `command.busy.large (all)`; the chat writes the command's title into them.
COMMAND, COMMAND_OF, ALL_COMMANDS = "command", "vocab", "all"
COMMAND_HEADER = "command-header"   # the component every face has for its header (title, switch, lamp)
COMMAND_FACES = {"default": "default", "edit": "default", "busy": "busy", "done": "done"}   # face -> the state it is told against


def is_form(tag: str) -> bool:
    """A sample whose tag carries a dot is named after a vocabulary (`vocab.default.large
    (clip.generate)`): not other content in the same build, but that vocabulary's own form.
    It gets rules of its own (form_rules) and its card says which form it is (data-form).

    `(pattern)` is the form no vocabulary owns: one row per KIND of parameter
    (`row-toggle-fourth.default (bool)`), from which the page puts a form together for
    every vocabulary that has none drawn. It compiles like any form; what its brackets
    may say is checked against the kinds (form_params)."""
    return "." in tag or tag == PATTERN or tag in _dotless_ops()


_DOTLESS_OPS = None


def _dotless_ops() -> frozenset:
    """The vocabularies whose name carries no dot (`notify`): a form is named after its
    vocabulary, and the dot was only ever how most of those names happen to look.
    `vocab.default.large (notify)` compiled as a content sample, not as that vocabulary's
    form (2026-12-11). Without the vocabulary at hand the dot stays the only sign."""
    global _DOTLESS_OPS
    if _DOTLESS_OPS is None:
        try:
            sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
            from mora02_core.pipeline import vocab
            _DOTLESS_OPS = frozenset(n for n in vocab.op_names() if "." not in n)
        except Exception:  # noqa: BLE001 - the compiler must run without the vocabulary too
            _DOTLESS_OPS = frozenset()
    return _DOTLESS_OPS
# `done` (a step that has run) follows `busy`; `matching` (a carried piece fits its
# neighbour) follows `dragging`, so a piece that is both carried and matching shows the match.
# Neither has a real trigger: the script sets `.is-done` / `.is-matching`. `target` (the piece
# a jump lands on, lit for a moment) comes last, so it shows on a piece in any other state.
STATES = ["default", "hover", "active", "pulse", "focus", "disabled", "busy", "waiting", "done", "open", "filled", "selected",
          "dragging", "matching", "collapsed", "target"]
# `waiting` is a mark's (static-dot): nothing runs, a person is asked - the dot of a gate.
# states a live card reaches by typing, with the caption that says how (no still is drawn)
TYPED_STATES = {"open": "/ opens", "filled": "typing fills"}
TYPED_VARIANTS = {"command": "Enter arms"}   # a variant the script switches to: no still of its own either
# a `(prose)` sample of a message: the parts under `text` are the blocks of rendered
# Markdown, named by role; each role is also the tag(s) the renderer emits for it, so
# one rule styles the Penpot sample (.h) and the real answer (h1, h2, ...) alike
PROSE_TAGS = {"h": ["h1", "h2", "h3", "h4", "h5", "h6"], "body": ["p", "ul", "ol", "blockquote"],
              "code": ["pre"], "table": ["table"], "list": ["ul", "ol"]}
PROSE_INNER = {("code", "text"): ["code"]}   # inside a block: `pre > code` is the code text
# syntax colours: a semantic token `text.code.<kind>.color` in Penpot colours these
# highlight.js classes in a code block; no token, no rule (the code colour holds)
SYNTAX_CLASSES = {"keyword": [".hljs-keyword", ".hljs-literal", ".hljs-type", ".hljs-selector-tag"],
                  "builtin": [".hljs-built_in", ".hljs-name"],
                  "function": [".hljs-title.function_", ".hljs-title.class_", ".hljs-title"],
                  "string": [".hljs-string", ".hljs-regexp", ".hljs-template-tag"],
                  "number": [".hljs-number", ".hljs-symbol"],
                  "comment": [".hljs-comment", ".hljs-quote", ".hljs-meta"],
                  "variable": [".hljs-variable", ".hljs-attr", ".hljs-attribute", ".hljs-params", ".hljs-property"],
                  "operator": [".hljs-operator", ".hljs-punctuation"]}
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
    "scale": ["transform"],
    "mark": ["opacity", "max-width", "margin-left", "transform"],
    "label": ["top", "font-size", "line-height", "letter-spacing", "transform"],
    "content": ["grid-template-rows", "margin-top", "margin-bottom", "opacity"],
    "highlighter": ["left", "width", "transform"],
    "show": ["opacity", "transform", "visibility"],
    "width": ["width"],   # a shell variant drawn narrower (the folded sidebar) glides there
    "lamp": ["background-color", "color", "box-shadow"],       # select-switch: the chosen option lights
    "afterglow": ["background-color", "color", "box-shadow"],  # select-switch: the option that was on dims
    "cut": ["max-height"],     # input-source: a cut text opens to its full height and closes again
}


# types whose primitive turns its mark by var(--mark-turn) when a copy rotates the icon (read_tree)
MARK_TURN = {"trigger"}
# nav types: the side the main draws its icon on (-1 before the label, 1 after); a copy drawn
# the other way round gets --mark-order on its placement rule (read_tree)
MARK_ORDER = {}

# which motion aspect a changing CSS property of a component part belongs to
PART_ASPECT = {"color": "color", "background-color": "background", "background": "background", "opacity": "show",
               "box-shadow": "shadow", "outline-width": "outline", "outline-color": "outline", "outline-offset": "outline",
               "transform": "scale", "border-radius": "radius"}


def space_var(lookup: dict, px: int) -> str:
    """var(--…) of the spacing-scale token worth `px`, looked up by value: the designer
    may rename the scale (space.16 -> space.016) and the gallery's own chrome must follow.
    Falls back to the literal when the scale has no such step."""
    for name, tok in lookup.items():
        if tok.get("$type") == "spacing" and ".prose." not in name and str(tok.get("$value")).strip() == str(px):
            return var(name)
    return f"{px}px"


def scale_of(ptype: str, state: str, lookup: dict, variant: str = "") -> dict:
    """transform: scale(var(--scale-<type>[-<variant>]-<state>)) if the library has that token.

    A variant's own token wins over the type's (scale.trigger.icon.hover before
    scale.trigger.hover): the bare icon trigger stays still while the boxed one
    grows. A factor that resolves to 1 means "no change" and emits nothing, so
    the state carries no transform at all instead of scale(1)."""
    names = ([f"scale.{ptype}.{variant}.{state}"] if variant else []) + [f"scale.{ptype}.{state}"]
    for name in names:
        if name in lookup:
            try:
                factor = float(resolve(lookup[name]["$value"], lookup))
            except (KeyError, TypeError, ValueError):
                factor = None
            if factor == 1:
                # a variant that opts out must undo the type's rule, which matches it too
                return {"transform": "none"} if variant and name != names[-1] and names[-1] in lookup else {}
            return {"transform": f"scale({var(name)})"}
    return {}


# --- helpers ----------------------------------------------------------------

def var(token: str) -> str:
    return "var(--" + re.sub(r"[^a-z0-9]+", "-", token.lower()).strip("-") + ")"


def token_worth(variable: str, lookup: dict):
    """What a token's custom property is worth, as the compiler writes a bare number
    (`var(--space-200)` -> `200px`); None where the token is no plain number."""
    for name, tok in lookup.items():
        if var(name) == variable:
            try:
                number = float(resolve(tok.get("$value"), lookup))
            except (TypeError, ValueError, KeyError):
                return None
            return f"{round(number)}px"
    return None


PARAM = re.compile(r"^(.*?)\s*\(([\w.-]+)(?:\s*=\s*([^()]*?))?\s*\)\s*$")   # `row-radio-fourth (format)` or `(format=square)` -> role, parameter, start
FORM_DEFAULTS = {}   # vocabulary -> {parameter: the value its form starts on}; None while a vocabulary could not be read


def part_name(name: str | None) -> tuple[str, str | None]:
    """A part's role and the parameter it stands for. A row of a form is named after how it
    is built (`row-radio-fourth`); which parameter of the vocabulary it sets stands in a
    bracket behind (`row-radio-fourth (format)`). The bracket is not part of the role: two
    rows built alike share their rules whatever they set, and the element says the
    parameter itself (data-param), for the page that fills the form in."""
    t = typename(name or "")
    m = PARAM.match(t)
    return (m.group(1), m.group(2)) if m and m.group(1) else (t, None)


def is_row(role: str) -> bool:
    """A part of the row family (board comp / row), with or without its state in the name:
    `row-text-fourth`, `row-text-fourth.default`. Rows exist to set a parameter, so a
    bracket behind one always names a parameter, never a content sample."""
    return role.split(".", 1)[0].startswith("row-") and role.split(".", 1)[0] in KNOWN_TYPES


def part_start(name: str | None) -> str | None:
    """The value a part's parameter starts on, written behind the parameter in the bracket:
    `row-pulldown-half (animation=none)`. None where the bracket names the parameter only.

    Why in the drawing: which of the allowed values a form proposes is the designer's call
    (user 2026-12-04), one vocabulary at a time. What the values ARE stays the vocabulary's:
    form_params checks the start against it and hands the valid ones on as its defaults."""
    m = PARAM.match(typename(name or ""))
    return m.group(3) if m and m.group(1) else None


def start_value(param, text: str):
    """`text` as a value of this parameter, or a ValueError that says what it takes."""
    kind = getattr(param, "type", "string")
    if getattr(param, "choices", None):
        if text not in param.choices:
            raise ValueError("it takes " + ", ".join(repr(c) for c in param.choices))
        return text
    low, high = getattr(param, "min", None), getattr(param, "max", None)
    if low is not None or high is not None:
        # a number with a declared range: the start lies inside it, or the vocabulary
        # would skip it without a word when it reads the file (vocab._fits)
        span = f"{low:g} to {high:g}" if low is not None and high is not None else f"{low:g} or more" if low is not None else f"{high:g} or less"
        try:
            number = float(text.replace(",", "."))
        except ValueError:
            raise ValueError(f"it takes a number, {span}") from None
        if (low is not None and number < low) or (high is not None and number > high):
            raise ValueError(f"it takes {span}")
        text = text.replace(",", ".")
    if kind == "bool":
        if text.lower() not in ("true", "false"):
            raise ValueError("it takes true or false")
        return text.lower() == "true"
    if kind == "int":
        try:
            return int(text)
        except ValueError:
            raise ValueError("it takes a whole number") from None
    if not text:
        raise ValueError("no value behind the `=`")
    return text


def form_params(rd: "Reader", frame: dict, label: str) -> None:
    """What a vocabulary's form says about its parameters, told against the vocabulary
    itself: a bracket that names no parameter of it, a parameter named twice, and the
    parameters no part of the form stands for. Findings only; the form compiles as drawn."""
    named, starts, todo = {}, {}, [frame]
    while todo:
        for ch in rd.children(todo.pop()):
            param = part_name(ch.get("name"))[1]
            if param:
                named.setdefault(param, []).append(part_name(ch.get("name"))[0])
                if part_start(ch.get("name")) is not None:
                    starts.setdefault(param, part_start(ch.get("name")))   # named twice: the first one's, like the finding below says
            if instance_of(ch) and not (ch.get(EXPANDER_KIND) or instance_of(ch)[0].endswith("-expander")
                                        or is_row(instance_of(ch)[0])):
                continue   # a copy's inside is its type's, not the form's; its own bracket (a row placed as a copy) was read above
            # also the copy of an expander: what it holds are rows of this form. And the copy
            # of a row: a row with two or three fields sets as many parameters, and the
            # bracket then stands on each cell (`cell-left (seed)`), renamed in the copy
            todo.append(ch)
    try:
        sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
        from mora02_core.pipeline import vocab
        if label == PATTERN:
            # the pattern's brackets name kinds of parameter, not parameters; a start means nothing here
            kinds = list(vocab.PARAM_KINDS)
            for kind, roles in named.items():
                if kind not in kinds:
                    rd.findings.append(f"form (pattern): '{roles[0]} ({kind})' names no kind of parameter (the kinds: {', '.join(kinds)})")
                elif len(roles) > 1:
                    rd.findings.append(f"form (pattern): the kind '{kind}' has {len(roles)} rows ({', '.join(roles)}); the first one is taken")
            if (missing := [k for k in kinds if k not in named]):
                rd.findings.append(f"form (pattern): no row for the kind {', '.join(missing)}; a parameter of that kind gets the row for 'text'"
                                   if "text" in named else f"form (pattern): no row for the kind {', '.join(missing)}; name one `row-... ({missing[0]})`")
            if starts:
                rd.findings.append(f"form (pattern): a start in a bracket ({', '.join(f'{k}={v}' for k, v in starts.items())}) says nothing in the pattern")
            return
        op = vocab.get_op(label)
    except Exception as exc:   # noqa: BLE001 - the registry is a check here, never a reason to stop
        rd.findings.append(f"form ({label}): the vocabulary could not be read ({exc}); parameters not checked")
        FORM_DEFAULTS[None] = True   # not known what holds: the defaults file is left as it is
        return
    if op is None:
        rd.findings.append(f"form ({label}): no vocabulary of this name; parameters not checked")
        return
    # The form of a family (vocab.FAMILIES, named after it) is drawn once for all its ops:
    # their parameters together, and `mode`, the row that chooses the op. Any form of a
    # step that reads one input may draw `in`, where that input comes from.
    family = getattr(vocab, "FAMILIES", {}).get(label)
    ops = [o for o in (vocab.get_op(n) for n in family["ops"]) if o] if family else [op]
    params = list({p.name: p for o in ops for p in o.params}.values())
    known = [p.name for p in params] + (["mode"] if family else []) + (["in"] if any(o.consumes == "one" for o in ops) else [])
    mine = FORM_DEFAULTS.setdefault(label, {})
    for param, text in starts.items():
        if param not in known:
            continue   # said below
        holder = next((p for p in params if p.name == param), None)
        if getattr(holder, "shown", ()):
            # steps and cfg belong to the chosen model; one start for all overrules each one's own
            rd.findings.append(f"form ({label}): '{named[param][0]} ({param}={text})': every model brings its own {param}; the start is not taken")
            continue
        try:
            mine[param] = start_value(next(p for p in params if p.name == param), text)
        except ValueError as exc:
            rd.findings.append(f"form ({label}): '{named[param][0]} ({param}={text})' is no value of '{param}': {exc}; the start is not taken")
    for param, roles in named.items():
        if param not in known:
            rd.findings.append(f"form ({label}): '{roles[0]} ({param})' names no parameter of {label} (it has: {', '.join(known)})")
        elif len(roles) > 1:
            rd.findings.append(f"form ({label}): parameter '{param}' is named by {len(roles)} parts ({', '.join(roles)}); one sets it")
    missing = [k for k in known if k not in named and k not in ("mode", "in")]
    if missing:
        rd.findings.append(f"form ({label}): no part stands for {', '.join(missing)}; name the row that sets it `row-... (parameter)`")


def norm(name: str) -> str:
    """Penpot shows `prim / trigger` for `prim/trigger`; the address is the slash form."""
    return re.sub(r"\s*/\s*", "/", name or "").strip()


def typename(name: str) -> str:
    """A layer's name without its library folder: Penpot writes the component's
    group into the layer name (`list / list-row.default`), the type is the last
    segment. `ico/<name>` keeps its folder, that prefix IS the icons' address."""
    n = norm(name)
    return n if n.startswith("ico/") else n.rsplit("/", 1)[-1]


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


def color_token_by_value(lookup: dict, hex_: str) -> str | None:
    """Name of the colour token worth this hex, or None. Penpot's gradient stops cannot
    carry a token (2.17), so the designer types the token's value and the compiler maps it
    back - the same convention as space_var() for the spacing scale. Several tokens can be
    worth it: the page's own ground goes first (what fades out does so into the page and
    follows its colour, in the light theme too), then the palette, and a token that only
    points at another one last - color.divider.panel has the page's colour as well, and a
    fade must not change with the dividers (2026-12-28)."""
    want = (hex_ or "").lower()
    hits = []
    for name, tok in lookup.items():
        if tok.get("$type") != "color":
            continue
        value = resolve(tok.get("$value"), lookup)
        if isinstance(value, str) and value.lower() == want:
            hits.append(name)
    # a token that points at another one comes last: its value is that one's
    hits.sort(key=lambda n: (n != "surface.page", str(lookup[n].get("$value")).startswith("{"), not n.startswith("color."), n))
    return hits[0] if hits else None


def gradient_css(fill: dict, lookup: dict, label: str, findings: list) -> str:
    """A Penpot gradient fill as CSS. Stops: the token worth the stop's colour, faded with
    color-mix when the stop has an opacity; a stop without a token stays literal and is
    reported. Linear: the angle from the start/end points (CSS 0deg = to top)."""
    import math
    g = fill["fillColorGradient"]
    stops = []
    for st in g.get("stops") or []:
        name = color_token_by_value(lookup, st.get("color"))
        base = var(name) if name else st.get("color")
        if not name:
            findings.append(f"{label}: gradient stop {st.get('color')} is no colour token's value")
        op = st.get("opacity", 1)
        color = base if op in (None, 1) else f"color-mix(in srgb, {base} {round(op * 100)}%, transparent)"
        stops.append(f"{color} {round((st.get('offset') or 0) * 100)}%")
    if g.get("type") == "radial":
        return f"radial-gradient(circle, {', '.join(stops)})"
    dx, dy = g.get("endX", 0.5) - g.get("startX", 0.5), g.get("endY", 1) - g.get("startY", 0)
    angle = round(math.degrees(math.atan2(dx, -dy))) % 360
    return f"linear-gradient({angle}deg, {', '.join(stops)})"


def leaf(text_shape: dict) -> dict:
    n = text_shape.get("content") or {}
    while n.get("children"):
        n = n["children"][0]
    return n


FOUR = {"padding": [f"padding-{side}" for side in ("top", "right", "bottom", "left")],
        "margin": [f"margin-{side}" for side in ("top", "right", "bottom", "left")],
        "border-radius": [f"border-{corner}-radius" for corner in ("top-left", "top-right", "bottom-right", "bottom-left")]}


def short(decl: dict) -> dict:
    """Four sides that are all said in one rule are written as one line, where the first of
    them stood. Inside the compiler every side stays a property of its own (a state changes
    one side, not four); only the written rule is shorter. A rule that says fewer than four
    keeps them as they are, so it still overrides side by side."""
    for name, sides in FOUR.items():
        if not all(k in decl for k in sides):
            continue
        a, b, c, d = (decl[k] for k in sides)
        value = a if a == b == c == d else f"{a} {b}" if a == c and b == d else f"{a} {b} {c}" if b == d else f"{a} {b} {c} {d}"
        decl = {(name if k == sides[0] else k): (value if k == sides[0] else v) for k, v in decl.items() if k == sides[0] or k not in sides}
    return decl


def one_per_line(selector: str) -> str:
    """A list of selectors, one to a line (commas inside :is(), :not() and :has() stay)."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(selector):
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and not depth:
            out.append(selector[start:i].strip())
            start = i + 1
    return ",\n".join(out + [selector[start:].strip()])


def block(selector: str, decl: dict) -> str:
    decl = short({k: v for k, v in decl.items() if not k.startswith("@")})
    if not decl:
        return ""
    return f"{one_per_line(selector)} {{" + "".join(f"\n  {k}: {v};" for k, v in decl.items()) + "\n}"


def from_board(frame: dict) -> str:
    """The comment above the rules of one board: where to go in Penpot to change them."""
    return f"\n/* from {typename(frame.get('name', ''))} */"


def specificity(selector: str) -> tuple:
    """(ids, classes, elements) of one selector. :where() counts nothing; :is(), :not() and
    :has() count as their heaviest argument."""
    ids = classes = elements = 0
    i, n = 0, len(selector)
    while i < n:
        ch = selector[i]
        if ch == "#":
            ids += 1
        elif ch in ".[":
            classes += 1
            if ch == "[":
                i = selector.index("]", i)
        elif ch == ":":
            pseudo_element = selector.startswith("::", i)
            j = i + (2 if pseudo_element else 1)
            k = j
            while k < n and (selector[k].isalnum() or selector[k] in "-_"):
                k += 1
            name, inner = selector[j:k], None
            if k < n and selector[k] == "(":
                depth, m = 1, k + 1
                while depth:
                    depth += (selector[m] == "(") - (selector[m] == ")")
                    m += 1
                inner, k = selector[k + 1:m - 1], m
            if pseudo_element:
                elements += 1
            elif name in ("is", "not", "has") and inner is not None:
                a, b, c = max(specificity(part) for part in one_per_line(inner).split(",\n"))
                ids, classes, elements = ids + a, classes + b, elements + c
            elif name != "where":
                classes += 1
            i = k
            continue
        elif ch.isalpha() and (i == 0 or selector[i - 1] in " >+~("):
            elements += 1
        if ch in ".#" or ch.isalpha():
            i += 1
            while i < n and (selector[i].isalnum() or selector[i] in "-_"):
                i += 1
            continue
        i += 1
    return ids, classes, elements


def touches(prop: str) -> str:
    """What a property can override: itself, and everything of its shorthand. Wide on
    purpose (min-width and min-height count as one): a wrong 'no' would change the page."""
    if prop in ("row-gap", "column-gap"):
        return "gap"
    if prop in ("top", "right", "bottom", "left"):
        return "inset"
    return prop if prop.startswith("-") else prop.split("-")[0]


# Where the parts of a primitive sit in its markup: (root or part, part) -> what lies between
# the two. The emitters write `.view-expander .label`; written like that, the rule reaches
# every layer named `label` anywhere below an expander, also the one of a component that was
# only placed in it (the header of a batch row took the expander header's padding). A
# primitive addresses its own parts by their path, as a component does.
OWN = {("box", "mark"): "", ("field", "value"): "", ("track", "knob"): "",
       ("input", "input-field"): "", ("input", "label"): "", ("input-title", "label"): "",
       **{(nav, part): "" for nav in ("nav-breadcrumb", "nav-link", "nav-menu", "nav-text") for part in ("icon", "label")},
       **{(kind, part): between for kind in ("select-check", "select-radio")
          for part, between in (("box", ""), ("mark", ".box"), (f"{kind}-input", ""))},
       ("select-chip", "mark"): "", ("select-chip", "remove"): "",
       ("select-pulldown", "field"): "", ("select-pulldown", "chevron"): ".field", ("select-pulldown", "value"): ".field",
       ("select-pulldown", "menu-slot"): "", ("select-pulldown", "menu"): ".menu-slot", ("select-pulldown", "option"): ".menu-slot > .menu",
       ("toggle", "toggle-input"): "", ("toggle", "track"): "", ("toggle", "knob"): ".track",
       ("view-expander", "header"): "", ("view-expander", "label"): ".header", ("view-expander", "chevron"): ".header",
       ("view-expander", "content"): "", ("view-expander", "content-inner"): ".content",
       ("view-tab", "highlighter"): "", ("view-tab", "label"): "",
       ("view-tabs", "header"): "", ("view-tabs", "divider"): "", ("view-tabs", "indicator"): ".header", ("view-tabs", "view-tab"): ".header"}


def own_parts(rules: str, ptype: str, findings: list) -> str:
    """The rules of a primitive with every 'somewhere below' written as the path to the part."""
    def classes(compound: str) -> list:
        flat, depth = "", 0
        for ch in compound:   # what stands inside :has() or :not() is a condition, not the element
            depth += ch == "("
            flat += ch if not depth else ""
            depth -= ch == ")"
        return [name.split("--")[0] for name in re.findall(r"\.([A-Za-z0-9_-]+)", flat)]   # a variant is its type

    def path(selector: str) -> str:
        pieces, depth, start = [], 0, 0   # compounds and the combinators between them
        for i, ch in enumerate(selector):
            depth += ch == "("
            depth -= ch == ")"
            if ch == " " and not depth:
                pieces.append(selector[start:i])
                start = i + 1
        pieces.append(selector[start:])
        out = [pieces[0]]
        for left, right in zip(pieces, pieces[1:]):
            if left not in ">+~" and right not in ">+~":
                between = next((OWN[(a, b)] for a in classes(left) for b in classes(right) if (a, b) in OWN), None)
                if between is None:
                    findings.append(f"{ptype}: the rule {selector!r} reaches every {right!r} below, not only its own part; "
                                    f"the compiler does not know where that part sits (OWN)")
                else:
                    out.append(f"> {between} >" if between else ">")
            out.append(right)
        return " ".join(out)

    def rewrite(m):
        head = m.group(1)
        if head.lstrip().startswith("@"):
            return m.group(0)
        lead = head[:len(head) - len(head.lstrip())]
        return lead + ",\n".join(path(" ".join(one.split())) for one in one_per_line(head.strip()).split(",\n")) + " {"

    return re.sub(r"((?:^|(?<=\n))[^{}\n/][^{}]*?) \{", rewrite, rules)


def gather(rules: str) -> str:
    """Blocks of one type that say the same are written once, under all their selectors.

    Each board of a state is told against its base, so three states that draw the same
    difference gave three equal blocks. A block may only move to its twin if no rule between
    the two could win or lose against it by its place alone: a rule decides by place only
    against one of the SAME weight that sets the same property. Rules inside @media stay
    where they are, and count as rules in between."""
    items, i, n = [], 0, len(rules)   # [kind, selector or text, body, {(weight, property)}]
    while i < n:
        if rules[i].isspace():
            i += 1
        elif rules.startswith("/*", i):
            j = rules.index("*/", i) + 2
            items.append(["comment", rules[i:j], "", set()])
            i = j
        else:
            j = rules.index("{", i)
            depth, k = 1, j + 1
            while depth:
                depth += (rules[k] == "{") - (rules[k] == "}")
                k += 1
            head, body = rules[i:j].strip(), rules[j + 1:k - 1]
            if head.startswith("@"):
                inner = set()
                if head.startswith("@media"):
                    for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", body):
                        inner |= {(specificity(one), touches(prop)) for one in one_per_line(sel.strip()).split(",\n")
                                  for prop in re.findall(r"([\w-]+)\s*:", decl)}
                items.append(["at", rules[i:k], "", inner])
            else:
                reach = {(specificity(one), touches(prop)) for one in head.split(",\n") for prop in re.findall(r"^\s*([\w-]+):", body, flags=re.M)}
                items.append(["rule", head, body, reach])
            i = k
    first = {}   # body -> index of the block that collects its twins
    for j, item in enumerate(items):
        if item[0] != "rule":
            continue
        i = first.get(item[2])
        if i is None:
            first[item[2]] = j
            continue
        between = set().union(*(other[3] for other in items[i + 1:j] if other[0] in ("rule", "at")))
        if not item[3] & between:        # the later block moves up to the first
            items[i][1] += ",\n" + item[1]
            items[i][3] |= item[3]
            item[0] = "gone"
        elif not items[i][3] & between:  # or the first moves down to the later one
            item[1] = items[i][1] + ",\n" + item[1]
            item[3] |= items[i][3]
            items[i][0] = "gone"
            first[item[2]] = j
        else:
            first[item[2]] = j
    items = [item for item in items if item[0] != "gone"]
    out = []
    for j, item in enumerate(items):
        if item[0] == "comment":
            if j + 1 == len(items) or items[j + 1][0] == "comment":
                continue   # every rule of this board went to a twin above
            out.append(("\n" if out else "") + item[1])
        else:
            out.append(item[1] if item[0] == "at" else f"{item[1]} {{{item[2]}}}")
    return "\n".join(out)


# what a frame shows when the designer took a fill, stroke or shadow AWAY in a variant or
# state: the base drew it, the variant does not, so the rule must undo it (a secondary
# trigger is outline only; without this the base's fill would stay)
# ... and a variant that hugs where its base has a drawn height says so the same way: the
# base's min-height would hold it up (the compact switch option, 17 px of text in a rule
# whose base says 40)
RESET = {"background": "none", "box-shadow": "none", "filter": "none", "outline": "0 solid transparent",
         "outline-offset": "0", "opacity": "1", "min-height": "auto",
         # the same for a drawn size: fixed in the base, hugging in the state (the gate's row
         # of buttons is 30 px high while it waits and as high as its buttons when it asks;
         # without this the 40 px buttons stood 5 px out of a row that stayed 30)
         "height": "auto", "width": "auto"}


ZERO = {"0", "0px", "var(--space-000)"}   # no room, however the board says it: empty, 0 or the zero token


def same(a, b) -> bool:
    return a == b or (a in ZERO and b in ZERO)


# What a browser does anyway, for the properties the compiler writes on a frame or a text of
# a component (a div or a span: no room, no corners, no shadow of its own). None of them is
# inherited, so nothing from outside reaches the element either. `outline: 0 solid
# transparent` draws nothing, like the initial `none`; flex-start is what `normal` means in
# a flex box.
INITIAL = {**{f"{kind}-{side}": ZERO for kind in ("margin", "padding") for side in ("top", "right", "bottom", "left")},
           **{f"border-{corner}-radius": ZERO for corner in ("top-left", "top-right", "bottom-right", "bottom-left")},
           "box-shadow": {"none"}, "outline": {"0 solid transparent"}, "min-height": {"auto"}, "width": {"auto"},
           "height": {"auto"}, "align-self": {"auto"}, "flex-direction": {"row"}, "justify-content": {"flex-start"},
           "overflow": {"visible"}, "text-overflow": {"clip"}, "-webkit-line-clamp": {"none"}, "opacity": {"1"}}


# How Penpot lays a layer out where CSS would do something else on its own: a size
# includes its padding, a layer may get narrower than what it holds, and nothing shrinks
# or grows unless it is drawn "fill". Said once, for every compiled type and all it holds
# (ground_rule), with no weight at all, so any rule wins against it; a part then only says
# where it differs. Not in here: `align-items: flex-start` (Penpot's start). The
# primitives with markup of their own count on the browser's stretch (the menu of a
# pulldown, the divider of an expander), so a frame keeps saying where its children sit.
GROUND = {"box-sizing": "border-box", "min-width": "0", "flex": "0 0 auto"}
INITIAL.update({prop: {value} for prop, value in GROUND.items()})


def ground_rule(types) -> str:
    scope = ", ".join(f".{css_class(t)}" for t in sorted(types))
    decl = "".join(f"\n  {k}: {v};" for k, v in GROUND.items())
    return (f"/* ground: what Penpot means by a layer, for every type of this file and all it holds */\n"
            f":where({scope}),\n:where({scope}) * {{{decl}\n}}")


PRIM_TYPES = set()   # the types of the prim/* page, once it is compiled: their rules are all in REACH
SAY_LESS = False     # set while the comp/* boards are compiled: by then every primitive's reach is known
REACH = []           # rules from outside: (their selector from the element upwards, the properties they set)
REACH_FIELD = set()  # the properties set on a bare textarea or input (a text of a component may be one)


def family(prop: str) -> str:
    """padding-left -> padding: a rule that sets one side or the shorthand reaches the property."""
    for name in ("padding", "margin", "outline", "overflow"):
        if prop == name or prop.startswith(name + "-"):
            return name
    return "radius" if prop.endswith("radius") else {"flex-flow": "flex-direction", "place-self": "align-self",
                                                     "place-content": "justify-content", "place-items": "align-items",
                                                     "flex-grow": "flex", "flex-shrink": "flex", "flex-basis": "flex"}.get(prop, prop)


def steps(selector: str) -> list:
    """A selector from its element upwards: [(compound, combinator to the one before it)]."""
    pieces, depth, start = [], 0, 0
    for i, ch in enumerate(selector):
        depth += ch == "("
        depth -= ch == ")"
        if ch == " " and not depth:
            pieces.append(selector[start:i])
            start = i + 1
    pieces.append(selector[start:])
    out, comb = [], None
    for piece in reversed([x for x in pieces if x]):
        if piece in ">+~":
            comb = piece
            continue
        if out:
            out[-1] = (out[-1][0], comb or " ")
        out.append((piece, None))
        comb = None
    return out


def fixed_classes(compound: str) -> set:
    """The classes of a compound that say WHICH element it is: its role or its type. A
    state, a tone or a text style may sit on any element, and what stands inside :has()
    or :not() is a condition."""
    flat, depth = "", 0
    for ch in compound:
        depth += ch == "("
        flat += ch if not depth else ""
        depth -= ch == ")"
    return {name.split("--")[0] for name in re.findall(r"\.([A-Za-z0-9_-]+)", flat)
            if not name.startswith(("is-", "tone-", "has-", "typo-")) and name not in ("on-page", "gradient")}


def reach_scan(text: str) -> None:
    """Note which rules of other stylesheets could reach into a component, and with what.
    A component addresses its parts by their path (`.vocab > .panel > .header`); a
    primitive addresses its own parts, base.css styles a textarea, and a screen or a lab
    has rules of its own. Where such a rule sets a property on a part, the component's
    line for it is not idle, even when it only says the default: it is what undoes the
    other rule."""
    for m in re.finditer(r"([^{}@;]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", text, flags=re.S)):
        props = {family(d.split(":")[0].strip()) for d in m.group(2).split(";") if ":" in d}
        if m.group(1).lstrip().startswith(":where("):
            continue   # the ground rule: it is what the lines left out fall back to
        for sel in one_per_line(" ".join(m.group(1).split())).split(",\n"):
            chain = steps(sel)
            if not chain:
                continue
            if "." not in chain[0][0]:
                if re.match(r"(textarea|input)\b", chain[0][0]):
                    REACH_FIELD.update(props)
                continue
            REACH.append((chain, props))


def reaches(chain: list, path: list) -> bool:
    """Could this rule match the part at the end of `path` (the classes of the component's
    root and of every layer down to the part)? Each step of the rule is held against the
    layer it would have to be. A step that names another role or type than the layer has
    cannot match; whatever cannot be told from here (above the component's root, a
    'somewhere below', a sibling) counts as a match."""
    at = len(path) - 1
    for compound, comb in chain:
        if at < 0:
            return True   # above the root: the component may stand anywhere
        fixed = fixed_classes(compound)
        if fixed and path[at] is not None and not fixed & path[at]:
            return False
        if comb != ">":
            return True   # the end of the rule, or a step that is not parent and child
        at -= 1
    return True


def said(decl: dict, changing: set, selector: str, kind: str) -> dict:
    """A base rule without the lines that say what the browser does anyway. A line stays
    when a state or a variant of the same part changes that property (the base value is
    then what the part comes back to, and where a transition starts), and when a rule
    from outside could set that property on this part (see reach_scan, reaches)."""
    reached = reached_at(selector, kind)
    return {k: v for k, v in decl.items() if k in changing or family(k) in reached or v not in INITIAL.get(k, ())}


def reached_at(selector: str, kind: str) -> set:
    """The properties (by family) that rules from outside could set on the part at `selector`."""
    # a step without a class (the body a screen is scoped to) may carry any class
    path = [fixed_classes(compound) if compound.startswith(".") else None for compound in re.split(r"\s*>\s*", selector)]
    reached = set(REACH_FIELD) if kind == "text" else set()
    for chain, props in REACH:
        if not props <= reached and reaches(chain, path):
            reached |= props
    return reached


def diff(state: dict, base: dict) -> dict:
    out = {k: v for k, v in state.items() if not k.startswith("@") and not same(base.get(k), v)
           # a margin of zero where the base has none says nothing: an empty field and the
           # zero token are the same statement in Penpot, so they are the same here
           and not (k.startswith("margin-") and v in ZERO and k not in base)}
    out.update({k: v for k, v in RESET.items() if k in base and k not in state})
    # ... and a margin the base has and the state does not: an empty field is zero, so the
    # state takes the margin away. Left unsaid, the state kept its base's margin, which no
    # board shows. A part the state hides has no room to give back
    if state.get("display") != "none":
        out.update({k: "0" for k in base if k.startswith("margin-") and k not in state and base[k] not in ZERO})
    return out


def hover_media(rule: str) -> str:
    """Hover rules only for devices that can hover; a tablet never gets a sticky hover."""
    return f"@media (hover: hover) {{\n{rule}\n}}" if rule else ""


# {type: {aspect}}: every motion.<type>.<aspect> this run looked for, whether the token
# exists or not. The board `tok / motion` shows the ones without a token as free
# places - a designer cannot guess which names the compiler would listen to.
MOTION_ASKED = {}


def curve_of(lookup: dict, name: str) -> str | None:
    """The curve a token like curve.trigger.scale names, or None: its value is a reference
    into a curve group, `{curve.<curve>.x1}` (any of the four numbers will do)."""
    raw = str((lookup.get(name) or {}).get("$value", ""))
    parts = raw[1:-1].split(".") if raw.startswith("{") and raw.endswith("}") else []
    if len(parts) == 3 and parts[0] == "curve" and all(f"curve.{parts[1]}.{k}" in lookup for k in ("x1", "y1", "x2", "y2")):
        return parts[1]
    return None


def transition(ptype: str, lookup: dict, aspects: list[str]) -> str | None:
    parts = []
    for aspect in aspects:
        MOTION_ASKED.setdefault(ptype, set()).add(aspect)
        name = f"motion.{ptype}.{aspect}"
        if name in lookup:
            # how long comes first; a wait is only ever the wait of a change that has a
            # duration, so delay.<type>.<aspect> without its motion token does nothing
            # ... then how it moves: curve.<type>.<aspect> points to one number of a curve
            # ({curve.spring.x1}) because a token cannot point to a group; it means the
            # whole curve, --curve-spring (tokens-to-css.py builds that from the four)
            bend = curve_of(lookup, f"curve.{ptype}.{aspect}")
            wait = f"delay.{ptype}.{aspect}"
            tail = (f" var(--curve-{bend})" if bend else "") + (f" {var(wait)}" if wait in lookup else "")
            parts += [f"{p} {var(name)}{tail}" for p in MOTION[aspect]]
    return ", ".join(parts) if parts else None


# --- reading a frame as CSS ------------------------------------------------

class Reader:
    def __init__(self, objs: dict, kids: dict, findings: list):
        self.objs, self.kids, self.findings = objs, kids, findings
        self.samples = {}     # (type, variant, state) -> [(tag, frame)]: content samples of a state
        self.commands = {}    # (type, variant, state) -> [(vocabulary, face, frame)]: the faces of commands (COMMAND)
        self.all = objs       # every object of the file, for shape-ref lookups across pages (set by main)
        self.stages = []      # frames of another family on this board (`list.default` on comp/setting-row)
        self.staged = set()   # types whose frames sit inside another frame: the container shows them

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

    def find_far(self, frame: dict, pred) -> dict | None:
        """find() for a frame that may stand on another page: a copy's main. children()
        knows only the page being read, so find() came back empty for such a main."""
        for key in frame.get("shapes") or []:
            child = self.all.get(key)
            if child is None:
                continue
            found = child if pred(child) else self.find_far(child, pred)
            if found:
                return found
        return None

    def part(self, frame: dict, role: str) -> dict | None:
        """The part of this name: the frame's own child before one further down.

        Its own first, because a placed component brings parts of the same names along: the
        header of an expander holds its `label` and, beside it, a trigger whose one text is
        a `label` too. Read depth-first in drawing order, the trigger's came first and the
        expander was headed "new" instead of "Sessions" (2026-12-20)."""
        kids = self.children(frame)
        for child in kids:
            if child.get("name") == role:
                return child
        for child in kids:
            if child["type"] == "frame":
                found = self.part(child, role)
                if found:
                    return found
        return None

    def glows_inside(self, frame: dict) -> bool:
        """Does something inside this type of component glow, in any of its variants and states
        (the lit key of a switch, the fill of a slider)? Asked of the type, not of the frame:
        its states must say their outline in one way, or a change between them jumps."""
        if not hasattr(self, "_glowing"):
            self._glowing = set()
            for shape in self.all.values():
                if not any(not s.get("hidden") for s in shape.get("shadow") or []):
                    continue
                up = self.all.get(shape.get("parentId"))
                while up and up["id"] != up.get("parentId"):
                    if up.get("mainInstance"):
                        self._glowing.add(typename(up.get("name", "")).split(".")[0])
                        break
                    up = self.all.get(up.get("parentId"))
        while frame and frame["id"] != frame.get("parentId"):
            if frame.get("mainInstance") or frame.get("componentId"):
                return typename(frame.get("name", "")).split(".")[0] in self._glowing
            frame = self.all.get(frame.get("parentId"))
        return False

    def opacity(self, shape: dict, label: str) -> dict:
        """Layer opacity as CSS: an alpha.* token is the sanctioned way; a literal
        slider value is emitted so the look is right, and reported."""
        tok = shape.get("appliedTokens") or {}
        if tok.get("opacity"):
            return {"opacity": var(tok["opacity"])}
        if shape.get("opacity") not in (None, 1, 1.0):
            self.findings.append(f"{label}: layer opacity {shape['opacity']:g} without an alpha.* token")
            return {"opacity": f"{shape['opacity']:g}"}
        return {}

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

        fills = frame.get("fills") or []
        if fills and fills[0].get("fillColorGradient") and not tok.get("fill"):
            css["background"] = gradient_css(fills[0], getattr(self, "lookup", {}), label, self.findings)
        else:
            put("background", tok.get("fill"), color_of(fills), "fill")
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
            if align == "outer" and color != "transparent" and self.glows_inside(frame):
                # Penpot paints an outer stroke behind what the frame holds, the browser paints an
                # outline over it: the line of the switch cut through the glow of its lit key
                # (user 2026-12-28). As a ring of the box it lies behind, and takes no room either.
                ring = f"0 0 0 {width} {color}"
                css["box-shadow"] = ring if css["box-shadow"] == "none" else f"{ring}, {css['box-shadow']}"
                css["outline"] = "0 solid transparent"
                del css["outline-offset"]
        else:
            css["outline"] = "0 solid transparent"
        css.update(self.opacity(frame, label))
        # A leaf that is nothing but a fill (a divider) carries its opacity in the colour.
        # `opacity` makes a stacking context, and the browser paints that ABOVE the parent's
        # outline, while Penpot paints an inner stroke above the children: the vocab's faint
        # dividers ran across the panel's contour (user 2026-11-13, proven by counter-test
        # 2026-11-18). The look of the leaf itself is the same either way. A scaled or
        # glowing child at the edge still paints over the contour - the full answer is the
        # inner stroke as a layer of its own (notizen: compiler review).
        if (css.get("opacity") and css.get("background") and "gradient" not in css["background"] and not self.children(frame)
                and css["outline"] == "0 solid transparent" and css["box-shadow"] == "none"):
            css["background"] = f"color-mix(in srgb, {css['background']} calc({css.pop('opacity')} * 100%), transparent)"
        if sized:  # fixed-size parts (a toggle track) keep their drawn size; sizes are geometry, not tokens
            css["width"] = f"{round(frame['width'])}px"
            css["height"] = f"{round(frame['height'])}px"
        elif frame.get("layoutItemVSizing") != "auto" and frame.get("height"):
            # A frame that hugs is as high as what it holds; its drawn height is only what
            # Penpot measured the last time, and that moves without anyone drawing (a
            # one-line text of 16 px at 1.5 is stored as 25 px, not 24, once Penpot builds
            # it again, and every hugging frame around it follows). The browser lays the
            # content out itself, so no number is written for it.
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
        elif SAY_FONTS:
            font = leaf(shape)
            family = font.get("fontFamily") or "Geist"
            css.update({"font-family": f"'{family}', {'monospace' if 'Mono' in family else 'sans-serif'}", "font-size": f"{font.get('fontSize')}px",
                        "font-weight": str(font.get("fontWeight") or 400), "line-height": str(font.get("lineHeight") or 1.3)})
            self.findings.append(f"{label}: {family} {font.get('fontSize')}px {font.get('fontWeight')} without a typo.* token")
        deco = leaf(shape).get("textDecoration")
        if tok.get("textDecoration"):
            css["text-decoration"] = var(tok["textDecoration"])
        elif deco and deco != "none":
            css["text-decoration"] = deco
            self.findings.append(f"{label}: text decoration {deco} without a decoration.* token")
        css.update(self.opacity(shape, label))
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

TONED = {"trigger", "select-switch", "select-switch-option"}   # the types whose emitters read a variant's last hue as a tone


def hues(lookup: dict) -> set[str]:
    """The palette's hue names (color.<hue>.<step>): a variant's last segment that is a
    hue is a tone, not an anatomy."""
    return {k.split(".")[1] for k in lookup if k.startswith("color.") and k.count(".") == 2}


def emit_trigger(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A trigger is a <button>: the state frame is the button, its text the label, an
    ico/* instance inside it the mark. Each of the three is optional per variant: a
    text button, an icon button (`trigger.default.icon`, `.iconbox`), or both with a
    gap token between them. A copy hides the icon layer when it needs none.

    Tones: a variant whose last segment is a palette hue (`trigger.default.iconbox.green`,
    `trigger.default.green`) is a tone of the variant before it, not a variant of its
    own. It compiles to `.tone-green` as a diff against that variant's same state and
    inherits every other state; the designer draws one default frame per colour. The
    meaning (green = local, pink = costs money) is the application's, like the badges."""
    css, stills = [], []
    styles, tones = {}, {}
    hue_names = hues(lookup)
    for variant, states in variants.items():
        base_variant, tone = variant, ""
        if variant and variant.rsplit(".", 1)[-1] in hue_names:
            base_variant, _, tone = variant.rpartition(".")
            tones.setdefault(base_variant, []).append(tone)
        for state, frame in states.items():
            s = rd.box(frame, frame["name"])
            texts = [c for c in rd.children(frame) if c["type"] == "text"]
            if texts:
                s.update(rd.text(texts[0], frame["name"]))
            mark = mark_of(rd, frame, frame["name"])
            if mark:
                s["@mark"] = mark
                if texts:   # icon beside a label: the gap is the frame's own
                    s.update({k: v for k, v in frame_layout(rd, frame, frame["name"]).items() if k.endswith("-gap")})
                elif frame.get("layoutItemHSizing") != "auto":
                    # an icon-only button does not hug a label: its drawn width is the button
                    tok = frame.get("appliedTokens") or {}
                    s["width"] = var(tok["width"]) if tok.get("width") else f"{round(frame['width'])}px"
                    ico = rd.find(frame, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/"))
                    if ico and round(ico["width"]) == round(frame["width"]):   # a bare icon: the button is its mark
                        s["width"] = f"var(--mark-size, {s['width']})"
                        if "min-height" in s and round(ico["height"]) == round(frame["height"]):
                            s["min-height"] = f"var(--mark-size, {s['min-height']})"
            styles[(variant, state)] = s

    def mark_decl(st: dict) -> dict:
        m = st.get("@mark")
        if not m:
            return {}
        out = {k: v for k, v in m.items() if not k.startswith("@")}
        for k in ("width", "height"):   # a copy in a component may set --mark-size (see read_tree)
            if k in out:
                out[k] = f"var(--mark-size, {out[k]})"
        # a copy may turn the mark (the collapse chevron pointing the other way once the
        # sidebar is folded): the placement rule sets --mark-turn, 0 when nobody does.
        # Stated on every mark rule so the state diffs cancel it out; motion.trigger.mark
        # is how long the turn takes
        out["transform"] = "rotate(var(--mark-turn, 0deg))"
        return out

    def state_rules(cls: str, decl: dict, mdecl: dict, state: str):
        """The rules of one state: the button and, when it differs, its mark."""
        out = []
        for sel_suffix, d in ((" > .ico", mdecl), ("", decl)):
            if not d:
                continue
            if state == "hover":
                out.append(block(f"{cls}.is-hover{sel_suffix}", d))
                out.append(hover_media(block(f"{cls}:hover:where(:not(.is-settled)):where(:not(:disabled)){sel_suffix}", d)))
                continue
            pseudo = {"active": ":active", "focus": ":focus-visible", "disabled": ":disabled"}.get(state)
            sel = f"{cls}.is-{state}{sel_suffix}" + (f", {cls}{pseudo}{sel_suffix}" if pseudo else "")
            out.append(block(sel, d))
        return out

    base = styles.get(("", "default"), {})
    mark_transition = transition(ptype, lookup, ["color", "mark"])
    for variant in variants:
        if variant in {f"{b}.{t}" if b else t for b, ts in tones.items() for t in ts}:
            continue   # tones come after every state rule, so they win in every state
        cls = f".{ptype}" + (f"--{variant}" if variant else "")
        default = styles.get((variant, "default"), {})
        decl = dict(default) if not variant else diff(default, base)
        if not variant:
            t = transition(ptype, lookup, ["color", "background", "outline", "shadow", "radius", "scale"])
            if t:
                decl["transition"] = t
        css.append(block(cls, decl))
        mdecl = diff(mark_decl(default), mark_decl(base)) if variant else mark_decl(default)
        if mdecl:
            mdecl = {"fill": "currentColor", "display": "block", "flex": "none", **mdecl}
            if mark_transition:
                mdecl["transition"] = mark_transition
            css.append(block(f"{cls} > .ico", mdecl))
        for state in STATES[1:]:
            scale = scale_of(ptype, state, lookup, variant)
            st = styles.get((variant, state))
            if st is None and not scale:
                continue
            d = {**diff(st or default, default), **scale}
            md = diff(mark_decl(st or default), mark_decl(default))
            if variant and st is not None and ("", state) in styles:
                # the type's state rule (`.trigger:active`) has the specificity of the variant's
                # base rule (`.trigger--secondary`) and comes later, so what the type's state
                # changes shadows the variant's base: the secondary trigger lost its outline
                # while pressed (trigger.active sets stroke.null). The variant's state restates
                # every property the type's state touches where its own drawn value differs
                ts = styles[("", state)]
                d = {**{k: st[k] for k in diff(ts, base) if k in st and st[k] != ts.get(k)}, **d}
                mts, mst = mark_decl(ts), mark_decl(st)
                md = {**{k: mst[k] for k in diff(mts, mark_decl(base)) if k in mst and mst[k] != mts.get(k)}, **md}
            css.extend(state_rules(cls, d, md, state))
    for base_variant, tone_list in tones.items():
        vcls = f".{ptype}" + (f"--{base_variant}" if base_variant else "")
        against_default = styles.get((base_variant, "default"), base)
        for tone in tone_list:
            key = f"{base_variant}.{tone}" if base_variant else tone
            tcls = f"{vcls}.tone-{tone}"
            tdefault = styles.get((key, "default"))
            if tdefault is None:
                rd.findings.append(f"{ptype}: tone {key!r} has no default frame; its states have nothing to differ from")
                continue
            css.append(block(tcls, diff(tdefault, against_default)))
            css.append(block(f"{tcls} > .ico", diff(mark_decl(tdefault), mark_decl(against_default))))
            for state in STATES[1:]:
                st = styles.get((key, state))
                if st is None:
                    continue   # not drawn: the tone's default holds, the variant's state rule adds the rest
                css.extend(state_rules(tcls, diff(st, tdefault), diff(mark_decl(st), mark_decl(tdefault)), state))

    def button(variant: str, label: str | None, icon: str | None, *, state: str = "default", disabled: bool = False) -> str:
        base_variant, tone = variant, ""
        if variant and variant.rsplit(".", 1)[-1] in hue_names:
            base_variant, _, tone = variant.rpartition(".")
        st = styles.get((variant, "default")) or styles.get((base_variant, "default")) or base
        typo = st.get("@typo") or next((x.get("@typo") for x in styles.values() if x.get("@typo")), None)
        cls = ptype + (f" {ptype}--{base_variant}" if base_variant else "") + (f" tone-{tone}" if tone else "")
        cls += f" {typo.replace('.', '-')}" if typo and label else ""
        cls += f" is-{state}" if state not in ("default", "disabled") else ""
        svg = f"<svg class=\"ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg>" if icon else ""
        text = html.escape(label) if label else ""
        aria = f" aria-label=\"{html.escape(icon or ptype)}\"" if icon and not label else ""
        return f"<button type=\"button\" class=\"prim-reset {cls}\"{aria}{' disabled' if disabled else ''}>{svg}{text}</button>"

    def own_text(variant: str) -> str | None:
        return next((styles[(variant, st)].get("@label") for st in STATES if (variant, st) in styles and styles[(variant, st)].get("@label")), None)

    def own_icon(variant: str) -> str | None:
        return next((styles[(variant, st)]["@mark"]["@icon"] for st in STATES if (variant, st) in styles and styles[(variant, st)].get("@mark")), None)

    # stills: only live elements, the states themselves live in Penpot and show up here when used;
    # a tone stands right after the variant it colours, not in the alphabet between the variants
    tone_keys = {f"{b}.{t}" if b else t for b, ts in tones.items() for t in ts}
    order = []
    for variant in variants:
        if variant in tone_keys:
            continue
        order.append(variant)
        order.extend(f"{variant}.{t}" if variant else t for t in tones.get(variant, []))
    for variant in order:
        label, icon = own_text(variant), own_icon(variant)
        if not label and not icon:
            label = ptype
        live = (f"<div class=\"cell\">{button(variant, label, icon)}<span class=\"cap typo-meta\">hover, press, Tab</span></div>"
                f"<div class=\"cell\">{button(variant, label, icon, disabled=True)}<span class=\"cap typo-meta\">disabled</span></div>")
        title = variant or "base"
        if variant in tone_keys:
            b, _, t = variant.rpartition(".") if "." in variant else ("", "", variant)
            title = f"{b or 'base'} · tone {t}"
        stills.append((title, live))

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A trigger placed in a component: the real button with the copy's own label and
        icon (a copy may swap the icon or hide the icon layer)."""
        label = instance_text(rd_, shape) if shape else None
        ico = rd_.find(shape, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/")) if shape and rd_ else None
        icon = norm(ico["name"])[4:] if ico else (None if shape and rd_ else own_icon(variant))
        if not label and not icon:
            label = own_text(variant) or ptype
        return button(variant, label, icon, state=state, disabled=state == "disabled")
    INSTANCE_MARKUP[ptype] = as_instance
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
                # the state frame itself: its opacity token fades the whole toggle in that state
                "root": {**rd.opacity(frame, frame["name"]), **scale_of(ptype, state, lookup),
                         **({"cursor": "not-allowed"} if state == "disabled" else {})},
            }
    if ("off", "default") not in parts:
        rd.findings.append(f"{ptype}: no toggle.default.off frame; nothing compiled")
        return "", []
    base = parts[("off", "default")]
    root = f".{ptype}"
    inp = f"{root}-input"
    root_decl = {"display": "inline-flex", "align-items": "center", "cursor": "pointer", "position": "relative"}
    t = transition(ptype, lookup, ["scale"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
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
    if base["label"]:   # a bare switch (no label drawn) gets no label rule and no colour motion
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
        # the root (the <label>) in that state: the input's state read upwards with :has()
        root_real = {"default": f"{root}:has({inp}{checked})",
                     "hover": f"{root}:hover:where(:not(.is-settled)):has({inp}:where(:not(:disabled)){checked})",
                     "focus": f"{root}:has({inp}:focus-visible{checked})", "disabled": f"{root}:has({inp}:disabled{checked})",
                     "active": f"{root}:active:has({inp}{checked})", "busy": None}[state]
        out["root"] = ([root_real] if root_real else [], f"{root}" + (f".is-{state}" if state != "default" else "") + f":has({inp}{checked})")
        return out

    for variant in ("off", "on"):
        for state in STATES:
            if (variant, state) == ("off", "default") or (variant, state) not in parts:
                continue
            sels = selectors(variant, state)
            # a state restates what differs from ITS variant's default (on.hover vs on.default)
            against = parts.get((variant, "default"), base) if state != "default" else base
            for part in ("track", "knob", "label", "root"):
                d = diff(parts[(variant, state)][part], against.get(part, {}))
                real, forced = sels[part]
                if state == "hover":  # forced still outside, real hover behind the media guard
                    css.append(block(forced, d))
                    css.append(hover_media(block(", ".join(real), d)))
                else:
                    css.append(block(", ".join(real + [forced]), d))
    # stills + live
    typo = next((p["label"].get("@typo") for p in parts.values() if p["label"].get("@typo")), None)
    tcls = f" {typo.replace('.', '-')}" if typo else ""
    # no label part drawn = a bare switch (the row around it carries the text)
    has_label = any(p["label"] for p in parts.values())
    text = html.escape(next((p["label"].get("@label") for p in parts.values() if p["label"].get("@label")), "Toggle"))

    def markup(variant, state="default", live=False):
        force = f" is-{state}" if state != "default" and not live else ""
        attrs = (" checked" if variant == "on" else "") + (" disabled" if state == "disabled" else "")
        tab = "" if live else " tabindex=\"-1\""
        return (f"<label class=\"{ptype}{force}\"><input type=\"checkbox\" class=\"{ptype}-input\"{attrs}{tab}>"
                f"<span class=\"track\"><span class=\"knob\"></span></span>"
                + (f"<span class=\"label{tcls}\">{text}</span>" if has_label else "") + "</label>")
    INSTANCE_MARKUP[ptype] = lambda variant, state="default", shape=None, rd_=None: markup(variant or "off", state, live=True)

    live = (f"<div class=\"cell\">{markup('off', live=True)}<span class=\"cap typo-meta\">click, hover, Tab + Space</span></div>"
            f"<div class=\"cell\">{markup('off', 'disabled', live=True)}<span class=\"cap typo-meta\">disabled off</span></div>"
            f"<div class=\"cell\">{markup('on', 'disabled', live=True)}<span class=\"cap typo-meta\">disabled on</span></div>")
    stills.append(("", live))
    return "\n".join(c for c in css if c), stills


def emit_select_pulldown(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict):
    """A pulldown is <div.select-pulldown><button.field><span.value/><svg.chevron/></button><ul.menu><li.option/>…</ul></div>.
    Field states come from select-pulldown.<state>, option rows from select-pulldown-option.<state>
    on the same board. The drawn `open` frame is one box (field + list); in code the menu is a
    second box glued under the field with the same fill and stroke.
    A variant (select-pulldown.<state>.compact, with its own option rows or the base's) is the
    same build under its own class: its base rules are stated in full, its state rules are the
    diff against its own default plus whatever the type's state rule would otherwise leak in
    (the base hover sets a background; the compact hover must say its own)."""
    if "default" not in variants.get("", {}):
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    css, stills, markups = [], [], {}
    base_rules = {}
    for variant in sorted(variants, key=lambda v: (v != "", v)):
        states = variants[variant]
        if "default" not in states:
            rd.findings.append(f"{ptype}: variant {variant!r} needs a {ptype}.default.{variant} frame")
            continue
        opt_states = siblings.get(f"{ptype}-option", {}).get(variant) or siblings.get(f"{ptype}-option", {}).get("", {})
        rules, markup, live = _pulldown_rules(ptype, variant, states, opt_states, rd, lookup)
        markups[variant] = markup
        stills.append((variant, live))
        if not variant:
            base_rules = {k: (d, full) for k, _, d, full, _ in rules}
            css.extend(hover_media(block(sel, d)) if h else block(sel, d) for _, sel, d, full, h in rules if d)
            continue
        for key, sel, d, full, h in rules:
            if key.split(":")[0] in ("root", "field", "value", "chevron", "menu", "menu-slot", "option") and ":" not in key:
                decl = dict(full)   # a variant's base rule: stated in full, it sits on the type's rule
                for prop, off in RESET.items():   # what the type draws and the variant does not (a fill) is switched off
                    if prop in base_rules.get(key, ({}, {}))[1] and prop not in decl:
                        decl[prop] = off
            else:
                decl = dict(d)
                leak = base_rules.get(key, ({}, {}))[0]
                for prop in leak:   # the type's state rule reaches the variant too: say our own value
                    if prop not in decl and prop in full:
                        decl[prop] = full[prop]
            if decl:
                css.append(hover_media(block(sel, decl)) if h else block(sel, decl))

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A pulldown placed in a component: the real field with its menu; the copy's own
        value text replaces the placeholder."""
        return markups.get(variant or "", markups[""])(state == "disabled", instance_text(rd_, shape, "value") if shape else None)
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), stills


def _pulldown_rules(ptype: str, variant: str, states: dict, opt_states: dict, rd: Reader, lookup: dict):
    """The rules of one pulldown build (the base or a variant) as (key, selector, diff, full, is_hover),
    its markup(disabled, value) and the gallery cell. `key` names the rule so a variant can be
    matched against the base; `full` is the whole declaration, `diff` what the rule emits."""
    rules = []
    root = f".{ptype}" + (f"--{variant}" if variant else "")

    def rule(key, sel, decl, full=None, hover=False):
        rules.append((key, sel, decl, full if full is not None else decl, hover))

    def field_parts(frame):
        box = rd.box(frame, frame["name"])
        # the field's own row: anything that is not an option row (the open frame holds both)
        def own(c):
            return not c.get("name", "").startswith(f"{ptype}-option")
        chevron = rd.find(frame, lambda c: own(c) and c.get("name", "").startswith("ico/"))
        value = rd.find(frame, lambda c: own(c) and c["type"] == "text" and not c.get("name", "").startswith(f"{ptype}-option")
                        and not (rd.objs.get(c["parentId"], {}).get("name", "").startswith(f"{ptype}-option")))
        ch = {}
        if chevron:
            t = chevron.get("appliedTokens") or {}
            ch["width"] = var(t["width"]) if t.get("width") else f"{round(chevron['width'])}px"
            ch["height"] = var(t["height"]) if t.get("height") else ch["width"]   # square; the lock keeps it so
            ch["@icon"] = chevron["name"][4:]
            ch["@rotation"] = float(chevron.get("rotation") or 0)  # Penpot and CSS both turn clockwise
            # The arrow's colour is the fill token of its drawn shape, as an expander's is.
            # Left out, the arrow took the text colour of whatever holds the pulldown - and
            # stood black on black in the feedback form, where nothing above sets one
            # (2026-12-19).
            shape = rd.find(chevron, lambda c: c["type"] in ("path", "circle", "bool", "rect") and color_of(c.get("fills") or []))
            if ((shape or {}).get("appliedTokens") or {}).get("fill"):
                ch["color"] = var(shape["appliedTokens"]["fill"])
            if value and chevron["x"] < value["x"]:
                ch["order"] = "-1"   # drawn before the value (the compact pulldown: the arrow does not jump with the word)
            if chevron.get("id") not in PIXEL_GRID and (not t.get("width") or not (t.get("height") or chevron.get("proportionLock"))):
                rd.findings.append(f"{frame['name']}: chevron size needs an icon.* token on the width (and the proportion lock or a height token)")
        # the gap between value and chevron is the row's own
        gap = (frame.get("layoutGap") or {}).get("columnGap")
        tok = frame.get("appliedTokens") or {}
        if tok.get("columnGap"):
            box["gap"] = var(tok["columnGap"])
        elif gap:
            box["gap"] = f"{round(gap)}px"
        return box, (rd.text(value, f"{frame['name']}/value") if value else {}), ch

    parts = {st: field_parts(fr) for st, fr in states.items()}
    base_box, base_val, base_ch = parts["default"]
    # The field is as wide as the pulldown, whatever that is. The drawn width is the least a
    # pulldown takes ON ITS OWN, so it sits on the root: a place that lets the pulldown fill
    # says `min-width: 0` to the root, and the field must follow. On the field the minimum
    # held against the place - three pulldowns in a form's row of 610 px stayed 216 px each
    # and lay over one another, unseen while field and form had the same colour.
    base_box = {**base_box, "min-width": "0", "display": "flex",
                "align-items": "center", "width": "100%", "text-align": "left", "box-sizing": "border-box"}
    t = transition(ptype, lookup, ["color", "background", "outline", "shadow"])
    if t:
        base_box["transition"] = t
    root_decl = {"position": "relative", "display": "inline-flex", "flex-direction": "column", "vertical-align": "top",
                 "min-width": f"{round(states['default']['width'])}px"}
    t = transition(ptype, lookup, ["scale"])
    if t:
        root_decl["transition"] = t
    rule("root", root, root_decl)
    rule("field", f"{root} .field", base_box)
    # a place may give the pulldown a fixed width; then the value truncates, the list stays full
    rule("value", f"{root} .value", {"flex": "1", "min-width": "0", "overflow": "hidden",
                                      "text-overflow": "ellipsis", "white-space": "nowrap", **base_val})
    ch_decl = {"flex": "none", **{k: v for k, v in base_ch.items() if not k.startswith("@")}}
    t = transition(ptype, lookup, ["chevron"])
    if t:
        ch_decl["transition"] = t
    # chevron direction: the designer rotates the instance per state; the open
    # angle is taken the short way round from the closed one so the turn never spins
    r0 = base_ch.get("@rotation", 0.0)
    if r0:
        ch_decl["transform"] = f"rotate({r0:g}deg)"
    rule("chevron", f"{root} .chevron", ch_decl)
    if "open" in parts and parts["open"][2]:
        r1 = parts["open"][2].get("@rotation", 0.0)
        r1 = min((r1 + k * 360 for k in (-1, 0, 1)), key=lambda r: abs(r - r0))
        if r1 != r0:
            rule("chevron:open", f"{root}.is-open .chevron", {"transform": f"rotate({r1:g}deg)"})
        elif parts["open"][2].get("@icon") != base_ch.get("@icon"):
            rd.findings.append(f"{ptype}: open uses another icon than default; rotate the instance instead, the code turns one icon")
    sel = {"hover": (f"{root}:hover:where(:not(.is-settled)) .field:where(:not(:disabled))", True),
           "focus": (f"{root} .field:focus-visible", False), "disabled": (f"{root} .field:disabled", False),
           "filled": (f"{root}.is-filled .field", False), "open": (f"{root}.is-open .field", False)}
    for state, (selector, is_hover) in sel.items():
        if state not in parts:
            continue
        box, val, ch = parts[state]
        full_box = {**parts["default"][0], **box}
        d = diff(box, parts["default"][0])
        d.pop("min-height", None)
        if state == "open":  # the open frame is the whole list box; only fill/stroke/radius belong to the field
            d = {k: v for k, v in d.items() if k.startswith(("background", "outline", "border-"))}
            d["border-bottom-left-radius"] = "0"
            d["border-bottom-right-radius"] = "0"
        rdecl = {**({"opacity": d.pop("opacity")} if "opacity" in d else {}), **scale_of(ptype, state, lookup)}
        if rdecl:  # opacity and scale belong to the whole pulldown, not just the field
            root_sel = {"hover": f"{root}:hover:where(:not(.is-settled)):has(.field:where(:not(:disabled)))",
                        "focus": f"{root}:has(.field:focus-visible)", "disabled": f"{root}:has(.field:disabled), {root}.is-disabled",
                        "filled": f"{root}.is-filled", "open": f"{root}.is-open"}[state]
            rule(f"root:{state}", root_sel, rdecl, rdecl, is_hover)
        rule(f"field:{state}", selector, d, {**full_box, **d}, is_hover)
        vd = diff(val, base_val)
        rule(f"value:{state}", selector + " .value", vd, {**base_val, **val}, is_hover)  # the value sits inside the field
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
        # the drawn list is a column with a row gap: the options keep that gap in code. The field
        # row is a row of the same column, so the room between it and the first option is the
        # frame's gap minus what the field's own bottom padding already gives.
        otok = open_frame.get("appliedTokens") or {}
        gap_px = round((open_frame.get("layoutGap") or {}).get("rowGap", 0) or 0)
        if (open_frame.get("layoutFlexDir") or "").startswith("column") and (otok.get("rowGap") or gap_px):
            gap = var(otok["rowGap"]) if otok.get("rowGap") else f"{gap_px}px"
            if not otok.get("rowGap"):
                rd.findings.append(f"{open_frame['name']}: row-gap {gap_px}px without a space.* token")
            mbox.update({"display": "flex", "flex-direction": "column", "row-gap": gap})
            below = parts["default"][0].get("padding-bottom", "0")
            mbox["padding-top"] = "0" if below == gap else gap if below == "0" else f"max(0px, calc({gap} - {below}))"
        # the rows may sit in a hull (a group with a margin) inside the open frame: that margin
        # indents the list, and the menu's padding takes it in code (the compact list stands
        # flush with the title text, to the right of the chevron)
        row = rd.find(open_frame, lambda c: c.get("name", "").startswith(f"{ptype}-option"))
        hull = rd.objs.get(row["parentId"]) if row else None
        while hull and hull["id"] != open_frame["id"]:
            htok = hull.get("appliedTokens") or {}
            hm = hull.get("layoutItemMargin") or {}
            for key, side in MARGINS.items():
                value = round(hm.get(key, 0) or 0)
                if not (htok.get(key) or value):
                    continue
                add = var(htok[key]) if htok.get(key) else f"{value}px"
                if not htok.get(key):
                    rd.findings.append(f"{open_frame['name']}/{hull['name']}: margin-{side} {value}px without a space.* token")
                have = mbox.get(f"padding-{side}", "0")
                mbox[f"padding-{side}"] = add if have in ("0", "0px") else f"calc({have} + {add})"
            hull = rd.objs.get(hull.get("parentId"))
        mbox.update({"position": "relative", "min-width": "100%", "width": "max-content", "margin": "0",
                     "list-style": "none", "z-index": "10", "box-sizing": "border-box",
                     "border-top-left-radius": "0", "border-top-right-radius": "0"})
        stroke = mbox.get("outline", "").split(" ")[0]
        if stroke and stroke != "0":
            mbox["margin-top"] = f"calc(-1 * {stroke})"  # one continuous stroke around field + menu
        rule("menu", f"{root} .menu", mbox)
        # closed: zero height but still in flow, so its width sizes the whole pulldown
        # (like a native select). open: the same zero-height box overflows below.
        rule("menu-slot", f"{root} .menu-slot", {"height": "0", "overflow": "hidden", "visibility": "hidden"})
        rule("menu-slot:open", f"{root}.is-open .menu-slot", {"overflow": "visible", "visibility": "visible"})
    # options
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
        rule("option", f"{root} .option", obase)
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
            rule(f"option:{state}", selector, d, {**obase_box, **obase_txt, **b, **tx, **d})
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
    for i, lab in enumerate(labels):  # drawn rows often repeat one label; number them so the demo reads
        seen[lab] = seen.get(lab, 0) + 1
        if seen[lab] > 1:
            labels[i] = f"{lab} {seen[lab]}"
    placeholder = html.escape(base_val.get("@label", "Select"))
    icon = base_ch.get("@icon", "chevron-down")
    vtypo = f" {base_val['@typo'].replace('.', '-')}" if base_val.get("@typo") else ""
    otypo = f" {option_typo.replace('.', '-')}" if option_typo else ""
    cls = ptype + (f" {ptype}--{variant}" if variant else "")

    def markup(disabled=False, value=None):
        opts = "".join(f"<li class=\"option{otypo}\" role=\"option\" aria-selected=\"false\">{html.escape(lab)}</li>" for lab in labels)
        return (f"<div class=\"{cls}\"><button type=\"button\" class=\"prim-reset field\" aria-haspopup=\"listbox\" aria-expanded=\"false\""
                f"{' disabled' if disabled else ''}><span class=\"value{vtypo}\">{html.escape(value) if value else placeholder}</span>"
                f"<svg class=\"chevron ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg></button>"
                f"<div class=\"menu-slot\"><ul class=\"menu\" role=\"listbox\">{opts}</ul></div></div>")

    live = (f"<div class=\"cell\">{markup()}<span class=\"cap typo-meta\">{variant + ': ' if variant else ''}click, arrows, Enter, Esc</span></div>"
            f"<div class=\"cell\">{markup(True)}<span class=\"cap typo-meta\">disabled</span></div>")
    return rules, markup, live

def mark_of(rd: Reader, frame: dict, label: str, ico: dict | None = None) -> dict | None:
    """The mark inside a state frame: the first ico/* instance - its icon name, size,
    margins and the colour of its drawn shape. None when the state shows no mark.
    `ico` names the instance directly when the caller already holds it."""
    ico = ico or rd.find(frame, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/"))
    if not ico:
        return None
    t = ico.get("appliedTokens") or {}
    out = {"@icon": norm(ico["name"])[4:]}
    if ico.get("layoutItemHSizing") == "fill" and ico.get("layoutItemVSizing") == "fill":
        # the mark fills its hull (static-dot): the hull's size token is the size, the mark follows
        out["width"] = out["height"] = "100%"
    else:
        square = round(ico["width"]) == round(ico["height"])
        out["width"] = var(t["width"]) if t.get("width") else f"{round(ico['width'])}px"
        # icons are square; a logo is not and keeps its drawn height
        out["height"] = var(t["height"]) if t.get("height") else (out["width"] if square else f"{round(ico['height'])}px")
        # A width token with the proportion lock set is the whole size: Penpot keeps the
        # height following the width, so the designer sets one token, not two.
        grid = PIXEL_GRID.get(ico.get("id"))
        if grid:   # no token: the multiple is the size. Pulled to something between, the player draws the next smaller one
            k = min(ico["width"] / grid[0], ico["height"] / grid[1])
            if abs(k - round(k)) > 0.02 or round(k) < 1:
                rd.findings.append(f"{label}: {out['@icon']} at {ico['width']:g} x {ico['height']:g} px is no whole multiple of its "
                                   f"{grid[0]} x {grid[1]} pixels; the page plays it at {max(1, int(k + 0.02))}x")
        elif square and (not t.get("width") or not (t.get("height") or ico.get("proportionLock"))):
            rd.findings.append(f"{label}: icon size needs an icon.* token on the width (and the proportion lock or a height token)")
    shape = rd.find(ico, lambda c: c["type"] in ("path", "circle", "rect", "bool") and
                    (color_of(c.get("fills") or []) or any(x.get("strokeWidth") for x in (c.get("strokes") or []))))
    if shape:
        st = shape.get("appliedTokens") or {}
        stroked = any(x.get("strokeWidth") for x in (shape.get("strokes") or []))
        if stroked and st.get("strokeColor"):   # an outlined-on-the-fly icon: the stroke is its ink
            out["color"] = var(st["strokeColor"])
            if "stroke-group" in (shape.get("touched") or []):   # the main has no stroke: this copy added one
                rd.findings.append(f"{label}: this copy of the icon has a stroke of its own (the main has none); its stroke token is used - "
                                   f"take the stroke off the copy, or reset the copy's changes")
            else:
                rd.findings.append(f"{label}: mark is a stroked path; its stroke token is used - outline the master icon so only a fill remains")
        elif st.get("fill"):
            out["color"] = var(st["fill"])
        else:
            out["color"] = color_of(shape.get("fills") or [])
            rd.findings.append(f"{label}: mark colour {out['color']} without a token")
    margin = ico.get("layoutItemMargin") or {}
    for key, side in MARGINS.items():
        if t.get(key):
            out[f"margin-{side}"] = var(t[key])
        elif margin.get(key):
            out[f"margin-{side}"] = f"{round(margin[key])}px"
            rd.findings.append(f"{label}: mark margin-{side} {round(margin[key])}px without a token")
    return out


def mark_fill_token(rd: Reader, ico: dict, touched: bool = False, far: bool = False) -> str | None:
    """The fill token of a mark's first painted shape, None when it has none: what a
    copy's mark colour is compared by (read_tree). With `touched` only a fill that
    Penpot records as changed on this very copy counts; `far`: the mark may stand on
    another page."""
    shape = (rd.find_far if far else rd.find)(ico, lambda c: c["type"] in ("path", "circle", "rect", "bool") and color_of(c.get("fills") or []))
    if not shape or (touched and "fill-group" not in (shape.get("touched") or [])):
        return None
    return (shape.get("appliedTokens") or {}).get("fill")


def pick(d: dict, variant: str, state: str):
    """A state drawn without a variant (`select-check.hover`) applies to on and off alike."""
    return d.get((variant, state), d.get(("", state)))


def emit_select_mark(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """Checkbox and radio: <label><input><span class=box><svg class=mark/></span></label>.
    The state frame is the box; the ico/* instance inside is the mark, shown in the on
    variant and faded out in off (same box, same mark, so the change can animate)."""
    kind = "radio" if ptype.endswith("radio") else "checkbox"
    css, parts = [], {}
    for variant, states in variants.items():
        for state, frame in states.items():
            box = rd.box(frame, frame["name"], sized=True)
            for k in list(box):          # the state frame's margins are its place on the board, not design
                if k.startswith("margin-"):
                    box.pop(k)
            parts[(variant, state)] = {
                "box": box,
                "mark": mark_of(rd, frame, frame["name"]),
                "root": {**scale_of(ptype, state, lookup), **({"cursor": "not-allowed"} if state == "disabled" else {})},
            }
    base = pick(parts, "off", "default")
    if not base:
        rd.findings.append(f"{ptype}: no {ptype}.default.off frame; nothing compiled")
        return "", []
    size_src = next((p["mark"] for p in parts.values() if p["mark"]), None)
    if not size_src:
        rd.findings.append(f"{ptype}: no state shows an ico/* mark; nothing compiled")
        return "", []
    size = {k: v for k, v in size_src.items() if k in ("width", "height") or k.startswith("margin-")}

    def mark_decl(m):
        return {**size, "color": m["color"], "opacity": "1"} if m else {**size, "opacity": "0"}

    def part_css(p, part):
        return mark_decl(p["mark"]) if part == "mark" else p[part]

    root, inp = f".{ptype}", f".{ptype}-input"
    root_decl = {"display": "inline-flex", "align-items": "center", "cursor": "pointer", "position": "relative"}
    t = transition(ptype, lookup, ["scale"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
    css.append(block(inp, {"position": "absolute", "opacity": "0", "width": "0", "height": "0", "margin": "0"}))
    box_decl = {"display": "inline-flex", "align-items": "center", "justify-content": "center", "box-sizing": "border-box", **base["box"]}
    t = transition(ptype, lookup, ["background", "outline", "shadow"])
    if t:
        box_decl["transition"] = t
    css.append(block(f"{root} .box", box_decl))
    mark_base = {"fill": "currentColor", "display": "block", "flex": "none", **mark_decl(base["mark"])}
    t = transition(ptype, lookup, ["mark", "color"])
    if t:
        mark_base["transition"] = t
    css.append(block(f"{root} .mark", mark_base))

    def selectors(variant: str, state: str) -> dict:
        checked = ":checked" if variant == "on" else ":not(:checked)"
        real_prefix = {"default": f"{inp}{checked}", "hover": f"{root}:hover:where(:not(.is-settled)) {inp}:where(:not(:disabled)){checked}",
                       "focus": f"{inp}:focus-visible{checked}", "disabled": f"{inp}:disabled{checked}",
                       "active": f"{root}:active {inp}{checked}", "busy": None}[state]
        forced_prefix = f"{root}" + (f".is-{state}" if state != "default" else "") + f" {inp}{checked}"
        out = {"box": ([f"{real_prefix} ~ .box"] if real_prefix else [], f"{forced_prefix} ~ .box")}
        out["mark"] = ([r + " .mark" for r in out["box"][0]], out["box"][1] + " .mark")
        root_real = {"default": f"{root}:has({inp}{checked})",
                     "hover": f"{root}:hover:where(:not(.is-settled)):has({inp}:where(:not(:disabled)){checked})",
                     "focus": f"{root}:has({inp}:focus-visible{checked})", "disabled": f"{root}:has({inp}:disabled{checked})",
                     "active": f"{root}:active:has({inp}{checked})", "busy": None}[state]
        out["root"] = ([root_real] if root_real else [], f"{root}" + (f".is-{state}" if state != "default" else "") + f":has({inp}{checked})")
        return out

    for variant in ("off", "on"):
        for state in STATES:
            p = pick(parts, variant, state)
            if (variant, state) == ("off", "default") or not p:
                continue
            against = pick(parts, variant, "default") if state != "default" else base
            sels = selectors(variant, state)
            for part in ("box", "mark", "root"):
                d = diff(part_css(p, part), part_css(against, part))
                real, forced = sels[part]
                if state == "hover":
                    css.append(block(forced, d))
                    css.append(hover_media(block(", ".join(real), d)))
                else:
                    css.append(block(", ".join(real + [forced]), d))
    icon = size_src["@icon"]

    def markup(variant, state="default", name=""):
        attrs = (" checked" if variant == "on" else "") + (" disabled" if state == "disabled" else "") + (f" name=\"{name}\"" if name else "")
        return (f"<label class=\"{ptype}\"><input type=\"{kind}\" class=\"{ptype}-input\"{attrs}><span class=\"box\">"
                f"<svg class=\"mark ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg></span></label>")
    # radios placed side by side in one hull (the format row of an open vocab) are one
    # group: they share a name from their parent, so checking one unchecks the others
    # (three nameless radios all stayed on, 2026-11-11)
    INSTANCE_MARKUP[ptype] = lambda variant, state="default", shape=None, rd_=None: markup(
        variant or "off", state, name=f"{ptype}-{shape['parentId'][-12:]}" if kind == "radio" and shape and shape.get("parentId") else "")
    if kind == "radio":
        group = "".join(markup("on" if i == 0 else "off", name="demo") for i in range(3))
        live = (f"<div class=\"cell\"><span style=\"display:inline-flex;gap:{space_var(lookup, 8)}\">{group}</span><span class=\"cap typo-meta\">click, hover, Tab + arrows</span></div>")
    else:
        live = (f"<div class=\"cell\">{markup('off')}<span class=\"cap typo-meta\">click, hover, Tab + Space</span></div>"
                f"<div class=\"cell\">{markup('on')}<span class=\"cap typo-meta\">checked</span></div>")
    live += (f"<div class=\"cell\">{markup('off', 'disabled')}<span class=\"cap typo-meta\">disabled off</span></div>"
             f"<div class=\"cell\">{markup('on', 'disabled')}<span class=\"cap typo-meta\">disabled on</span></div>")
    return "\n".join(c for c in css if c), [("", live)]


def emit_select_chip(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A chip is a <button aria-pressed>: the state frame is the pill, its text the label,
    an ico/* instance the mark. The mark keeps its slot in every state and is folded to
    zero width when off, so switching on unfolds it (motion.<type>.mark) and the row
    slides instead of jumping. A variant other than on/off is a modifier class with its
    icon as a second, always visible part (select-chip--removable: the close icon)."""
    css, styles, marks = [], {}, {}
    for variant, states in variants.items():
        for state, frame in states.items():
            s = rd.box(frame, frame["name"])
            for k in list(s):            # the state frame's margins are its place on the board, not design
                if k.startswith("margin-"):
                    s.pop(k)
            texts = [c for c in rd.children(frame) if c["type"] == "text"]
            if texts:
                s.update(rd.text(texts[0], frame["name"]))
            styles[(variant, state)] = s
            marks[(variant, state)] = mark_of(rd, frame, frame["name"])
    base = pick(styles, "off", "default")
    if base is None:
        rd.findings.append(f"{ptype}: no {ptype}.default.off frame; nothing compiled")
        return "", []
    root = f".{ptype}"
    size_src = next((marks[k] for k in marks if k[0] in ("on", "off", "") and marks[k]), None)
    size = {k: v for k, v in (size_src or {}).items() if k in ("width", "height")}
    slot = {"max-width": size_src["width"], "margin-left": size_src.get("margin-left", "0")} if size_src else {}

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    def mark_decl(m):
        if not size_src:
            return {}
        return {**size, **slot, "color": m["color"], "opacity": "1"} if m else {**size, "max-width": "0", "margin-left": "0", "opacity": "0"}

    base_decl = {**clean(base), "display": "inline-flex", "align-items": "center", "white-space": "nowrap"}
    t = transition(ptype, lookup, ["color", "background", "outline", "shadow", "radius", "scale"])
    if t:
        base_decl["transition"] = t
    css.append(block(root, base_decl))
    if size_src:
        mark_base = {"fill": "currentColor", "flex": "none", "overflow": "hidden", **mark_decl(pick(marks, "off", "default"))}
        t = transition(ptype, lookup, ["mark", "color"])
        if t:
            mark_base["transition"] = t
        css.append(block(f"{root} .mark", mark_base))

    def sel(variant, state):
        on = {"on": "[aria-pressed=true]", "off": ":not([aria-pressed=true])", "": ""}[variant]
        on_forced = {"on": ".is-on", "off": ":not(.is-on)", "": ""}[variant]
        real = {"default": f"{root}{on}", "hover": f"{root}:hover:where(:not(.is-settled)):where(:not(:disabled)){on}",
                "active": f"{root}:active{on}", "focus": f"{root}:focus-visible{on}",
                "disabled": f"{root}:disabled{on}", "busy": None}[state]
        forced = f"{root}" + (f".is-{state}" if state != "default" else "") + on_forced
        return real, forced

    for (variant, state), style in sorted(styles.items(), key=lambda kv: (kv[0][0] != "off", kv[0])):
        if (variant, state) == ("off", "default"):
            continue
        if variant not in ("on", "off", ""):  # a modifier such as removable: its own class, its icon a second part
            cls = f"{root}--{variant}"
            d = diff(clean(style), clean(base))
            d.update(scale_of(ptype, state, lookup))
            css.append(block(cls if state == "default" else f"{cls}.is-{state}", d))
            m = marks[(variant, state)]
            if m and state == "default":
                css.append(block(f"{cls} .remove", {"fill": "currentColor", "flex": "none", **{k: v for k, v in m.items() if not k.startswith("@")}}))
            continue
        against = pick(styles, variant, "default") if state != "default" else base
        d = {**diff(clean(style), clean(against)), **scale_of(ptype, state, lookup)}
        md = diff(mark_decl(marks.get((variant, state), marks.get(("", state)))), mark_decl(pick(marks, variant, "default") if state != "default" else pick(marks, "off", "default")))
        real, forced = sel(variant, state)
        if state == "hover":
            css.append(block(forced, d))
            css.append(hover_media(block(real, d)))
            if md:
                css.append(block(f"{forced} .mark", md))
                css.append(hover_media(block(f"{real} .mark", md)))
        else:
            css.append(block(f"{real}, {forced}", d))
            if md:
                css.append(block(f"{real} .mark, {forced} .mark", md))
    label = html.escape(base.get("@label", "Chip"))
    tcls = f" {base['@typo'].replace('.', '-')}" if base.get("@typo") else ""
    icon = size_src["@icon"] if size_src else None
    removable = next((marks[k] for k in marks if k[0] == "removable" and marks[k]), None)

    def markup(text, on=False, disabled=False, variant=""):
        cls = f"{ptype}" + (f" {ptype}--{variant}" if variant else "")
        mark = f"<svg class=\"mark ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg>" if icon and not variant else ""
        rem = f"<svg class=\"remove ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{removable['@icon']}\"/></svg>" if variant == "removable" and removable else ""
        return (f"<button type=\"button\" class=\"prim-reset {cls}{tcls}\" aria-pressed=\"{'true' if on else 'false'}\""
                f"{' disabled' if disabled else ''}>{html.escape(text)}{mark}{rem}</button>")
    def as_instance(variant, state="default", shape=None, rd_=None):
        """A chip placed in a row or a composer: its own words; `on`/`off` in the copy's
        name is the pressed state (select-chip.default.on), any other variant a modifier."""
        on = state == "selected" or variant == "on"
        return markup((instance_text(rd_, shape) if shape else None) or label, on, state == "disabled",
                      "" if variant in ("on", "off") else (variant or ""))
    INSTANCE_MARKUP[ptype] = as_instance
    row = "".join(markup(t, on) for t, on in (("Läuft", False), ("Fertig", True), ("Fehlgeschlagen", False), ("Wartet", False)))
    live = (f"<div class=\"cell\"><span style=\"display:inline-flex;gap:{space_var(lookup, 8)}\">{row}</span><span class=\"cap typo-meta\">click toggles, hover, Tab + Space</span></div>"
            f"<div class=\"cell\">{markup(label, False, True)}<span class=\"cap typo-meta\">disabled off</span></div>"
            f"<div class=\"cell\">{markup(label, True, True)}<span class=\"cap typo-meta\">disabled on</span></div>")
    if removable:
        live += f"<div class=\"cell\">{markup(label, True, variant='removable')}<span class=\"cap typo-meta\">removable</span></div>"
    return "\n".join(c for c in css if c), [("", live)]


def emit_select_chip_row(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict):
    """A row of chips, each pressed on its own (filters: several may be on at once, user
    2026-11-07): <div class=select-chip-row role=group> holding select-chip buttons. The
    row only places: direction, gap and alignment are the drawn frame's, the chips are
    their own emitter's. A copy brings its own chips, words and which are on, in the
    order they are drawn."""
    states = variants.get("", {})
    if "default" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    frame = states["default"]
    lay = frame_layout(rd, frame, frame["name"])
    lay.setdefault("display", "flex")
    if frame.get("layoutItemHSizing") == "fix":   # the drawn width is the board's, a row is as wide as its chips
        rd.findings.append(f"{frame['name']}: drawn {round(frame['width'])}px wide (fix); a row hugs its chips, set it to hug")
    css = [block(f".{ptype}", lay)]
    if "select-chip" not in INSTANCE_MARKUP:
        rd.findings.append(f"{ptype}: select-chip is not compiled yet; the row stays empty")

    def chips_of(row, r):
        out = []
        for ch in sorted_children(r, row):
            inst = instance_of(ch)
            if inst and inst[0] == "select-chip" and "select-chip" in INSTANCE_MARKUP:
                out.append(INSTANCE_MARKUP["select-chip"](inst[2], inst[1], ch, r))
        return out

    def row_markup(chips):
        return f"<div class=\"{ptype}\" role=\"group\">{''.join(chips)}</div>"

    live = (f"<div class=\"cell\">{row_markup(chips_of(frame, rd))}"
            f"<span class=\"cap typo-meta\">each chip on its own: click toggles, several may be on</span></div>")

    def as_instance(variant, state="default", shape=None, rd_=None):
        chips = chips_of(shape, rd_) if shape and rd_ else []
        return row_markup(chips or chips_of(frame, rd))
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(css), [("", live)]


def typo_props(name: str, lookup: dict) -> dict:
    """A typography token as inline font properties, for a part whose typography
    changes between states (the floating label): a class cannot switch per state."""
    v = (lookup.get(name) or {}).get("$value") or {}
    out = {}
    fam = v.get("fontFamilies") or v.get("fontFamily")
    if fam:
        fam = fam[0] if isinstance(fam, list) else fam
        out["font-family"] = ref_or_value(fam) if str(fam).startswith("{") else f"'{fam}'"
    if v.get("fontSizes"):
        out["font-size"] = ref_or_value(v["fontSizes"], "" if str(v["fontSizes"]).startswith("{") else "px")
    if v.get("fontWeights"):
        w = v["fontWeights"]
        out["font-weight"] = ref_or_value(w) if str(w).startswith("{") else str(w).split()[0]
    if v.get("lineHeights"):
        px = line_px(name, lookup)   # whole pixels, rounded up, as the role's class says it (tokens-to-css.py)
        out["line-height"] = f"{math.ceil(px - 1e-6)}px" if px else str(v["lineHeights"])
    ls = v.get("letterSpacing")
    if ls not in (None, "", "0", 0):
        size = resolve(v.get("fontSizes"), lookup)
        try:
            out["letter-spacing"] = f"{float(ls) / float(size):.3f}em"
        except (TypeError, ValueError):
            out["letter-spacing"] = f"{ls}px"
    tc = v.get("textCase")
    if tc:
        tc = resolve(tc, lookup)
        out["text-transform"] = {"uppercase": "uppercase", "upper": "uppercase", "lowercase": "lowercase", "capitalize": "capitalize"}.get(str(tc), "none")
    return out


def ref_or_value(value, unit: str = "") -> str:
    """`{a.b.c}` -> var(--a-b-c); anything else as is, with the unit."""
    s = str(value)
    if s.startswith("{") and s.endswith("}"):
        return var(s[1:-1])
    return f"{s}{unit}"


def emit_input(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A text field: <label class=input><input class=input-field placeholder=" "><span class=label/></label>.
    Parts are named by role: placeholder (default/hover/disabled), label + value (filled),
    label + caret (focus); an ico/* copy after the text is the field's mark (input-title's pen). The one <span class=label> rests where the placeholder is drawn
    and floats to where the label is drawn once the field has focus or content; the value
    keeps the position of the drawn value. The caret is the browser's, in the caret's ink."""
    css = []
    states = variants.get("", {})
    if "default" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []

    def part(frame, role):
        p = rd.part(frame, role)
        if not p:
            return None, None
        geo = {"top": round(p["y"] - frame["y"]), "left": round(p["x"] - frame["x"]), "height": round(p["height"])}
        return rd.text(p, f"{frame['name']}/{role}"), geo

    def box(frame):
        b = rd.box(frame, frame["name"])
        for k in list(b):   # padding and margins: geometry below says where the parts sit
            if k.startswith(("padding-", "margin-")):
                b.pop(k)
        return b

    root, field = f".{ptype}", f".{ptype}-field"
    d_box = box(states["default"])
    ph, ph_geo = part(states["default"], "placeholder")
    if not ph:
        rd.findings.append(f"{ptype}.default: needs a text named placeholder")
        return "", []
    filled = states.get("filled")
    lab, lab_geo = part(filled, "label") if filled else (None, None)
    val, val_geo = part(filled, "value") if filled else (None, None)
    if not (lab and val):
        rd.findings.append(f"{ptype}: needs a filled frame with texts named label and value; the label cannot float")
    height = round(states["default"]["height"])
    width = round(states["default"]["width"])
    side = ph_geo["left"]
    # the box
    root_decl = {"position": "relative", "display": "inline-flex", "box-sizing": "border-box", "vertical-align": "top",
                 "width": "100%", "min-width": f"{width}px", "min-height": f"{height}px", **d_box}
    t = transition(ptype, lookup, ["background", "outline", "shadow", "radius"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
    # the field: the value's place and ink; text sits where the drawn value sits
    vg = val_geo or ph_geo
    field_decl = {"appearance": "none", "border": "0", "background": "none", "outline": "none", "margin": "0",
                  "width": "100%", "box-sizing": "border-box", "min-height": f"{height}px",
                  "padding": f"{vg['top']}px {side}px {max(0, height - vg['top'] - vg['height'])}px {side}px",
                  **typo_props((val or ph).get("@typo", ""), lookup), "color": (val or ph).get("color", "inherit")}
    focus = states.get("focus")
    if focus:
        caret, _ = part(focus, "caret")
        if caret and caret.get("color"):
            field_decl["caret-color"] = caret["color"]
    css.append(block(field, field_decl))
    css.append(block(f"{field}::placeholder", {"color": "transparent"}))   # the label plays the placeholder
    # the label at rest = the drawn placeholder
    label_decl = {"position": "absolute", "left": f"{side}px", "top": f"{ph_geo['top']}px", "pointer-events": "none",
                  "white-space": "nowrap", **typo_props(ph.get("@typo", ""), lookup), "color": ph.get("color", "inherit")}
    t = transition(ptype, lookup, ["label", "color"])
    if t:
        label_decl["transition"] = t
    css.append(block(f"{root} .label", label_decl))
    resting = f"{field}:placeholder-shown:where(:not(:focus))"
    # hover: the placeholder's ink while the field rests
    if "hover" in states:
        hp, _ = part(states["hover"], "placeholder")
        d = diff(hp or {}, ph)
        d.pop("@label", None)
        css.append(block(f"{root}.is-hover .label", d))
        css.append(hover_media(block(f"{root}:hover:where(:not(.is-settled)) {resting}:where(:not(:disabled)) ~ .label", d)))
        bd = diff(box(states["hover"]), d_box)
        if bd:
            css.append(hover_media(block(f"{root}:hover:where(:not(.is-settled)):has({resting}:where(:not(:disabled)))", bd)))
    # floated: focus or content
    if lab:
        floated = {"top": f"{lab_geo['top']}px", **typo_props(lab.get("@typo", ""), lookup), "color": lab.get("color", "inherit")}
        css.append(block(f"{field}:focus ~ .label, {field}:not(:placeholder-shown) ~ .label, {root}.is-focus .label, {root}.is-filled .label",
                         diff(floated, label_decl)))
        bd = diff(box(filled), d_box)
        if bd:
            css.append(block(f"{root}:has({field}:not(:placeholder-shown)), {root}.is-filled", bd))
    if focus:
        fl, _ = part(focus, "label")
        if fl and lab:
            d = diff({**typo_props(fl.get("@typo", ""), lookup), "color": fl.get("color", "inherit")},
                     {**typo_props(lab.get("@typo", ""), lookup), "color": lab.get("color", "inherit")})
            if d:
                css.append(block(f"{field}:focus ~ .label, {root}.is-focus .label", d))
        bd = diff(box(focus), d_box)
        if bd:
            css.append(block(f"{root}:has({field}:focus), {root}.is-focus", bd))
    if "disabled" in states:
        dis = states["disabled"]
        bd = diff(box(dis), d_box)
        css.append(block(f"{root}:has({field}:disabled), {root}.is-disabled", {**bd, "cursor": "not-allowed"}))
        dp, _ = part(dis, "placeholder")
        d = diff(dp or {}, ph)
        d.pop("@label", None)
        if d:
            css.append(block(f"{field}:disabled ~ .label, {root}.is-disabled .label", d))
        css.append(block(f"{field}:disabled", {"cursor": "not-allowed"}))
    text = html.escape((lab or ph).get("@label", "Label").rstrip("."))
    sample = html.escape(val.get("@label", "Value")) if val else "Value"
    # A mark next to the text (the pen of input-title, drawn in the hover frame): the mark
    # stands where the text ends, so the field is as wide as its text instead of as wide
    # as its place. An empty field has no text; it takes the label as its (unseen)
    # placeholder and is as wide as that. The mark shows in the states it is drawn
    # visible in and never while the field is written in. A field without a drawn mark
    # is not touched by any of this.
    def is_ico(c):
        return c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/")

    def shows_mark(state):
        ico = rd.find(states[state], is_ico) if state in states else None
        return bool(ico) and not ico.get("hidden")
    mark_state = next((s for s in ("default", "hover") if shows_mark(s)), None)
    mark = mark_of(rd, states[mark_state], f"{ptype}.{mark_state}/mark") if mark_state else None
    if mark:
        mframe, mico = states[mark_state], rd.find(states[mark_state], is_ico)
        mtext = rd.part(mframe, "placeholder") or rd.part(mframe, "value")
        if mtext and mico["x"] < mtext["x"]:
            rd.findings.append(f"{ptype}.{mark_state}: the mark stands before the text; only a mark after the text is compiled")
            mark = None
    if mark:
        mt = mframe.get("appliedTokens") or {}
        gap = var(mt["columnGap"]) if mt.get("columnGap") else f"{round((mframe.get('layoutGap') or {}).get('columnGap') or 0)}px"
        align = {"start": "flex-start", "end": "flex-end", "center": "center"}.get(mframe.get("layoutAlignItems"), "center")
        css.append(block(root, {"width": "auto", "max-width": "100%", "column-gap": gap, "align-items": align}))
        css.append(block(field, {"field-sizing": "content", "width": "auto", "min-width": "0", "max-width": "100%"}))
        mdecl = {"flex": "none", "display": "block", "fill": "currentColor", **{k: v for k, v in mark.items() if not k.startswith("@")}}
        if mark_state == "hover":
            mdecl["opacity"] = "0"
        css.append(block(f"{root} > .ico", mdecl))
        if mark_state == "hover":
            css.append(block(f"{root}.is-hover > .ico", {"opacity": "1"}))
            css.append(hover_media(block(f"{root}:hover:where(:not(.is-settled)):where(:not(:has({field}:disabled))) > .ico", {"opacity": "1"})))
        css.append(block(f"{root}:has({field}:focus) > .ico, {root}.is-focus > .ico", {"opacity": "0"}))
    # variants: `textarea` is the field that grows with its text (the drawn height is its
    # minimum, hug or fixed; a max height caps it, then it scrolls); any other variant is a
    # single-line field of its own box. States come from the base frames.
    grows = set()
    for variant, vstates in variants.items():
        vf = vstates.get("default") if variant else None
        if not vf:
            continue
        vroot = f"{root}--{variant}"
        vh = round(vf["height"])
        vdecl = {**diff(box(vf), d_box), "min-height": f"{vh}px"}
        fd = {"min-height": f"{vh}px"}
        if variant == "textarea":
            grows.add(variant)
            GROWING.add((ptype, variant))
            # a copy drawn hug in height (the prompt of an open vocab: one line) sets
            # --field-min on its placement rule; the drawn height stays the default
            vdecl["min-height"] = fd["min-height"] = f"var(--field-min, {vh}px)"
            # field-sizing: content sizes both axes; the box takes its width from the
            # container, never from the longest line (contain: inline-size breaks the loop)
            vdecl["contain"] = "inline-size"
            fd.update({"display": "block", "resize": "none", "field-sizing": "content", "overflow-y": "auto"})
            if vf.get("layoutItemMaxH"):
                fd["max-height"] = f"{round(vf['layoutItemMaxH'])}px"
        vph, vph_geo = part(vf, "placeholder")
        vfull = vstates.get("filled")
        quiet = bool(vph and vfull and not rd.part(vfull, "label"))
        if quiet:   # its own place for the text: a field lower than the base
            vval, vg = part(vfull, "value")
            vg = vg or vph_geo
            fd["padding"] = f"{vg['top']}px {vph_geo['left']}px {max(0, vh - vg['top'] - vg['height'])}px {vph_geo['left']}px"
        css.append(block(vroot, vdecl))
        css.append(block(f"{vroot} {field}", fd))
        if quiet:
            # drawn filled without a label (`compact`): the words do not float. They stand
            # through the focus and go with the first letter (user 2027-01-01).
            rest = {**label_decl, "left": f"{vph_geo['left']}px", "top": f"{vph_geo['top']}px",
                    **typo_props(vph.get("@typo", ""), lookup), "color": vph.get("color", "inherit")}
            rest.pop("transition", None)
            css.append(block(f"{vroot} .label", diff(rest, label_decl)))
            if lab:
                css.append(block(f"{vroot} {field}:focus ~ .label, {vroot}.is-focus .label", diff(rest, {**label_decl, **floated})))
            css.append(block(f"{vroot} {field}:not(:placeholder-shown) ~ .label, {vroot}.is-filled .label", {"visibility": "hidden"}))

    def markup(value="", disabled=False, variant=""):
        cls = ptype + (f" {ptype}--{variant}" if variant else "")
        dis = " disabled" if disabled else ""
        if variant in grows:
            el = f"<textarea class=\"{ptype}-field\" placeholder=\" \" rows=\"1\"{dis}>{html.escape(value)}</textarea>"
        else:
            el = f"<input class=\"{ptype}-field\" type=\"text\" placeholder=\"{text if mark else ' '}\" value=\"{html.escape(value)}\"{dis}>"
        svg = f"<svg class=\"ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{mark['@icon']}\"/></svg>" if mark else ""
        return f"<label class=\"{cls}\">{el}<span class=\"label\">{text}</span>{svg}</label>"

    def cells(variant=""):
        hint = "click, type, Enter: grows, hover, Tab" if variant in grows else "click, type, hover, Tab"
        return (f"<div class=\"cell\">{markup('', False, variant)}<span class=\"cap typo-meta\">{hint}</span></div>"
                f"<div class=\"cell\">{markup(sample, False, variant)}<span class=\"cap typo-meta\">filled</span></div>"
                f"<div class=\"cell\">{markup('', True, variant)}<span class=\"cap typo-meta\">disabled</span></div>")
    stills = [("", cells())] + [(v, cells(v)) for v in variants if v and variants[v].get("default")]

    def as_instance(variant, state="default", shape=None, rd_=None):
        """An input placed in a component: the real field; the copy's label or placeholder
        text is its label, a `value` text its prefilled value."""
        lab = instance_text(rd_, shape, "label", "placeholder") if shape else None
        val = instance_text(rd_, shape, "value") if shape else None
        m = markup(val or "", state == "disabled", variant or "")
        if not lab:
            return m
        own = html.escape(lab.rstrip('.'))
        if mark:   # the unseen placeholder gives an empty field its width: it is the copy's label too
            m = m.replace(f"placeholder=\"{text}\"", f"placeholder=\"{own}\"")
        return m.replace(f"<span class=\"label\">{text}</span>", f"<span class=\"label\">{own}</span>")
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), stills


def emit_input_source(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A field that says where its value comes from:
    <div class=input-source data-source=previous><div class=body><button class=select-chip-step/>
    <i class=rest/><button class=all/><div class=input-source-field contenteditable/><button class=less/></div>
    <div class=menu><button class=select-chip-step/>…</div></div>.
    The chip in the field names the source (the step before, a named step, or what is typed);
    a click on it opens the menu in its place. Drawn: `default` (the box, the placeholder text
    and a select-chip-step copy), `filled` (the ink of typed text), `filled (long)` (how high
    the field gets before it is cut), `open` (a frame named `menu` holding chip copies; where
    it is drawn is where it opens). The menu replaces the chip while it is open, so the open
    frame needs no chip in its field. Which entry is chosen, typing and the keys are base.js.

    Three things here Penpot cannot draw, so they are rules of this type, stated by the user
    (2026-11-29), and their values still come from the drawing:
    - the text runs AROUND the chip: the first lines end before it, the next ones pass under
      it. The chip floats; the frame's column gap is its distance to the text, left and below.
      (Drawn with the chip on absolute position over a text of full width.) Where the chip is
      drawn - its distance to the frame's top and right edge - is where it stands: `default`
      says it for the text field, `filled.media` for the pictures.
    - the field grows with its text up to the height of `filled (long)` (its max height if one
      is set, else the height it is drawn at), then it is cut and the last word of the last
      line is "SEE ALL", which opens it. While it is written in it shows everything.
    - "SEE ALL" is in the type of the text and in ink.primary: a text layer has one ink only."""
    states = variants.get("", {})
    default = states.get("default")
    if not default:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    # the field grows with its lines: where a copy is placed, its drawn height is the least it is high
    for variant in variants:
        GROWING.add((ptype, variant))
    chip_kind = "select-chip-step"

    def chip_of(frame):
        return next((c for c in rd.children(frame) if (instance_of(c) or ("",))[0] == chip_kind), None)

    def words_of(frame):
        return rd.part(frame, "placeholder") or next((c for c in rd.children(frame) if c["type"] == "text"), None)

    def label_of(chip):
        t = next((c for c in rd.children(chip) if c["type"] == "text"), None)
        return rd.text(t, f"{chip['name']}/label") if t else {}

    words, chip = words_of(default), chip_of(default)
    if not words or not chip:
        rd.findings.append(f"{ptype}.default: needs a text named placeholder and a {chip_kind} copy")
        return "", []
    root, body, field = f".{ptype}", f".{ptype} > .body", f".{ptype} > .body > .{ptype}-field"
    box = {k: v for k, v in rd.box(default, default["name"]).items() if not k.startswith(("margin-", "padding"))}
    ph = rd.text(words, f"{default['name']}/placeholder")
    filled = states.get("filled")
    typed = rd.text(words_of(filled), f"{filled['name']}/placeholder") if filled and words_of(filled) else ph
    typo = typo_props(ph.get("@typo", ""), lookup)
    line = int(m.group(1)) if (m := re.match(r"(\d+)px$", typo.get("line-height", ""))) else round(words["height"])
    dt = default.get("appliedTokens") or {}
    gap = var(dt["columnGap"]) if dt.get("columnGap") else f"{round((default.get('layoutGap') or {}).get('columnGap') or 0)}px"

    def pad(frame, side, n):
        t = (frame.get("appliedTokens") or {}).get(side)
        return var(t) if t else f"{round((frame.get('layoutPadding') or {}).get(side) or 0)}px"
    def px(frame, side):
        return round((frame.get("layoutPadding") or {}).get(side) or 0)

    def chip_at(frame, c):
        """Where the chip is drawn in the frame: (px from the top edge, px from the right edge)."""
        return round(c["y"] - frame["y"]), round(frame["x"] + frame["width"] - c["x"] - c["width"])
    # the float starts in the corner the padding leaves; what the drawing says beyond that is its margin
    top, right = chip_at(default, chip)
    chip_dy, chip_dx = top - px(default, "p1"), right - px(default, "p2")
    for tag, f in [("", states.get("filled"))] + list(rd.samples.get((ptype, "", "filled"), [])):
        c = chip_of(f) if f else None
        if c and chip_at(f, c) != (top, right):
            rd.findings.append(f"{ptype}: the chip stands {top}px from the top and {right}px from the right in {default['name']}, "
                               f"{chip_at(f, c)[0]}px and {chip_at(f, c)[1]}px in {f['name']}; the compiler takes {default['name']} - draw both the same")
    # below the text: what the drawn default leaves under its one line (it is drawn at a fixed height)
    below = max(0, round(default["y"] + default["height"] - words["y"] - line))
    long = next((f for tag, f in rd.samples.get((ptype, "", "filled"), []) if tag == "long"), None)
    lines = None
    if long and words_of(long):
        lw = words_of(long)
        room = (long["layoutItemMaxH"] - (lw["y"] - long["y"]) * 2) if long.get("layoutItemMaxH") else lw["height"]
        lines = max(2, round(room / line))
        drawn_below = round(long["y"] + long["height"] - lw["y"] - lw["height"])
        # Both frames drawn with the same padding below is "drawn the same": the default is
        # only held to a fixed height (the row it stands in), which leaves less under one line.
        if drawn_below != below and pad(long, "p3", 2) != pad(default, "p3", 2):
            rd.findings.append(f"{ptype}: {default['name']} leaves {below}px under its line, {long['name']} {drawn_below}px under its text; "
                               f"the compiler takes {below}px - draw both the same")
    else:
        rd.findings.append(f"{ptype}: no '{ptype}.filled (long)' frame; the field grows without an end")
    # the word that opens a cut text and the one that cuts it again are two small types of
    # this board, `input-final-expand` and `input-final-reduce` (default, hover): their type
    # and inks are the drawing's. The words are the text of the copy placed in
    # `filled (long)` / `filled (long open)`, else the main's own. Where the copy stands in
    # the drawing does not count: the word ends the last line, wherever the text breaks.
    def final(kind, placed_in):
        fstates = (siblings or {}).get(f"input-final-{kind}", {}).get("", {})
        main = fstates.get("default")
        if not main:
            return None
        def text_in(frame):
            t = rd.find(frame, lambda c: c["type"] == "text")
            return rd.text(t, f"{frame['name']}/label") if t else {}
        word = dict(text_in(main))
        copy = next((c for c in rd.children(placed_in) if (instance_of(c) or ("",))[0] == f"input-final-{kind}"), None) if placed_in else None
        if copy and text_in(copy).get("@label"):
            word["@label"] = text_in(copy)["@label"]
        if "hover" in fstates:
            word["@hover"] = text_in(fstates["hover"]).get("color")
        return word
    long_open = next((f for tag, f in rd.samples.get((ptype, "", "filled"), []) if tag == "long open"), None)
    all_word, less_word = final("expand", long), final("reduce", long_open)
    if long and not all_word:
        rd.findings.append(f"{ptype}: no input-final-expand.default on this board; the word that opens a cut text is the compiler's (SEE ALL, ink.primary)")
    if long and not less_word:
        rd.findings.append(f"{ptype}: no input-final-reduce.default on this board; the word that cuts an opened text again is the compiler's (SEE LESS)")

    def more(word):
        ink = (word or {}).get("color") or "var(--ink-primary)"
        own = typo_props(word["@typo"], lookup) if (word or {}).get("@typo") else typo
        # the word sits in the last line of the text: it takes that line's height, whatever its own type says
        return {"padding": "0", **own, "line-height": f"{line}px", "color": ink, "cursor": "pointer"}
    # the chip's margin below reaches under a single line; where the field is a flex item it
    # would add to its height. So the body carries that much margin itself and the box's
    # padding below is shorter by it: one line or many, the space under the text is `below`.
    under = f"calc({below}px - {gap})" if gap != "0px" else f"{below}px"
    root_decl = {"position": "relative", "box-sizing": "border-box", "width": "100%", "min-height": f"{round(default['height'])}px",
                 "padding": f"{pad(default, 'p1', 0)} {pad(default, 'p2', 1)} {under} {pad(default, 'p4', 3)}", **box}
    if lines:
        root_decl["--input-source-cap"] = f"{lines * line}px"
    css = [block(root, root_decl)]
    reading = f":not(:has(> .{ptype}-field:focus))"   # while it is written in, the field shows everything
    # The text's type sits on the body, the field takes it from there: an opened text is a run
    # of words IN the body's lines, and a body in another type (a bigger font at the same line
    # height) spreads those lines by a pixel each - the text would shift on opening.
    body_decl = {**typo, **({"margin-bottom": gap} if gap != "0px" else {})}
    if lines:   # a cut body must not shave the chip's outline, which lies outside its top and right edge:
        # it reaches 3px further on those sides (Safari knows no overflow-clip-margin)
        body_decl.update({"box-sizing": "content-box", "margin": f"-3px -3px {gap} 0".replace("0px", "0"), "padding": "3px 3px 0 0"})
        body_decl.pop("margin-bottom", None)
    t = transition(ptype, lookup, ["cut"])   # motion.input-source.cut; base.js names the two heights while it runs
    if t and lines:
        body_decl["transition"] = t
    css.append(block(body, body_decl))
    # `clip` cuts without enclosing the floating chip (`hidden` would, and add its margin)
    if lines:
        # pictures are not cut: the cap counts lines of text
        css.append(block(f"{root}:not(.is-all, .is-media) > .body{reading}", {"max-height": "var(--input-source-cap)", "overflow": "clip"}))
    css.append(block(field, {"display": "block", "min-height": f"{line}px", "outline": "none", "white-space": "pre-wrap",
                             "overflow-wrap": "anywhere", "cursor": "text", "color": typed.get("color", "inherit")}))
    # what is not typed here (the placeholder, the text a step delivered) is in the placeholder's ink
    css.append(block(f"{root}:not([data-source=custom]) > .body > .{ptype}-field", {"color": ph.get("color", "inherit")}))
    css.append(block(f"{field}:empty::before", {"content": "attr(data-placeholder)", "color": ph.get("color", "inherit")}))
    chip_h = round(chip["height"])
    css.append(block(f"{body} > .{chip_kind}", {"float": "right", "max-width": "100%", "overflow": "hidden",
                                               **({"margin": f"{chip_dy}px {chip_dx}px {gap} {gap}".replace("0px ", "0 ")}
                                                  if gap != "0px" or chip_dy or chip_dx else {})}))
    css.append(block(f"{root}.is-open > .body > .{chip_kind}", {"visibility": "hidden"}))   # the menu stands in its place
    # cut: a float of no width under the chip pushes "SEE ALL" down to the last line, the text ends before it
    css.append(block(f"{body} > .rest, {body} > .all, {body} > .less", {"display": "none"}))
    if lines:
        cut = f"{root}.is-long:not(.is-all) > .body{reading}"
        css.append(block(f"{cut} > .rest", {"display": "block", "float": "right", "clear": "right", "width": "0",
                                            "height": f"calc(var(--input-source-cap) - {line}px - {chip_h + chip_dy}px - {gap})"}))
        css.append(block(f"{cut} > .all", {"display": "block", "float": "right", "clear": "right", "margin-left": gap, **more(all_word)}))
        # opened: the text is a run of words and the closing word the last of them, at the end
        # of the last line like the opening one (a float after the text stands in that line
        # while it has room there, else under it)
        opened_body = f"{root}.is-long.is-all > .body{reading}"
        css.append(block(f"{opened_body} > .{ptype}-field", {"display": "inline"}))
        css.append(block(f"{opened_body} > .less", {"display": "block", "float": "right", "margin-left": gap, **more(less_word)}))
        for cls, word in ((".all", all_word), (".less", less_word)):
            if (word or {}).get("@hover") and word["@hover"] != word.get("color"):
                css.append(hover_media(block(f"{body} > {cls}:hover", {"color": word["@hover"]})))
    # media: what a step delivered is pictures, not words. Drawn as `filled.media`: a frame
    # named `thumbs` holding static-thumb copies. The thumbs stand in lines like words do, so
    # they run around the chip as the text does; the frame's column gap is their distance,
    # sideways and between lines. The page sets .is-media and fills .thumbs.
    media = variants.get("media", {}).get("filled")
    thumbs = rd.part(media, "thumbs") if media else None
    thumb_markup = ""
    if media and not thumbs:
        rd.findings.append(f"{media['name']}: needs a frame named thumbs holding static-thumb copies")
    if thumbs:
        mt = media.get("appliedTokens") or {}
        mgap = var(mt["columnGap"]) if mt.get("columnGap") else f"{round((media.get('layoutGap') or {}).get('columnGap') or 0)}px"
        shown = [c for c in sorted(rd.children(thumbs), key=lambda c: c["x"]) if (instance_of(c) or ("",))[0] == "static-thumb"]
        mchip = chip_of(media)
        # the chip stands where it is drawn here too; the box's padding above is short by half a gap (below)
        mtop, mright = chip_at(media, mchip) if mchip else (px(media, "p1"), px(media, "p2"))
        is_media = f"{root}.is-media"
        wt = (shown[0].get("appliedTokens") or {}).get("width") if shown else None
        size = var(wt) if wt else f"{round(shown[0]['width'])}px" if shown else "0px"
        half = f"{mgap} / 2"
        # The thumbs are words of a text without letters: a space between two of them is the
        # gap (word-spacing), and it is gone at the end of a line. Each line is a thumb plus
        # the gap high with the thumb in its middle, so lines are the gap apart; the half gap
        # over the first and under the last line is taken off the box's padding. No margins,
        # nothing reaches out of the part that holds it.
        # Over and under the thumbs is what the drawing leaves there: the frame's padding
        # where it hugs them, more where it is held to a fixed height with the thumbs in its
        # middle. It stays that much when the thumbs break into lines.
        over, under_t = round(thumbs["y"] - media["y"]), round(media["y"] + media["height"] - thumbs["y"] - thumbs["height"])
        over_e = pad(media, "p1", 0) if over == px(media, "p1") else f"{over}px"
        under_e = pad(media, "p3", 2) if under_t == px(media, "p3") else f"{under_t}px"
        css.append(block(is_media, {"padding": f"calc({over_e} - {half}) {pad(media, 'p2', 1)} "
                                               f"calc({under_e} - {half}) {pad(media, 'p4', 3)}",
                                    "min-height": f"{round(media['height'])}px"}))
        css.append(block(f"{is_media} > .body", {"margin-bottom": "0", "display": "flow-root"}))
        css.append(block(f"{is_media} > .body > .{ptype}-field", {"display": "none"}))
        css.append(block(f"{is_media} > .body > .{chip_kind}", {"margin": f"calc({mtop}px - {over_e} + {half}) {mright - px(media, 'p2')}px 0 {mgap}".replace(" 0px ", " 0 ")}))
        css.append(block(f"{body} > .thumbs", {"display": "none"}))
        css.append(block(f"{is_media} > .body > .thumbs", {"display": "block", "font-size": "0", "word-spacing": mgap,
                                                           "line-height": f"calc({size} + {mgap})"}))
        if shown:
            css.append(block(f"{is_media} > .body > .thumbs > .static-thumb",
                             {"display": "inline-block", "width": size, "height": size, "vertical-align": "middle"}))
            make = INSTANCE_MARKUP.get("static-thumb")
            thumb_markup = " ".join(make(i[2], i[1], c, rd) if make else "<span class=\"static-thumb\"></span>"
                                    for c in shown for i in [instance_of(c)])
    opened = states.get("open")
    menu = rd.find(opened, lambda c: c.get("name") == "menu") if opened else None
    if not menu:
        rd.findings.append(f"{ptype}: needs an open frame holding a frame named menu; the chip opens nothing")
    else:
        lay = frame_layout(rd, menu, f"{opened['name']}/menu")
        lay.pop("justify-content", None)
        lay["flex-direction"] = "column"   # the entries stand in the order of the flow, top to bottom
        mbox = {k: v for k, v in rd.box(menu, f"{opened['name']}/menu").items() if not k.startswith("margin-")}
        right = round(opened["x"] + opened["width"] - menu["x"] - menu["width"])
        mdecl = {**lay, **mbox, "position": "absolute", "top": f"{round(menu['y'] - opened['y'])}px",
                 # an open menu lies above what is drawn around it, like the pulldown's list (10):
                 # layers placed by hand carry their layer order as z-index and would cover it
                 "right": f"{right}px", "z-index": "10", "width": "max-content", "display": "none"}
        t = transition(ptype, lookup, ["menu"])   # motion.input-source.menu: the list glides past the chip's place
        if t:
            mdecl["transition"] = t
        css.append(block(f"{root} > .menu", mdecl))
        css.append(block(f"{root}.is-open > .menu", {"display": lay.get("display", "flex")}))
    tcls = f" {label_of(chip)['@typo'].replace('.', '-')}" if label_of(chip).get("@typo") else ""

    def key(text):   # what an entry stands for: the two fixed sources by their word, a step by its name
        return text.strip().lower() if text.strip().lower() in ("previous", "custom") else text.strip()

    def chip_markup(text, on):
        return (f"<button type=\"button\" class=\"prim-reset {chip_kind}{tcls}\" aria-pressed=\"{'true' if on else 'false'}\" "
                f"data-source=\"{html.escape(key(text))}\">{html.escape(text.strip())}</button>")

    # top to bottom as drawn: the menu may be stacked in reverse in Penpot, the eye reads its geometry
    drawn = [label_of(c).get("@label", "").strip() for c in sorted(rd.children(menu), key=lambda c: c["y"])
             if (instance_of(c) or ("",))[0] == chip_kind] if menu else []
    ph_text = html.escape(ph.get("@label", ""))

    def markup(source=None, value="", placeholder=None, entries=None, pictures=""):
        source = source or label_of(chip).get("@label", "previous")
        step = key(source) not in ("previous", "custom")
        opts = "".join(chip_markup(t, key(t) == key(source)) for t in (entries or drawn))
        return (f"<div class=\"{ptype}{' is-step' if step else ''}{' is-media' if pictures else ''}\" data-source=\"{html.escape(key(source))}\"><div class=\"body\">"
                f"{chip_markup(source, True)}<i class=\"rest\"></i><button type=\"button\" class=\"prim-reset all\">{html.escape((all_word or {}).get('@label', 'SEE ALL').strip())}</button>"
                f"<div class=\"{ptype}-field\" role=\"textbox\" aria-multiline=\"true\" contenteditable=\"{'false' if step else 'plaintext-only'}\" "
                f"data-placeholder=\"{placeholder if placeholder is not None else ph_text}\">{html.escape(value)}</div>"
                f"<div class=\"thumbs\">{pictures}</div>"
                f"<button type=\"button\" class=\"prim-reset less\">{html.escape((less_word or {}).get('@label', 'SEE LESS').strip())}</button></div>"
                f"<div class=\"menu\" role=\"group\">{opts}</div></div>")

    step_state = variants.get("step", {}).get("filled")
    wide = round(default["width"])   # the gallery shows the field as wide as it is drawn; in a component its place decides
    step_label = label_of(chip_of(step_state)).get("@label") if step_state and chip_of(step_state) else None

    def cell(m, cap):
        return f"<div class=\"cell\" style=\"width:{wide}px\">{m}<span class=\"cap typo-meta\">{cap}</span></div>"
    live = (cell(markup(), "click the chip, pick, type, wheel or arrows in the menu")
            + cell(markup("custom", typed.get("@label", "Value").strip()), "typed"))
    if step_label:
        live += cell(markup(step_label, entries=drawn + [step_label] if step_label not in drawn else drawn), "a step chosen")
    if long and lines:
        sample = "A prompt that the step before delivered, long enough to pass under the chip and on. " * (lines // 2 + 2)
        live += cell(markup(value=sample.strip()), f"(long): cut after {lines} lines, SEE ALL opens it")

    if thumb_markup:
        live += cell(markup(pictures=thumb_markup), "media: pictures a step delivered")
        live += cell(markup(pictures=" ".join([thumb_markup] * 7)), "media, many: the lines pass under the chip")

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A field placed in a component: the copy's chip words are its source, the copy's
        text its placeholder. The entries of the menu belong to the place that uses it."""
        c = next((k for k in rd_.children(shape) if (instance_of(k) or ("",))[0] == chip_kind), None) if shape and rd_ else None
        t = next((k for k in rd_.children(c) if k["type"] == "text"), None) if c else None
        own = instance_text(rd_, shape, "placeholder") if shape else None
        return markup(rd_.text(t, f"{shape['name']}/label").get("@label") if t else None,
                      placeholder=html.escape(own) if own else None)
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), [("", live)]


def shown_part(rd: Reader, shape: dict, name: str) -> dict | None:
    """The child of that name: the one that is shown when the name is there twice (a hidden
    duplicate left behind in Penpot is not the part), else the only one."""
    named = [c for c in rd.children(shape) if c.get("name") == name]
    return next((c for c in named if not c.get("hidden")), named[0] if named else None)


def emit_view_expander(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """An expander: <div class=view-expander><button class=header>label + chevron</button>
    <div class=content><div class=content-inner>…</div></div></div>, with a divider drawn as
    a rect. Variants open/closed; the header is the button, the chevron turns as drawn
    (instance rotation), the content folds to zero height (grid rows 0fr -> 1fr) so its
    real height comes from what a component puts inside. Parts by name: header, label,
    divider, content."""
    css, parts = [], {}
    for variant, states in variants.items():
        for state, frame in states.items():
            label_ = frame["name"]
            header = rd.part(frame, "header")
            if not header:
                rd.findings.append(f"{label_}: needs a frame named header")
                continue
            text = rd.find(header, lambda c: c["type"] == "text")
            chevron = rd.find(header, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/"))
            # the divider: a rect named divider, or an instance of static-divider (the library's
            # own line: its look comes from prim/static, the expander only places it)
            divider = rd.part(frame, "divider") or rd.find(frame, lambda c: c["type"] == "frame" and typename(c.get("name", "")).startswith("static-divider"))
            divider_instance = bool(divider) and typename(divider.get("name", "")).startswith("static-divider")
            content = rd.part(frame, "content")
            p = {"root": {**scale_of(ptype, state, lookup), **({"cursor": "not-allowed"} if state == "disabled" else {})}}
            rb = rd.box(frame, label_)
            for k in list(rb):
                if k.startswith(("padding-", "margin-", "min-height")):
                    rb.pop(k)
            p["root"].update(rb)
            hb = rd.box(header, f"{label_}/header")   # keeps the drawn min-height: the row's rhythm
            for k in list(hb):
                if k.startswith("margin-"):
                    hb.pop(k)
            p["header"] = hb
            p["label"] = rd.text(text, f"{label_}/label") if text else {}
            ch = {}
            if chevron:
                t = chevron.get("appliedTokens") or {}
                ch["width"] = var(t["width"]) if t.get("width") else f"{round(chevron['width'])}px"
                ch["height"] = var(t["height"]) if t.get("height") else ch["width"]   # square; the lock keeps it so
                if chevron.get("id") not in PIXEL_GRID and (not t.get("width") or not (t.get("height") or chevron.get("proportionLock"))):
                    rd.findings.append(f"{label_}: chevron size needs an icon.* token on the width (and the proportion lock or a height token)")
                shape = rd.find(chevron, lambda c: c["type"] in ("path", "circle", "bool", "rect") and color_of(c.get("fills") or []))
                st = (shape or {}).get("appliedTokens") or {}
                if st.get("fill"):
                    ch["color"] = var(st["fill"])
                ch["@icon"] = norm(chevron["name"])[4:]
                ch["@rotation"] = float(chevron.get("rotation") or 0)
            p["chevron"] = ch
            p["divider_instance"] = divider_instance
            p["divider_shape"] = divider
            if divider and divider_instance:
                p["divider"] = item_sizing(divider, frame)
            elif divider:
                db = rd.box(divider, f"{label_}/divider", sized=True)
                db.pop("width", None)
                p["divider"] = db
            else:
                p["divider"] = {}
            # closed: the drawn placeholder height is the space under the header (Penpot cannot
            # draw 0), unless the eye is off: then the row ends with the header; open: the
            # content takes its real height, plus its drawn margins above (the gap to the
            # label) and below. Closed, both margins are 0, so the folded row is the header
            cm, ch_ = {"margin-top": "0", "margin-bottom": "0"}, 0
            if content:
                t = content.get("appliedTokens") or {}
                m = content.get("layoutItemMargin") or {}
                ch_ = 0 if content.get("hidden") else round(content["height"])
                for key, side in (("m1", "top"), ("m3", "bottom")):
                    if t.get(key):
                        cm[f"margin-{side}"] = var(t[key])
                    elif m.get(key):
                        cm[f"margin-{side}"] = f"{round(m[key])}px"
                        rd.findings.append(f"{label_}: content margin-{side} {round(m[key])}px without a token")
            p["content"] = ({"grid-template-rows": "1fr", "min-height": "0", **cm} if variant == "open"
                            else {"grid-template-rows": "0fr", "min-height": f"{ch_}px", "margin-top": "0", "margin-bottom": "0"})
            parts[(variant, state)] = p
    base = pick(parts, "closed", "default")
    # one kind of divider for the family: the base frame decides, a mixed board is reported
    divider_instance = base["divider_instance"]
    for key, p in parts.items():
        if p["divider_instance"] != divider_instance:
            rd.findings.append(f"{ptype}: divider is {'an instance' if p['divider_instance'] else 'a rect'} in {'.'.join(k for k in key if k)} but {'an instance' if divider_instance else 'a rect'} in the base frame - draw it the same way everywhere")
    if not base:
        rd.findings.append(f"{ptype}: no {ptype}.default.closed frame; nothing compiled")
        return "", []
    root = f".{ptype}"
    r0 = base["chevron"].get("@rotation", 0.0)
    for p in parts.values():   # the open angle the short way round from the closed one
        if p["chevron"]:
            r1 = p["chevron"]["@rotation"]
            r1 = min((r1 + k * 360 for k in (-1, 0, 1)), key=lambda r: abs(r - r0))
            p["chevron"]["transform"] = f"rotate({r1:g}deg)"

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    root_decl = {"display": "flex", "flex-direction": "column", "width": "100%", "box-sizing": "border-box", **clean(base["root"])}
    t = transition(ptype, lookup, ["background", "outline", "shadow", "scale"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
    if base["divider"]:
        css.append(block(f"{root} .divider", {"width": "100%", "flex": "none", **clean(base["divider"])}))
    header_decl = {"display": "flex", "align-items": "center", "width": "100%", "box-sizing": "border-box",
                   "text-align": "left", "cursor": "pointer", **clean(base["header"])}
    t = transition(ptype, lookup, ["background", "outline"])
    if t:
        header_decl["transition"] = t
    css.append(block(f"{root} .header", header_decl))
    label_decl = {"flex": "1", "min-width": "0", **clean(base["label"])}
    t = transition(ptype, lookup, ["color"])
    if t:
        label_decl["transition"] = t
    css.append(block(f"{root} .label", label_decl))
    chevron_decl = {"flex": "none", "fill": "currentColor", **clean(base["chevron"])}
    t = transition(ptype, lookup, ["chevron", "color"])
    if t:
        chevron_decl["transition"] = t
    css.append(block(f"{root} .chevron", chevron_decl))
    content_decl = {"display": "grid", **base["content"]}
    t = transition(ptype, lookup, ["content"])
    if t:
        content_decl["transition"] = t
    css.append(block(f"{root} .content", content_decl))
    css.append(block(f"{root} .content-inner", {"min-height": "0", "overflow": "hidden"}))

    def sel(variant, state):
        on = {"open": ".is-open", "closed": ":not(.is-open)", "": ""}[variant]
        real = {"default": f"{root}{on}", "hover": f"{root}{on}:has(.header:hover:where(:not(.is-settled)):where(:not(:disabled)))",
                "active": f"{root}{on}:has(.header:active)", "focus": f"{root}{on}:has(.header:focus-visible)",
                "disabled": f"{root}{on}:has(.header:disabled)", "busy": None}[state]
        forced = f"{root}" + (f".is-{state}" if state != "default" else "") + on
        return real, forced

    for (variant, state), p in sorted(parts.items(), key=lambda kv: (kv[0][0] != "closed", kv[0])):
        if (variant, state) == ("closed", "default"):
            continue
        against = (pick(parts, variant, "default") or base) if state != "default" else base   # variant-less: against closed
        real, forced = sel(variant, state)
        for part, suffix in (("root", ""), ("divider", " .divider"), ("header", " .header"), ("label", " .label"), ("chevron", " .chevron"), ("content", " .content")):
            d = diff(clean(p[part]), clean(against[part]))
            if not d:
                continue
            if state == "hover":
                css.append(block(f"{forced}{suffix}", d))
                css.append(hover_media(block(f"{real}{suffix}", d)))
            else:
                css.append(block(f"{real}{suffix}, {forced}{suffix}", d))
    text = html.escape(base["label"].get("@label", "Section"))
    tcls = f" {base['label']['@typo'].replace('.', '-')}" if base["label"].get("@typo") else ""
    icon = base["chevron"].get("@icon", "chevron-down")

    div_el = f"<span class=\"{instance_classes(base['divider_shape'])} divider\"></span>" if divider_instance else "<div class=\"divider\"></div>"

    def markup(open_=False, disabled=False, body="The content of the section. A component puts whatever it likes here; the expander only folds it.", raw=False, label=None):
        return (f"<div class=\"{ptype}{' is-open' if open_ else ''}\">{div_el}"
                f"<button type=\"button\" class=\"prim-reset header\" aria-expanded=\"{'true' if open_ else 'false'}\"{' disabled' if disabled else ''}>"
                f"<span class=\"label{tcls}\">{html.escape(label) if label else text}</span><svg class=\"chevron ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{icon}\"/></svg></button>"
                f"<div class=\"content\"><div class=\"content-inner typo-small\">{body if raw else html.escape(body)}</div></div></div>")

    def as_instance(variant, state, shape, rd_):
        """An expander placed in a component or on a stage: what the copy's `content`
        holds is its body (a list of setting rows), its header text is its label."""
        # the copy's OWN content and header first: a row inside the content may carry a
        # `header` hull of its own (the batch row of an open vocab), and depth-first found
        # that one when the layer order put content before header (2026-11-11)
        content_ = shown_part(rd_, shape, "content") or rd_.part(shape, "content")
        header_ = shown_part(rd_, shape, "header") or rd_.part(shape, "header")
        # the text NAMED label, before any text: a header may carry another control with
        # its own text (the "All" trigger beside "Sessions"), and depth-first found that first
        label_t = (rd_.part(header_, "label") or rd_.find(header_, lambda c: c["type"] == "text")) if header_ else None
        if label_t is not None and label_t.get("type") != "text":
            label_t = rd_.find(label_t, lambda c: c["type"] == "text")
        if content_ and rd_.children(content_):
            # whatever the copy holds is its body: setting rows (copies) or the plain
            # frames of a form (testrun, batch); the placeholder sentence is for an
            # expander drawn with the library's own dummy only
            # rows_off: a row this copy switches off (the form expander draws more rows than
            # one form uses) is the copy's own choice and gets `is-hidden`
            body, raw = render_tree(rd_, content_, copy=True, rows_off=True), True
        elif content_ and not rd_.children(content_):
            # drawn empty: the copy reserves the room its content will take (the sessions
            # list), so the placeholder sentence would be wrong; the drawn height stands in
            body, raw = f"<div style=\"min-height:{round(content_['height'])}px\"></div>", True
        else:
            body, raw = markup.__defaults__[2], False
        # A placed expander starts closed, whatever the board shows: `open` and `closed` in its
        # name only say how it is drawn (open, so its content can be judged). The one that is
        # to start open says so: `view-expander.default.start-open` (user 2026-11-27).
        placed = markup(variant == "start-open", state == "disabled", body, raw=raw,
                        label=text_of(label_t.get("content")) if label_t else None)
        kind = shape.get(EXPANDER_KIND)   # `setting-expander`: the expander of a kind keeps its kind as a class
        return placed.replace(f'class="{ptype}', f'class="{ptype} {kind}', 1) if kind else placed
    INSTANCE_MARKUP[ptype] = as_instance
    # two in a row, touching: the gallery cell has a gap, so the stack gets its own box
    live = (f"<div class=\"cell\" style=\"width:320px\"><div style=\"width:100%\">{markup()}{markup()}</div><span class=\"cap typo-meta\">click, hover, Tab + Space</span></div>"
            f"<div class=\"cell\" style=\"width:320px\">{markup(True)}<span class=\"cap typo-meta\">open</span></div>"
            f"<div class=\"cell\" style=\"width:320px\">{markup(False, True)}<span class=\"cap typo-meta\">disabled</span></div>")
    return "\n".join(c for c in css if c), [("", live)]


def emit_view_tab(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """One tab of a tab bar: <button class=view-tab><span class=label/><span class=highlighter/></button>.
    States default/hover/selected/disabled. The highlighter rect holds the space in every
    state; the bar paints the one that slides (see emit_view_tabs), so a tab's own highlighter
    stays transparent whenever the bar has an indicator."""
    css, styles = [], {}
    for variant, states in variants.items():
        for state, frame in states.items():
            text = rd.find(frame, lambda c: c["type"] == "text")
            hl = rd.part(frame, "highlighter")
            b = rd.box(frame, frame["name"])
            for k in list(b):
                if k.startswith("margin-"):
                    b.pop(k)
            styles[(variant, state)] = {"box": b, "label": rd.text(text, f"{frame['name']}/label") if text else {},
                                        "highlighter": rd.box(hl, f"{frame['name']}/highlighter", sized=True) if hl else {}}
    base = pick(styles, "", "default")
    if not base:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    root = f".{ptype}"
    hl_src = next((p["highlighter"] for p in styles.values() if p["highlighter"]), {})
    if not hl_src:
        rd.findings.append(f"{ptype}: no state has a rect named highlighter; the bar cannot slide")

    def hl_decl(h):
        d = {k: v for k, v in hl_src.items() if k in ("height",)}
        d["background"] = h.get("background", "transparent") if h else "transparent"
        return d

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    root_decl = {"display": "inline-flex", "flex-direction": "column", "align-items": "stretch", "justify-content": "space-between",
                 "box-sizing": "border-box", "cursor": "pointer", "white-space": "nowrap", **clean(base["box"])}
    t = transition(ptype, lookup, ["background", "outline"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
    label_decl = {"display": "block", **clean(base["label"])}
    t = transition(ptype, lookup, ["color"])
    if t:
        label_decl["transition"] = t
    css.append(block(f"{root} .label", label_decl))
    css.append(block(f"{root} .highlighter", {"display": "block", "width": "100%", "flex": "none", **hl_decl(base["highlighter"])}))
    css.append(block(f".view-tabs.has-indicator {root} .highlighter", {"background": "transparent"}))
    sel = {"hover": (f"{root}:hover:where(:not(.is-settled)):where(:not(:disabled))", f"{root}.is-hover"),
           "selected": (f"{root}[aria-selected=true]", f"{root}.is-selected"),
           "active": (f"{root}:active", f"{root}.is-active"), "focus": (f"{root}:focus-visible", f"{root}.is-focus"),
           "disabled": (f"{root}:disabled", f"{root}.is-disabled")}
    for state, (real, forced) in sel.items():
        p = pick(styles, "", state)
        if not p:
            continue
        for part, suffix, fn in (("box", "", clean), ("label", " .label", clean), ("highlighter", " .highlighter", hl_decl)):
            d = diff(fn(p[part]), fn(base[part]))
            if state == "disabled" and part == "box":
                d["cursor"] = "not-allowed"
            if not d:
                continue
            if state == "hover":
                css.append(block(f"{forced}{suffix}", d))
                css.append(hover_media(block(f"{real}{suffix}", d)))
            else:
                css.append(block(f"{real}{suffix}, {forced}{suffix}", d))
    return "\n".join(c for c in css if c), []   # the bar shows the tabs


def emit_view_tabs(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict):
    """The tab bar: <div class=view-tabs><div class=header>tabs… <span class=indicator/></div>
    <div class=divider/></div>. The indicator is the one highlighter that slides: it takes
    the selected tab's highlighter (height, ink) and base.js moves it under the selected tab
    (motion.view-tabs.highlighter). Tabs come from view-tab.* on the same board."""
    css = []
    states = variants.get("", {})
    if "default" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    frame = states["default"]
    header = rd.part(frame, "header")
    # the line under the tabs: a rect named divider, or an instance of static-divider
    # (its look from prim/static, the bar only places it)
    divider = rd.part(frame, "divider") or rd.find(frame, lambda c: c["type"] == "frame" and typename(c.get("name", "")).startswith("static-divider"))
    divider_instance = bool(divider) and typename(divider.get("name", "")).startswith("static-divider")
    div_el = f"<span class=\"{instance_classes(divider)} divider\"></span>" if divider_instance else "<div class=\"divider\"></div>"
    root = f".{ptype}"
    rb = rd.box(frame, frame["name"])
    for k in list(rb):
        if k.startswith(("padding-", "margin-", "min-height")):
            rb.pop(k)
    css.append(block(root, {"display": "flex", "flex-direction": "column", "width": "100%", "box-sizing": "border-box", **rb}))
    hb = rd.box(header, f"{frame['name']}/header") if header else {}
    for k in list(hb):
        if k.startswith("margin-") or k == "min-height":
            hb.pop(k)
    gap = (header or {}).get("layoutGap") or {}
    if header and (header.get("appliedTokens") or {}).get("columnGap"):
        hb["gap"] = var(header["appliedTokens"]["columnGap"])
    elif gap.get("columnGap"):
        hb["gap"] = f"{round(gap['columnGap'])}px"
        rd.findings.append(f"{frame['name']}/header: gap {round(gap['columnGap'])}px without a token")
    css.append(block(f"{root} .header", {"position": "relative", "display": "flex", "align-items": "stretch", **hb}))
    if divider and divider_instance:
        css.append(block(f"{root} .divider", item_sizing(divider, frame)))
    elif divider:
        db = rd.box(divider, f"{frame['name']}/divider", sized=True)
        db.pop("width", None)
        css.append(block(f"{root} .divider", {"width": "100%", "flex": "none", **db}))
    # the sliding highlighter: the selected tab's highlighter, painted once in the bar
    tab_states = siblings.get("view-tab", {}).get("", {})
    hl = None
    for st in ("selected", "default"):
        fr = tab_states.get(st)
        hl = rd.part(fr, "highlighter") if fr else None
        if hl and color_of(hl.get("fills") or []):
            break
    ind = {"position": "absolute", "bottom": "0", "left": "0", "width": "0", "pointer-events": "none"}
    if hl:
        hb2 = rd.box(hl, "view-tab.selected/highlighter", sized=True)
        ind.update({k: v for k, v in hb2.items() if k in ("height", "background", "border-top-left-radius", "border-top-right-radius",
                                                          "border-bottom-right-radius", "border-bottom-left-radius")})
    else:
        rd.findings.append(f"{ptype}: no view-tab.selected with a filled rect named highlighter; the indicator has no look")
    t = transition(ptype, lookup, ["highlighter"])
    if t:
        ind["transition"] = t
    css.append(block(f"{root} .indicator", ind))
    # gallery: one bar with the drawn label, three tabs, one disabled
    tfr = tab_states.get("default")
    text = rd.find(tfr, lambda c: c["type"] == "text") if tfr else None
    label = html.escape(text_of(text.get("content")).strip() if text else "Tab")
    ttyp = ((text or {}).get("appliedTokens") or {}).get("typography")
    tcls = f" {ttyp.replace('.', '-')}" if ttyp else ""

    def tab(name, selected=False, disabled=False, value=None):
        val = f" data-value=\"{html.escape(value)}\"" if value else ""
        return (f"<button type=\"button\" role=\"tab\" class=\"prim-reset view-tab\" aria-selected=\"{'true' if selected else 'false'}\"{val}"
                f"{' disabled' if disabled else ''}><span class=\"label{tcls}\">{html.escape(name)}</span><span class=\"highlighter\"></span></button>")

    def tabs_of(bar_frame, r):
        """[(label, selected, disabled)] from the tab copies drawn inside the bar's header
        (`view-tab.selected`, `view-tab.default`, ...), in visual order; hidden ones skipped.
        The bar's main carries them as a whole component, a placed copy overrides the words."""
        head = r.find(bar_frame, lambda c: c["type"] == "frame" and c.get("name") == "header")
        out = []
        for ch in (sorted_children(r, head) if head else []):
            seg = typename(ch.get("name", "")).split(".")
            if ch["type"] != "frame" or seg[0] != "view-tab" or len(seg) < 2:
                continue
            out.append((instance_text(r, ch) or "Tab", seg[1] == "selected", seg[1] == "disabled"))
        return out

    def bar_markup(tabs, width="100%"):
        if not tabs:   # nothing drawn in the header: a sample bar with the drawn label
            tabs = [(label, True, False), (label + " 2", False, False), (label + " 3", False, False), (label + " 4", False, True)]
        if not any(t[1] for t in tabs):   # one tab is selected, or the indicator has nowhere to go
            tabs = [(tabs[0][0], True, tabs[0][2])] + tabs[1:]
        inner = "".join(tab(n, sel, dis, n.strip().lower()) for n, sel, dis in tabs)
        style = f" style=\"width:{width}\"" if width else ""
        return f"<div class=\"{ptype}\"{style}><div class=\"header\" role=\"tablist\">{inner}<span class=\"indicator\"></span></div>{div_el}</div>"

    bar = bar_markup(tabs_of(frame, rd))
    live = f"<div class=\"cell\" style=\"width:100%\">{bar}<span class=\"cap typo-meta\">click, hover, Tab + arrows; the highlighter slides</span></div>"

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A tab bar placed in a component or a screen: its own tabs and words from the copy."""
        tabs = tabs_of(shape, rd_) if shape and rd_ else []
        return bar_markup(tabs or tabs_of(frame, rd), width="")
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), [("", live)]

def emit_select_switch_option(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """One key of a switch: <button role=radio class=select-switch-option><span class=label/></button>.
    Every key has its own lamp: the `selected` frame is the lit key (fill, ink, glow), the
    base is the dark one. Lighting takes motion.select-switch.lamp, going dark takes
    .afterglow, so the two lamps overlap for a moment and the eye reads the hand-over
    without anything travelling. The label comes in along the switch direction
    (.label, keyframes, --switch-dir set by base.js). Tones (`.selected.green`) colour the
    lit lamp only and hold across size variants; a tone without an `active` frame is pressed
    in the look of its own `selected`; a variant (`compact`) is a modifier class."""
    css, styles, tones = [], {}, {}
    hue_names = hues(lookup)
    for variant, states in variants.items():
        base_variant, tone = variant, ""
        if variant and variant.rsplit(".", 1)[-1] in hue_names:
            base_variant, _, tone = variant.rpartition(".")
            tones.setdefault(base_variant, []).append(tone)
        for state, frame in states.items():
            st = rd.box(frame, frame["name"])
            for k in list(st):                 # the frame's margins are its place on the board
                if k.startswith("margin-"):
                    st.pop(k)
            text = rd.find(frame, lambda c: c["type"] == "text")
            if text:
                st.update(rd.text(text, f"{frame['name']}/label"))
            styles[(variant, state)] = st
    base = styles.get(("", "default"))
    if base is None:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    root = f".{ptype}"
    tone_keys = {f"{b}.{t}" if b else t for b, ts in tones.items() for t in ts}

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    def sel(cls, state):
        """(real, forced) selectors of a state; hover and focus never touch a lit key."""
        off = ":where(:not([aria-checked=true]))"
        real = {"selected": f"{cls}[aria-checked=true]",
                "hover": f"{cls}:hover:where(:not(.is-settled)):where(:not(:disabled)){off}",
                "focus": f"{cls}:focus-visible{off}", "active": f"{cls}:active{off}",
                "disabled": f"{cls}:disabled"}.get(state)
        return real, f"{cls}.is-{state}"

    def state_rules(cls, d, state, extra=None):
        d = {**d, **(extra or {})}
        if not d:
            return []
        real, forced = sel(cls, state)
        if state == "hover":
            return [block(forced, d), hover_media(block(real, d))]
        return [block(f"{real}, {forced}" if real else forced, d)]

    lamp = transition("select-switch", lookup, ["lamp"])
    afterglow = transition("select-switch", lookup, ["afterglow"])
    decl = {**clean(base), "position": "relative", "display": "inline-flex", "align-items": "center", "justify-content": "center",
            "box-sizing": "border-box", "cursor": "pointer", "white-space": "nowrap"}
    if afterglow:
        decl["transition"] = afterglow      # the way back to dark
    css.append(block(root, decl))
    css.append(block(f"{root} > .label", {"display": "block"}))
    css.append(block(f"{root}:disabled", {"cursor": "not-allowed"}))
    for variant in variants:
        if variant in tone_keys:
            continue
        cls = root + (f"--{variant}" if variant else "")
        default = styles.get((variant, "default"), base)
        if variant:
            css.append(block(cls, diff(clean(default), clean(base))))
        for state in STATES[1:]:
            st = styles.get((variant, state))
            if st is None:
                continue
            d = diff(clean(st), clean(default))
            if variant and ("", state) in styles:
                ts = styles[("", state)]
                if d == diff(clean(ts), clean(base)):
                    continue   # the variant's state is the type's state: that rule already matches it
                # the type's state rule has the variant's specificity and comes later: restate
                # what it touches where the variant's own drawn value differs (see emit_trigger)
                d = {**{k: st[k] for k in diff(clean(ts), clean(base)) if k in st and st[k] != ts.get(k)}, **d}
            extra = {"transition": lamp} if state == "selected" and lamp and not variant else None
            css.extend(state_rules(cls, d, state, extra))
    # tones: the lit lamp in another colour; drawn once in the base size, they hold for
    # every variant because the diff is colour only. A tone drawn in a variant too is a
    # closer rule for that size
    for base_variant, tone_list in tones.items():
        vcls = root + (f"--{base_variant}" if base_variant else "")
        for tone in tone_list:
            key = f"{base_variant}.{tone}" if base_variant else tone
            for state in STATES:
                st = styles.get((key, state))
                if st is None and state == "active" and (("", state) in styles or (base_variant, state) in styles):
                    # the untoned pressed key is drawn lit in its own colour and its rule matches
                    # every tone: one without a pressed frame would flash blue. It takes its own lamp
                    st = styles.get((key, "selected"))
                if st is None:
                    continue
                against = styles.get((base_variant, state)) or styles.get(("", state))
                if against is None and state in ("hover", "active", "focus"):
                    # drawn in this tone alone: without a frame of its own the untoned key
                    # stays as it rests, so that is what the tone differs from
                    against = styles.get((base_variant, "default"), base)
                if against is None:
                    rd.findings.append(f"{ptype}: tone {key!r} draws {state}, but no {state} frame exists to differ from")
                    continue
                d = diff(clean(st), clean(against))
                tcls = f"{vcls}.tone-{tone}"
                css.extend(state_rules(tcls, d, state) if state != "default" else [block(tcls, d)])
    # motion that Penpot cannot draw: the lamp blooms once when lit, the label slides in
    # along the switch direction (--switch-dir: -1 from the left, 1 from the right); the
    # key that goes dark only dims (afterglow), its label stays put (user, 2026-11-07)
    shift = space_var(lookup, 16)
    label_t = var("motion.select-switch.label") if "motion.select-switch.label" in lookup else var("motion.base")
    lamp_t = var("motion.select-switch.lamp") if "motion.select-switch.lamp" in lookup else var("motion.base")
    css.append(block(f"{root}.is-in", {"animation": f"select-switch-lamp calc({lamp_t} * 1.2) both"}))
    css.append(block(f"{root}.is-in > .label", {"animation": f"select-switch-label-in {label_t} cubic-bezier(.2,.8,.2,1) both"}))
    css.append("@keyframes select-switch-lamp {\n  0% { filter: brightness(.7); }\n  45% { filter: brightness(1.5); }\n  100% { filter: brightness(1); }\n}")
    css.append(f"@keyframes select-switch-label-in {{\n  from {{ transform: translateX(calc(var(--switch-dir, -1) * {shift})); opacity: 0; }}\n"
               f"  60% {{ opacity: 1; }}\n  to {{ transform: none; opacity: 1; }}\n}}")
    return "\n".join(c for c in css if c), []   # the switch shows its keys


def emit_select_switch(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict):
    """The switch: <div class=select-switch role=radiogroup> keys… </div>. One key is lit
    (aria-checked); a click or the arrow keys light another and base.js fires
    `switch-change` with the key's value. Exclusive by nature (a mode of one thing:
    LOCAL | CLOUD, Builder | Runner), unlike chips, and no panels, unlike tabs. The rail
    (fill, radius, gap) is the frame's own look; the keys come from select-switch-option.*
    on the same board, their words from the copies placed inside the frame."""
    css, stills = [], []
    hue_names = hues(lookup)
    states = {v: st for v, st in variants.items() if "default" in st}
    if "" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    root = f".{ptype}"

    def rail(frame):
        b = rd.box(frame, frame["name"])
        for k in list(b):
            if k.startswith("margin-") or k == "min-height":
                b.pop(k)
        tok = frame.get("appliedTokens") or {}
        gap = (frame.get("layoutGap") or {}).get("columnGap")
        if tok.get("columnGap"):
            b["gap"] = var(tok["columnGap"])
        elif gap:
            b["gap"] = f"{round(gap)}px"
            rd.findings.append(f"{frame['name']}: gap {round(gap)}px without a token")
        else:
            b["gap"] = "0"
        return b

    def size_tone(variant):
        """(size variant, tone) of a variant: `compact.gray` is the compact switch in gray. The
        tone is a class of its own (`select-switch--compact tone-gray`), as on the keys: a
        dot inside a class name is no class."""
        if variant and variant.rsplit(".", 1)[-1] in hue_names:
            size, _, tone = variant.rpartition(".")
            return size, tone
        return variant, ""

    def selector(variant):
        size, tone = size_tone(variant)
        return root + (f"--{size}" if size else "") + (f".tone-{tone}" if tone else "")

    base = rail(states[""]["default"])
    css.append(block(root, {"display": "inline-flex", "align-items": "center", "box-sizing": "border-box", **base}))
    # A size (`compact`) and its tones (`compact.gray`): the size's rule is the plain variant's,
    # or - where the size is drawn in tones only - the first tone's, so a switch placed
    # without a tone (`select-switch.default.compact` in a component) keeps the size's
    # look; a tone then says only what it has of its own.
    rails = {variant: rail(st["default"]) for variant, st in states.items() if variant}
    sizes = {}
    for variant, r in rails.items():
        size, tone = size_tone(variant)
        if size and (not tone or size not in rails):
            sizes.setdefault(size, r)
    for size, r in sizes.items():
        css.append(block(f"{root}--{size}", diff(r, base)))
    for variant, r in rails.items():
        size, tone = size_tone(variant)
        if tone:
            css.append(block(selector(variant), diff(r, sizes.get(size, base))))

    def keys_of(frame, r=None):
        """[(label, lit, tone, off)] from the option copies inside a switch frame, in visual order.
        `off`: the key is placed as a disabled one (`select-switch-option.disabled...`) - it
        leads nowhere yet, like the result of a command that has not run.
        `r` is the reader of the page the frame is on (a copy in a component lives on
        another page than the board); the board's own reader is the default.
        The tone is read from the lit key's fill token (color.<hue>.*): the colour the designer
        chose is the truth, a name that says another hue is reported."""
        r = r or rd
        out = []
        for ch in sorted_children(r, frame):
            if ch["type"] != "frame":
                continue
            seg = typename(ch.get("name", "")).split(".")
            if seg[0] != "select-switch-option" or len(seg) < 2:
                continue
            named = seg[-1] if seg[-1] in hue_names else ""
            fill = ((ch.get("appliedTokens") or {}).get("fill") or "").split(".")
            drawn = fill[1] if len(fill) == 3 and fill[0] == "color" and fill[1] in hue_names else ""
            if named and drawn and named != drawn:
                r.findings.append(f"{frame['name']}/{ch['name']}: named {named} but filled {drawn}; the fill wins - rename the copy")
            tone = drawn or named
            out.append((instance_text(r, ch) or "Key", seg[1] == "selected", "" if tone == base_hue else tone, seg[1] == "disabled"))
        return out

    opt_styles = siblings.get("select-switch-option", {})
    # the hue of the base's lit key: a key drawn in that colour carries no tone class
    base_sel = (opt_styles.get("") or {}).get("selected")
    base_fill = ((base_sel or {}).get("appliedTokens") or {}).get("fill", "").split(".")
    base_hue = base_fill[1] if len(base_fill) == 3 and base_fill[0] == "color" else ""
    typo = next((rd.text(t, "")["@typo"] for v in opt_styles.values() for fr in v.values()
                 if (t := rd.find(fr, lambda c: c["type"] == "text")) and rd.text(t, "").get("@typo")), None)
    typo_of = {}
    for v, sts in opt_styles.items():
        fr = sts.get("default") or next(iter(sts.values()))
        t = rd.find(fr, lambda c: c["type"] == "text")
        if t and rd.text(t, "").get("@typo"):
            typo_of[v] = rd.text(t, "")["@typo"]

    def key(label, lit=False, tone="", variant="", disabled=False, value=None):
        tcls = typo_of.get(variant) or typo
        cls = "select-switch-option" + (f" select-switch-option--{variant}" if variant else "") + (f" tone-{tone}" if tone else "")
        cls += f" {tcls.replace('.', '-')}" if tcls else ""
        val = html.escape(value if value is not None else label.strip().lower())
        return (f"<button type=\"button\" role=\"radio\" class=\"prim-reset {cls}\" aria-checked=\"{'true' if lit else 'false'}\""
                f" data-value=\"{val}\"{' disabled' if disabled else ''}><span class=\"label\">{html.escape(label)}</span></button>")

    def switch(keys, variant="", disabled=False):
        size, tone = size_tone(variant)
        # the switch's tone goes to every key without one of its own: the drawing can say it on
        # the lit key only, and the next key lit would be blue (Cards / List, user 2026-12-23)
        cls = ptype + (f" {ptype}--{size}" if size else "") + (f" tone-{tone}" if tone else "")
        return (f"<div class=\"{cls}\" role=\"radiogroup\">" + "".join(key(label, lit, own or tone, size, disabled or bool(off and off[0])) for label, lit, own, *off in keys) + "</div>")

    for variant, st in states.items():
        keys = keys_of(st["default"])
        if len(keys) < 2:
            rd.findings.append(f"{st['default']['name']}: a switch needs at least two select-switch-option copies inside it")
            continue
        live = (f"<div class=\"cell\">{switch(keys, variant)}<span class=\"cap typo-meta\">click, hover, Tab + arrows; the lamp hands over</span></div>"
                f"<div class=\"cell\">{switch(keys, variant, disabled=True)}<span class=\"cap typo-meta\">disabled</span></div>")
        tones = sorted({t for v in opt_styles for t in [v.rsplit('.', 1)[-1]] if t in hue_names})
        if tones:   # the tones, one key each, so the hand-over between colours can be seen
            toned = [(k[0], k[1], tones[i % len(tones)]) for i, k in enumerate(keys)]
            live += f"<div class=\"cell\">{switch(toned, variant)}<span class=\"cap typo-meta\">tones {', '.join(tones)}</span></div>"
        stills.append((variant or "base", live))

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A switch placed in a component: its own keys, words and tones from the copy."""
        keys = keys_of(shape, rd_) if shape and rd_ else []
        if len(keys) < 2:
            keys = keys_of(states.get(variant, states[""])["default"])
        return switch(keys, variant, disabled=state == "disabled")
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), stills


def emit_nav(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """Navigation text: <a class=nav-link><span class=label/><svg class=icon/></a>. Label plus an
    optional ico/* instance before or after it (the drawing says which side). States
    default/hover/selected/disabled; selected = aria-current=page; a modifier variant
    (back, external) is its own class with its own icon. A menu item's icon is a slot:
    the drawn icon is only the sample, every entry brings its own.
    A label drawn as an auto-height text (nav-text, the entries of a list) wraps like
    the drawing; a fixed-height label stays on one line and ends in an ellipsis."""
    css, parts = [], {}
    for variant, states in variants.items():
        for state, frame in states.items():
            label_ = frame["name"]
            text = rd.find(frame, lambda c: c["type"] == "text")
            ico = rd.find(frame, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/"))
            b = rd.box(frame, label_)
            for k in list(b):
                if k.startswith("margin-") or k == "min-height":
                    b.pop(k)
            b["@width"] = frame["width"]   # the list sample is as wide as the drawing
            icon = mark_of(rd, frame, label_) or {}
            if ico and text:
                drawn = "-1" if ico["x"] < text["x"] else "1"
                icon["order"] = f"var(--mark-order, {drawn})"
                if state == "default":
                    MARK_ORDER[(ptype, variant)] = drawn
            # a variant drawn without the label (nav-menu.default.icon, the entry of a collapsed
            # menu) hides it; the base always has one, so the diff is the one rule
            lab = rd.text(text, f"{label_}/label") if text else {"display": "none"}
            lab.setdefault("text-decoration", "none")   # explicit, so a variant can take the underline away again
            lab["@wraps"] = bool(text) and text.get("growType") == "auto-height"
            # a label drawn as FLEX ELEMENT fill (the reverse menu entry: text fills the row,
            # the icon sits at its far edge) grows; a fixed-width label hugs its text, and
            # gives way where the entry has less room than the text needs: `flex: none`
            # held it at its full width, so it stood out of the entry and its ellipsis
            # never came
            lab["flex"] = "1 1 0" if text and text.get("layoutItemHSizing") == "fill" else "0 1 auto"
            parts[(variant, state)] = {"box": b, "label": lab, "icon": icon}
    base = pick(parts, "", "default")
    if not base:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    root = f".{ptype}"

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    wraps = base["label"].get("@wraps")
    root_decl = {"display": "flex" if wraps else "inline-flex", "align-items": "center", "text-decoration": "none",
                 "cursor": "pointer", "white-space": "normal" if wraps else "nowrap", "max-width": "100%", **clean(base["box"])}
    t = transition(ptype, lookup, ["background", "outline"])
    if t:
        root_decl["transition"] = t
    css.append(block(root, root_decl))
    label_decl = {"min-width": "0", **({"overflow-wrap": "anywhere"} if wraps else {"overflow": "hidden", "text-overflow": "ellipsis"}),
                  **clean(base["label"])}
    t = transition(ptype, lookup, ["color"])
    if t:
        label_decl["transition"] = t
    css.append(block(f"{root} .label", label_decl))
    icon_decl = {"flex": "none", "fill": "currentColor", **clean(base["icon"])}
    if base["icon"]:
        t = transition(ptype, lookup, ["color"])
        if t:
            icon_decl["transition"] = t
    css.append(block(f"{root} .icon", icon_decl))

    def sel(variant, state):
        mod = f"{root}--{variant}" if variant else root
        real = {"default": mod, "hover": f"{mod}:hover:where(:not(.is-settled)):where(:not(.is-disabled)):where(:not([aria-disabled=true]))",
                "active": f"{mod}:active", "focus": f"{mod}:focus-visible",
                "selected": f"{mod}[aria-current=page]", "disabled": f"{mod}[aria-disabled=true]", "busy": None}[state]
        forced = f"{mod}" + (f".is-{state}" if state != "default" else "")
        return real, forced

    for (variant, state), p in sorted(parts.items(), key=lambda kv: (kv[0][0] != "", kv[0])):
        if (variant, state) == ("", "default"):
            continue
        against = (pick(parts, variant, "default") or base) if state != "default" else base
        real, forced = sel(variant, state)
        for part, suffix in (("box", ""), ("label", " .label"), ("icon", " .icon")):
            d = diff(clean(p[part]), clean(against[part]))
            if state == "disabled" and part == "box":
                d["cursor"] = "not-allowed"
            if not d:
                continue
            if state == "hover":
                css.append(block(f"{forced}{suffix}", d))
                css.append(hover_media(block(f"{real}{suffix}", d)))
            else:
                css.append(block(f"{real}{suffix}, {forced}{suffix}", d))
    text = html.escape(base["label"].get("@label", "Link"))
    tcls = f" {base['label']['@typo'].replace('.', '-')}" if base["label"].get("@typo") else ""

    def markup(name, variant="", selected=False, disabled=False, icon=None, no_icon=False):
        cls = f"{ptype}" + (f" {ptype}--{variant}" if variant else "")
        ic = None if no_icon else icon or (pick(parts, variant, "default") or base)["icon"].get("@icon")
        svg = f"<svg class=\"icon ico\" aria-hidden=\"true\"><use href=\"icons/icons.svg#{ic}\"/></svg>" if ic else ""
        attrs = (" aria-current=\"page\"" if selected else "") + (" aria-disabled=\"true\" tabindex=\"-1\"" if disabled else "")
        return f"<a class=\"{cls}\" href=\"#\"{attrs}><span class=\"label{tcls}\">{html.escape(name)}</span>{svg}</a>"

    def copy_markup(variant, state, shape, rd):
        """A placed copy (the sidebar's menu entries) gets the same markup as the gallery's
        own: `.label` and `.icon`, so the hover, selected and disabled rules reach it. A
        generic rendering of the copy named the icon by its symbol (`ico-menu1`) and the
        rules missed it (2026-11-04). The copy brings its own wording and icon."""
        ico = rd.find(shape, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/")) if rd else None
        name = instance_text(rd, shape, "label") if rd else None
        if name is None and rd:
            # An entry has one text layer and that is its label, whatever it is called: a text
            # layer in Penpot can lose its name to its wording ("A pretty long item"), and the
            # menu came out without words, its entries dead (2026-12-28)
            name = instance_text(rd, shape)
        return markup(name if name is not None else "", variant, selected=state == "selected", disabled=state == "disabled",
                      icon=norm(ico["name"])[4:] if ico else None, no_icon=not ico)
    INSTANCE_MARKUP[ptype] = copy_markup
    if ptype == "nav-menu":
        # the sample icons are the drawn ones (default, hover, selected, disabled frames), so the
        # gallery never names a symbol the sprite no longer has (menu1..3 vanished 2026-11-06)
        def icons_of(variant):
            drawn = [(pick(parts, variant, st) or {}).get("icon", {}).get("@icon") for st in ("default", "selected", "hover", "disabled")]
            fallback = next((i for i in drawn if i), None)
            return [i or fallback for i in drawn]

        def column(variant=""):
            ic = icons_of(variant)
            col = "".join(markup(n, variant, selected=s_, disabled=d_, icon=i) for n, s_, d_, i in
                          ((text, False, False, ic[0]), ("Pipelines", True, False, ic[1]), ("Agents", False, False, ic[2]), ("Archive", False, True, ic[3])))
            # the column is as wide as the drawing, so a filling label has an edge to fill to
            w = round((pick(parts, variant, "default") or base)["box"]["@width"])
            return (f"<div class=\"cell\"><span style=\"display:flex;flex-direction:column;align-items:stretch;width:{w}px;gap:{space_var(lookup, 8)}\">{col}</span>"
                    f"<span class=\"cap typo-meta\">{variant + ': ' if variant else ''}hover; one selected, one disabled</span></div>")
        live = column() + "".join(column(v) for v in variants if v and v != "icon" and variants[v].get("default"))
    elif ptype == "nav-breadcrumb":
        row = markup("Home", no_icon=True) + markup("Pipelines") + markup(text, selected=True)   # the first crumb has no separator
        live = f"<div class=\"cell\"><span style=\"display:inline-flex;gap:{space_var(lookup, 8)}\">{row}</span><span class=\"cap typo-meta\">hover; last one is the page</span></div>"
    elif ptype == "nav-text":   # entries of a list (past chats, past runs): a narrow column, long titles wrap
        col = "".join(markup(n, selected=s_, disabled=d_) for n, s_, d_ in
                      (("Sketch to render, second pass", False, False), (text, True, False),
                       ("A title long enough that it needs more than one line in the sidebar", False, False), ("Archived run", False, True)))
        live = f"<div class=\"cell\"><span style=\"display:flex;flex-direction:column;width:{round(base['box']['@width'])}px\">{col}</span><span class=\"cap typo-meta\">hover; one selected, one disabled, long titles wrap</span></div>"
    else:
        live = (f"<div class=\"cell\"><p class=\"typo-body\" style=\"margin:0;max-width:40ch\">A sentence with {markup(text)} in it, and one that "
                f"{markup('opens elsewhere', 'external')}.</p><span class=\"cap typo-meta\">hover</span></div>"
                f"<div class=\"cell\">{markup('Back to pipelines', 'back')}<span class=\"cap typo-meta\">back</span></div>")
    return "\n".join(c for c in css if c), [("", live)]


def emit_view_tooltip(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """A tooltip: one floating box, <span class=view-tooltip role=tooltip>text</span>. The
    drawing is its look (box, text, width as the maximum); base.js shows one such box
    above any element with data-tooltip on hover, focus or a long press, and the
    motion token motion.view-tooltip.show is the fade. Hidden = opacity 0, a little
    lower; visible = opacity 1, in place."""
    css = []
    states = variants.get("", {})
    if "default" not in states:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []
    frame = states["default"]
    text = rd.find(frame, lambda c: c["type"] == "text")
    b = rd.box(frame, frame["name"])
    for k in list(b):
        if k.startswith("margin-") or k == "min-height":
            b.pop(k)
    root = f".{ptype}"
    tx = rd.text(text, f"{frame['name']}/content") if text else {}
    decl = {"position": "fixed", "z-index": "1000", "box-sizing": "border-box", "max-width": f"{round(frame['width'])}px",
            "pointer-events": "none", "opacity": "0", "visibility": "hidden", "transform": "translateY(4px)",
            **b, **{k: v for k, v in tx.items() if not k.startswith(("@", "margin-"))}}
    t = transition(ptype, lookup, ["show"])
    if t:
        decl["transition"] = t
    css.append(block(root, decl))
    css.append(block(f"{root}.is-visible", {"opacity": "1", "visibility": "visible", "transform": "translateY(0)"}))
    tcls = f" {tx['@typo'].replace('.', '-')}" if tx.get("@typo") else ""
    sample = html.escape(tx.get("@label", "Tooltip"))
    live = (f"<div class=\"cell\"><span style=\"display:inline-flex;gap:{space_var(lookup, 8)}\">"
            f"<button class=\"prim-reset trigger typo-btn\" data-tooltip=\"{sample}\">Hover me</button>"
            f"<button class=\"prim-reset trigger trigger--compact typo-btn\" data-tooltip=\"Short one\">And me</button></span>"
            f"<span class=\"cap typo-meta\">hover, Tab, or hold on a tablet</span></div>")
    # one tooltip element for the whole page, with the drawn typography class
    live += f"<span class=\"{ptype}{tcls}\" role=\"tooltip\" aria-hidden=\"true\"></span>"
    return "\n".join(c for c in css if c), [("", live)]


def emit_consumed(ptype, variants, rd, lookup, siblings):
    """Rows that another emitter reads (select-pulldown-option): nothing of their own."""
    return "", []


# --- components: one generic tree emitter ------------------------------------

KNOWN_TYPES = set()   # every type parsed so far (primitives, then components); see main()
BOARD_FAMILIES = set()   # the families that have a board of their own anywhere in the file (declared_types)


def guest_type(o: dict, family: str) -> bool:
    """Whether a frame on a board of another family is a type of its own that lives there.

    A board holds a family, and a frame of another family on it is a stage (`list.default`
    on comp/setting-row shows the rows in context and is compiled on comp/list). A family
    that has no board anywhere is different: its main components are drawn where they are
    used - the stages of a step (`stage.default.image`, `.text`, ...) beside the steps on
    comp/vocab. Sending them to a board of their own would be a rule about where to draw;
    the name already says what they are. So a main component named <type>.<state> whose
    family owns no board is compiled on the board it stands on."""
    if not (o.get("mainInstance") and o.get("componentRoot")):
        return False
    seg = typename(o.get("name", "")).split(".")
    if len(seg) < 2 or seg[1] not in STATES or seg[0] == family or seg[0].startswith(family + "-"):
        return False
    return not any(seg[0] == fam or seg[0].startswith(fam + "-") for fam in BOARD_FAMILIES)
GROWING = set()  # (type, variant) whose box grows with its text: a drawn height is its minimum
MAIN_TOKENS = {}  # (type, state, variant) -> applied tokens of the drawn state frame; a copy's token counts as an override only when it differs
MAIN_SIZE = {}    # (type, state, variant) -> (width, height) the state frame is drawn at: the shape a placed static-preview keeps
OVERRIDES = []    # every "styled on a copy" finding with ids, for a reset script (dumped when PENPOT_OVERRIDES_JSON is set)
INSTANCE_MARKUP = {}  # type -> markup(variant, state): a control placed inside a component is the
                      # real thing (toggle with its <input>), not a copy of its drawn spans
INSTANCE_TAG = {"static": "span", "trigger": "button", "nav": "a"}


def declared_types(file: dict) -> set:
    """The types drawn anywhere in the file, by their names alone: every frame under a
    prim/<family> or comp/<family> board that is named <family>[-kind].<state>...

    Why: the pages are compiled one after the other, and a copy is recognised by its type
    being known (instance_of). A primitive that holds a copy of a COMPONENT - the mini step
    in a port's fan-in list - was read before the components were parsed: the copy counted
    as a part of the port, and the port wrote the step's rules a second time under its own
    path. Knowing the names beforehand, the port only places the copy."""
    out = set()
    BOARD_FAMILIES.clear()
    for page in file["data"]["pagesIndex"].values():
        for board in page["objects"].values():
            name = norm(board.get("name", ""))
            if board["type"] == "frame" and board.get("parentId") == "00000000-0000-0000-0000-000000000000" \
                    and name.startswith(tuple(prefix for _, prefix, _ in PAGES)):
                BOARD_FAMILIES.add(name.split("/", 1)[1])
    for page in file["data"]["pagesIndex"].values():
        objs = page["objects"]
        for board in objs.values():
            name = norm(board.get("name", ""))
            if board["type"] != "frame" or board.get("parentId") != "00000000-0000-0000-0000-000000000000" \
                    or not name.startswith(tuple(prefix for _, prefix, _ in PAGES)):
                continue
            family = name.split("/", 1)[1]
            queue = list(board.get("shapes", []))   # level by level: the state frame itself comes before a copy of it further in
            while queue:
                o = objs[queue.pop(0)]
                if o["type"] != "frame":
                    continue
                own, sample = typename(o.get("name", "")), None
                if (m := SAMPLE.match(own)):
                    own, sample = typename(m.group(1)), m.group(2)
                seg = own.split(".")
                if len(seg) >= 2 and seg[1] in STATES and (seg[0] == family or seg[0].startswith(family + "-") or guest_type(o, family)):
                    out.add(seg[0])
                    if not sample:   # what the main carries, so that a copy's same token is no override (see read_tree)
                        MAIN_TOKENS.setdefault((seg[0], seg[1], ".".join(seg[2:])), o.get("appliedTokens") or {})
                        MAIN_SIZE.setdefault((seg[0], seg[1], ".".join(seg[2:])), (o.get("width"), o.get("height")))
                queue.extend(o.get("shapes", []))
    return out


def instance_of(shape: dict):
    """(type, state, variant) when a child names a compiled primitive or component
    (`static-badge.default.blue`, `list-row.default`), else None. Its own CSS applies;
    the parent only places it. The name is the address, as for boards, states and
    parts: a library instance, a copy and the original state frame itself (see
    parse_states) all count. A content sample in the name (`list-row.default
    (no media)`) is content: the instance carries what it shows, no state."""
    if shape["type"] != "frame":
        return None
    name = typename(shape.get("name", ""))
    role, param = part_name(name)
    if param and role in KNOWN_TYPES and (shape.get("componentId") or shape.get("shapeRef")):
        # a row of a form that is a copy of its kind, named with the parameter it sets and
        # without a state: `row-text-fourth (seed)`, `row-slider-third (strength=0.9)`. The
        # bracket is content, like a sample, and the copy shows the default state. Only a
        # real copy counts: a plain frame of that name is drawn where it stands and is
        # written there (and reported, see read_tree). Asked before the sample below: a
        # bracket with one word reads as a sample too, and a sample needs a state.
        return role, "default", ""
    if (m := SAMPLE.match(name)):
        name = typename(m.group(1))
    elif param:
        name = role   # `row-slider-third.default (strength=0.9)`: the name Penpot gave the copy, with a start
    seg = name.split(".")
    if seg[0] not in KNOWN_TYPES or len(seg) < 2:
        return None
    return seg[0], seg[1], ".".join(seg[2:])


PIXEL_GRID = {}   # shape id of a sized pixel icon -> its grid (w, h), set by name_icon_copies


def name_icon_copies(file: dict) -> None:
    """An icon copy is told by its component, not by its name.

    The compiler finds a mark by the name `ico/<name>`; that is the main's name on
    page 04 icons. A copy keeps the name it had when it was placed, and Penpot does
    not rename copies when the main moves into the `ico` folder or is renamed - so a
    `library` placed before its main became `ico / library` stayed `library`, and the
    Library entry of the sidebar lost its icon (2026-11-06). Every copy of a component
    whose path is `ico` is renamed here, in memory, before any page is read.

    A pixel animation is one icon in several sizes, `ico / loader / 2x`: a pixel of the
    grid is 2 px (pixel_icon.py). All of them are the icon `loader`, the size is
    the copy's own; PIXEL_GRID keeps the grid for the finding in mark_of."""
    comps = file.get("data", {}).get("components") or {}
    icons = {cid: c["name"] for cid, c in comps.items() if c.get("path") == "ico" and c.get("name")}
    everything = {i: o for pg in file["data"]["pagesIndex"].values() for i, o in pg["objects"].items()}
    sized = {}   # component id -> (icon, grid width, grid height)
    for cid, c in comps.items():
        m = pixel_icon.SIZE_NAME.fullmatch(norm(f"{c.get('path') or ''}/{c.get('name') or ''}"))
        main = everything.get(c.get("mainInstanceId"))
        if m and main:
            sized[cid] = (m[1], round(main["width"] / int(m[2])), round(main["height"] / int(m[2])))
    for pg in file["data"]["pagesIndex"].values():
        for o in pg["objects"].values():
            if o.get("componentId") in sized:
                name, gw, gh = sized[o["componentId"]]
                o["name"] = f"ico/{name}"
                PIXEL_GRID[o["id"]] = (gw, gh)
                continue
            cname = icons.get(o.get("componentId"))
            if cname and not norm(o.get("name", "")).startswith("ico/"):
                o["name"] = f"ico/{cname}"


EXPANDER_KIND = "expanderKind"   # set in memory by name_expander_kinds, never in Penpot


def name_expander_kinds(file: dict) -> None:
    """A component can be an expander, and its name says so: `<kind>-expander.<state>.open`
    and `<kind>-expander.<state>.closed` with the parts header and content (the settings of
    a gate: `setting-expander.default.open`). It is read as the expander it is: the look of
    header and chevron comes from the primitive, the content is its own, and the kind stays
    as a class. The closed drawing shows no content, so it takes the content of the open
    main of its kind: one expander, drawn twice. A board places the copy it wants to show
    and swaps it for the other; no hull, no detached frame, no hidden layer (user
    2026-11-27: the rule lives in the name, not in the nesting)."""
    pages = file["data"]["pagesIndex"].values()

    def kind_of(o):
        seg = typename(o.get("name", "")).split(".")
        if o.get("type") == "frame" and len(seg) == 3 and seg[0].endswith("-expander") and seg[0] != "view-expander" and seg[2] in ("open", "closed"):
            return seg
        return None

    def part(objs, o, name):
        return next((objs[k] for k in o.get("shapes", []) if k in objs and objs[k].get("name") == name), None)

    def content_of(objs, o):
        """What the expander folds: the part named content, or - an expander whose content is
        laid out in columns (form-expander: header and cols) - the part named cols. That one
        IS the content then: it is read under that name, its columns are what it holds."""
        content = part(objs, o, "content")
        if content is None and (cols := part(objs, o, "cols")) is not None:
            cols["name"] = "content"
            content = cols
        return content

    opens = {}   # (kind, state) -> (objects of its page, the content of the open main)
    for pg in pages:
        for o in pg["objects"].values():
            seg = kind_of(o)
            if seg and seg[2] == "open" and o.get("mainInstance"):
                content = content_of(pg["objects"], o)
                if content is not None:
                    opens[(seg[0], seg[1])] = (pg["objects"], content)

    def lend(src, dst, oid):   # the subtree of oid, readable from another page
        if oid in src and oid not in dst:
            dst[oid] = src[oid]
            for k in src[oid].get("shapes", []):
                lend(src, dst, k)

    for pg in pages:
        objs = pg["objects"]
        for o in list(objs.values()):
            seg = kind_of(o)
            if not seg:
                continue
            content = content_of(objs, o)
            if part(objs, o, "header") is None or content is None:
                continue   # named like an expander, built like something else: its own findings follow
            source = opens.get((seg[0], seg[1])) or opens.get((seg[0], "default"))
            if seg[2] == "closed" and not content.get("shapes") and source:
                for k in source[1].get("shapes", []):
                    lend(source[0], objs, k)
                content["shapes"] = list(source[1].get("shapes", []))
            o[EXPANDER_KIND] = seg[0]
            o["name"] = f"view-expander.{seg[1]}.{seg[2]}"


def instance_text(rd, shape: dict, *roles: str) -> str | None:
    """The text of the copy's first text layer named one of `roles` (a copy may override
    the main component's wording), or any text when no role is named."""
    for role in roles or (None,):
        t = rd.find(shape, lambda c: c["type"] == "text" and (role is None or c.get("name") == role)) if rd else None
        if t:
            return text_of(t.get("content"))
    return None


def instance_classes(shape: dict) -> str:
    """`static-divider static-divider--faint` for an instance named static-divider.default.faint."""
    ptype, state, variant = instance_of(shape)
    return ptype + (f" {ptype}--{variant}" if variant else "") + (f" is-{state}" if state != "default" else "")


def instance_markup(shape: dict, inner: str, disabled: bool = False, rd: "Reader" = None) -> str:
    ptype, state, variant = instance_of(shape)
    if ptype in INSTANCE_MARKUP:   # a control or an expander: its emitter's working markup, in the drawn variant/state
        return INSTANCE_MARKUP[ptype](variant, "disabled" if disabled else state, shape, rd)
    cls = ptype + (f" {ptype}--{variant}" if variant else "") + (f" is-{state}" if state != "default" else "")
    tag = INSTANCE_TAG.get(ptype.split("-")[0], "div")
    return f'<{tag} class="{cls}"{slot_attrs(rd, shape)}>{inner}</{tag}>'


ALIGN = {"start": "flex-start", "end": "flex-end", "center": "center", "stretch": "stretch",
         "space-between": "space-between", "space-around": "space-around", "space-evenly": "space-evenly"}


def css_class(role: str) -> str:
    # An underscore stays: it is a letter of a class name, and a component's own rules and
    # its markup write the type as it is named (`.row-trigger-full_compact`). Turned into a
    # hyphen here, the rule that PLACES such a component in another one named a class no
    # element has (`... > .row-trigger-full-compact`), and the row kept the width it has
    # on its own: Send was cut off in the feedback form (2026-12-19).
    return re.sub(r"[^a-z0-9_]+", "-", role.lower()).strip("-") or "part"


def line_px(typo: str | None, lookup: dict) -> float | None:
    """Pixel height of one line of a typography token, for line budgets."""
    v = (lookup.get(typo or "") or {}).get("$value") or {}
    try:
        # not rounded: a box that holds several lines was drawn with Penpot's own line, and
        # the budget counts how many of those fit in it
        return float(resolve(v.get("fontSizes"), lookup)) * float(v.get("lineHeights"))
    except (TypeError, ValueError):
        return None


def frame_layout(rd: Reader, frame: dict, label: str) -> dict:
    """The flex settings of a frame as CSS: direction, gap, alignment, wrap."""
    if frame.get("layout") != "flex":
        if frame.get("layout"):
            rd.findings.append(f"{label}: {frame['layout']} layout is not compiled yet, only flex")
        return {}
    tok = frame.get("appliedTokens") or {}
    css = {"display": "flex", "flex-direction": frame.get("layoutFlexDir") or "row"}
    gap = frame.get("layoutGap") or {}
    # Without wrap the children form one line, so only the gap along the flow does anything.
    # Penpot keeps the other one from an earlier direction and hides its field: not compiled.
    along = "rowGap" if css["flex-direction"].startswith("column") else "columnGap"
    for key, prop in (("rowGap", "row-gap"), ("columnGap", "column-gap")):
        if frame.get("layoutWrapType") != "wrap" and key != along:
            continue
        value = round(gap.get(key, 0) or 0)
        if tok.get(key):
            css[prop] = var(tok[key])
        elif value:
            css[prop] = f"{value}px"
            rd.findings.append(f"{label}: {prop} {value}px without a space.* token")
    css["align-items"] = ALIGN.get(frame.get("layoutAlignItems") or "start", "flex-start")
    justify = frame.get("layoutJustifyContent") or "start"
    if css["flex-direction"].endswith("-reverse"):
        # Penpot packs visually (row-reverse + end = the right edge); CSS packs along the
        # reversed axis (row-reverse + flex-end = the left edge). Swap so the drawing wins.
        justify = {"start": "end", "end": "start"}.get(justify, justify)
    css["justify-content"] = ALIGN.get(justify, "flex-start")
    if frame.get("layoutWrapType") == "wrap":
        css["flex-wrap"] = "wrap"
    return css


def item_sizing(shape: dict, parent: dict, root: bool = False) -> dict:
    """Flex-element sizing of a child in its parent's axes: fill = take the space,
    auto = own content, fix = the drawn size (geometry, no token). The root takes
    its width from the container; a hug root keeps its own height, a fix root
    stretches with the row (the container decides, like the width)."""
    column = (parent.get("layoutFlexDir") or "column").startswith("column")
    # Penpot writes no sizing for a flex child left at its default, and that default is
    # "fix": the drawn size is the size (a header 80 high keeps its 80)
    hs, vs = shape.get("layoutItemHSizing") or "fix", shape.get("layoutItemVSizing") or "fix"
    # a fixed size that carries a sizing token (the height of a form's row: row.md) is that
    # token, so every row follows when the token changes; without one it is the drawn number
    tok = shape.get("appliedTokens") or {}
    css = {"min-width": "0"}
    if root:
        css["align-self"] = "start" if vs == "auto" else "stretch"
        return css
    css.update({"flex": "0 0 auto", "min-height": "auto"})   # every mode states both, so a variant can switch by diff
    # fill across the axis: `width/height: auto` too, or an instance keeps the fixed
    # size of its own primitive (a 500 px divider stays 500 px in a wider list)
    if hs == "fill":
        css.update({"align-self": "stretch", "width": "auto"} if column else {"flex": "1 1 0", "width": "auto"})
    elif hs == "fix" and shape["type"] == "frame":
        css["width"] = var(tok["width"]) if tok.get("width") else f"{round(shape['width'])}px"
    if vs == "fill":
        css.update({"flex": "1 1 auto", "min-height": "0"} if column else {"align-self": "stretch", "height": "auto"})
    elif vs == "fix" and shape["type"] == "frame":
        css["height"] = var(tok["height"]) if tok.get("height") else f"{round(shape['height'])}px"
        if not column:
            # a fixed height in a row cannot stretch: the parent's align-items places it
            # (a 17 px switcher centred in an 80 px header), so the type's own
            # `align-self: stretch` (a fix root) must not pin it to the top
            css["align-self"] = "auto"
    if hs == "fix" and shape["type"] == "frame" and column and "align-self" not in css:
        css["align-self"] = "auto"   # the same across a column: a fixed width sits where align-items says
    # the flex element's limits (Penpot: min/max width and height) are geometry, like a
    # fixed size: a content column that fills but never grows past 760 px
    for key, prop in (("layoutItemMaxW", "max-width"), ("layoutItemMinW", "min-width"), ("layoutItemMaxH", "max-height"), ("layoutItemMinH", "min-height")):
        if shape.get(key):
            css[prop] = f"{round(shape[key])}px"
    if shape.get("layoutItemMaxW") and hs == "fill":
        css["width"] = "100%"   # fill up to the limit; `auto` would shrink a centred item to its content
    # the element's own alignment across the axis (Penpot: align self) beats the parent's -
    # unless the element fills that axis with no limit: a fill stretches in Penpot whatever
    # the alignment says, and `align-self: center` on an auto width would shrink it to its
    # content (the flows' runs view read 760 instead of 956, 2026-11-11). With a limit the
    # width is 100% up to it (above), and the alignment places the box.
    own = shape.get("layoutItemAlignSelf")
    cross_fill = (hs == "fill" and not shape.get("layoutItemMaxW")) if column else (vs == "fill" and not shape.get("layoutItemMaxH"))
    if own and own != "auto" and not cross_fill:
        css["align-self"] = ALIGN.get(own, own)
    return css


def text_align(shape: dict) -> str | None:
    """The alignment of a text's first paragraph (root > paragraph-set > paragraph)."""
    node = shape.get("content") or {}
    while isinstance(node, dict) and node.get("type") != "paragraph":
        kids = node.get("children") or []
        node = kids[0] if kids else None
    return node.get("textAlign") if isinstance(node, dict) else None


def text_flow(rd: Reader, shape: dict, parent: dict, label: str, lookup: dict) -> dict:
    """How a text part behaves when the content is longer than drawn (module doc).
    Every mode sets the same properties, so a variant can switch modes by diff."""
    grow = shape.get("growType")
    mode = "fill" if shape.get("layoutItemVSizing") == "fill" else {"auto-height": "grow", "auto-width": "line"}.get(grow, "budget")
    css = item_sizing(shape, parent)
    # the paragraph's alignment is the drawn one (the leaf below it keeps a stale `left`).
    # Only a non-left alignment is written: left stays unsaid, because texts inside a
    # button inherit their place today and the gallery check measures boxes, not where
    # the glyphs sit - a blanket `left` could move labels unseen. The price: a state
    # cannot switch a centred text back to left by diff.
    # An auto-width text has no room to align in: Penpot draws it from its left edge
    # whatever the paragraph says (the vocab's header name: `center`, drawn left).
    align = text_align(shape) if grow != "auto-width" else None
    if align in ("center", "right", "justify"):
        css["text-align"] = align
    neutral = {"display": "block", "overflow": "visible", "white-space": "normal", "text-overflow": "clip",
               "-webkit-box-orient": "vertical", "-webkit-line-clamp": "none"}
    if mode == "grow":
        css.update(neutral)
        # a text that grows in height has a width to wrap at: the container's (fill) or
        # the drawn one. item_sizing leaves a text's "fix" alone - on an auto-width text
        # it means nothing - but here it is the column the text was drawn in (the 50 px
        # key column of the vocab's settings table, which else hugs each label)
        # It is written as the least width, not the width: a box that sits tight on its
        # text (a list title, 54 px around 53 px of glyphs) would wrap in a browser whose
        # font runs one pixel wider, and telling tight from roomy needs Penpot's text
        # measures (position-data), which the file does not carry while the editor
        # re-measures (seen 2026-11-18: the rule came and went between two runs). Never
        # wider than the container, so a narrow screen can still shrink it (in a parent
        # that hugs, the percentage has nothing to refer to and the text hugs as before).
        if (shape.get("layoutItemHSizing") or "fix") == "fix":
            css["min-width"] = f"min({round(shape['width'])}px, 100%)"
        return css
    lines = 1
    if mode in ("fill", "budget"):
        per = line_px((shape.get("appliedTokens") or {}).get("typography"), lookup)
        if per:
            raw = shape["height"] / per
            lines = max(1, round(raw))
            if abs(raw - lines) > 0.2:
                rd.findings.append(f"{label}: height {round(shape['height'])}px is {raw:.1f} lines; budget rounded to {lines}")
        else:
            rd.findings.append(f"{label}: no typography token, the line budget falls back to one line")
    if lines == 1:
        css.update({**neutral, "overflow": "hidden", "white-space": "nowrap", "text-overflow": "ellipsis"})
    else:
        css.update({**neutral, "display": "-webkit-box", "overflow": "hidden", "-webkit-line-clamp": str(lines)})
    # A text that fills the height of a row and is set to the middle or the bottom of its box
    # (Penpot: align middle / bottom): the box has no paint, so it need not be as high as the
    # row. It hugs its lines and takes the place in the row that the text has in its box -
    # a label on the middle line of a 50 px form row. Stretched, the text stood at the top
    # edge, whatever Penpot showed (user 2026-11-28).
    valign = (shape.get("content") or {}).get("verticalAlign") or shape.get("verticalAlign")
    if mode == "fill" and valign in ("center", "bottom") and not (parent.get("layoutFlexDir") or "column").startswith("column"):
        css.update({"align-self": "center" if valign == "center" else "flex-end", "height": "auto"})
    return css


def sorted_children(rd: Reader, frame: dict, with_hidden: bool = False) -> list[dict]:
    """Children in visual order: Penpot stores flex children bottom-up, so the
    geometry along the parent's axis is the truth. A hidden layer (eye off) is
    left out unless asked for: read_tree and render_tree want it, because the
    eye is a drawn rule - `display: none` here, shown again in the state that
    switches the eye on (alpha.zero is the other thing: transparent, keeps its room)."""
    column = (frame.get("layoutFlexDir") or "column").startswith("column")
    kids = [c for c in rd.children(frame) if c["type"] in ("frame", "text") and (with_hidden or not c.get("hidden"))]
    if frame.get("layout") == "flex":
        # a flex frame's flow IS its layer order, last layer first (checked against the
        # geometry of 139 frames, no exception): a hidden layer has no fresh geometry,
        # so the layer order is the one truth that holds for it too
        kids.reverse()
        return kids
    kids.sort(key=lambda c: c["y"] if column else c["x"])
    if (frame.get("layoutFlexDir") or "").endswith("reverse"):
        kids.reverse()
    return kids


def shadow_as_filter(css: dict, frame: dict) -> dict:
    """A frame without fill casts the shadow of what is inside it (Penpot draws it
    so): box-shadow would halo the invisible box, filter: drop-shadow() halos the
    content. Every shadow token has a -filter twin in tokens.css."""
    tok = frame.get("appliedTokens") or {}
    filled = tok.get("fill") or color_of(frame.get("fills") or [])
    if tok.get("shadow") and not filled:
        css["box-shadow"] = "none"
        css["filter"] = var(tok["shadow"] + "-filter")
    return css


API = None   # the Penpot client of this run, for sample pictures
MEDIA_DIR = os.path.join(UI, "gallery-media")   # gitignored: the designer's sample pictures, content not design


def sample_picture(api, frame: dict) -> str | None:
    """The picture drawn into an image slot, pulled from Penpot once and shrunk, so
    the gallery shows a real photo behind badges and scrims. Returns the path
    relative to the gallery page, or None when nothing could be fetched."""
    img = next((x["fillImage"] for x in (frame.get("fills") or []) if x.get("fillImage")), None)
    if not img or not api:
        return None
    os.makedirs(MEDIA_DIR, exist_ok=True)
    out = os.path.join(MEDIA_DIR, f"{img['id']}.jpg")
    if not os.path.exists(out):
        try:
            import io
            import urllib.request
            from PIL import Image
            req = urllib.request.Request(f"{api.base}/assets/by-file-media-id/{img['id']}", headers={"Authorization": f"Token {api.token}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                im = Image.open(io.BytesIO(r.read())).convert("RGB")
            im.thumbnail((640, 640))
            im.save(out, "JPEG", quality=82)
        except Exception as exc:   # noqa: BLE001 - a missing picture must never stop the compile
            print("  sample picture skipped:", exc)
            return None
    return f"gallery-media/{img['id']}.jpg"


def image_slot(css: dict, frame: dict) -> bool:
    """A frame with an image fill is a media slot: the picture is content, not design,
    so the gallery shows a black area (as every stage has, user 2026-12-23) with the drawn aspect ratio and the
    application drops its <img> in (object-fit: cover). Children are laid over it."""
    if not any(x.get("fillImage") for x in (frame.get("fills") or [])):
        return False
    ratio = f"{round(frame['width'])} / {round(frame['height'])}"
    css.update({"background": var("color.gray.00"), "aspect-ratio": ratio, "overflow": "hidden", "position": "relative"})
    fit = slot_fit(frame)
    if fit == "ratio":
        # the slot takes the shape of what it shows (user 2026-11-18: generated media is
        # never cropped and never reshaped): the application sets --media-ratio from the
        # medium, the drawn ratio is the placeholder; the height follows the width
        css["aspect-ratio"] = f"var(--media-ratio, {ratio})"
        css["height"] = "auto"
    return True


def slot_fit(frame: dict) -> str:
    """How a media slot holds its picture, as drawn: the proportion lock on the slot =
    the slot follows the medium's ratio; else the picture fills the box and is cropped
    (a card). The third way - the whole picture inside a fixed box - is drawn as a box
    around a ratio slot (fitted_slot)."""
    return "ratio" if frame.get("proportionLock") else "cover"


def fitted_slot(rd: "Reader", frame: dict) -> dict | None:
    """The picture a box fits into itself, or None. A frame fixed in both axes whose one
    visible child is a ratio slot (image fill + proportion lock) is drawn as "the whole
    picture inside this box, the rest in the box's colour" (static-thumb: a square on
    color.gray.00, user 2026-11-18). The box itself becomes the slot - data-fit=contain,
    its own fill behind the picture - and the inner frame is not compiled: a box of the
    medium's ratio cannot be fitted into another box by CSS alone without knowing which
    side binds. A box that hugs (the vocab's stage) follows its slot instead."""
    if frame.get("type") != "frame" or (frame.get("layoutItemHSizing") or "fix") != "fix" or (frame.get("layoutItemVSizing") or "fix") != "fix":
        return None
    kids = [c for c in rd.children(frame) if not c.get("hidden")]
    if len(kids) == 1 and kids[0]["type"] == "frame" and kids[0].get("proportionLock") and any(x.get("fillImage") for x in kids[0].get("fills") or []):
        return kids[0]
    return None


def slot_attrs(rd: "Reader", frame: dict) -> str:
    """The attributes of a box that fits its picture (fitted_slot), with the sample picture
    standing in for the application's <img>; empty for any other frame."""
    slot = fitted_slot(rd, frame) if rd is not None else None
    if slot is None:
        return ""
    pic = sample_picture(API, slot)
    style = f' style="background-image:url({pic});background-size:contain;background-repeat:no-repeat;background-position:center"' if pic else ""
    return f' data-slot="image" data-fit="contain"{style}'


def absolute_of(child: dict, parent: dict, z: int) -> dict:
    """An absolute child (Penpot: the flex item's "absolute" switch) keeps its drawn
    place in its parent; the constraints say which edges it follows when the parent
    resizes: left/right/top/bottom pin one edge, leftright/topbottom stretch between
    two. The parent becomes the containing block (position: relative, set by the
    caller). Offsets are drawn geometry and come as px: Penpot has no position
    tokens, so this is the one place where a literal is the rule (like a gradient's
    inset). z follows the layer order: a later layer lies above an earlier one, and
    every absolute child lies above the flow (the fade over the scrolling content,
    the header over the fade, the dot on its trigger)."""
    def px(v):
        return f"{round(v)}px" if round(v) else "0"
    x, y = child["x"] - parent["x"], child["y"] - parent["y"]
    right, bottom = parent["width"] - (x + child["width"]), parent["height"] - (y + child["height"])
    css = {"position": "absolute", "z-index": str(z), "margin": "0"}
    h, v = child.get("constraintsH") or "left", child.get("constraintsV") or "top"
    if h == "right":
        css["right"] = px(right)
    elif h == "leftright":
        css.update({"left": px(x), "right": px(right), "width": "auto"})
    elif h == "center":
        css.update({"left": "50%", "margin-left": px(-child["width"] / 2)})
    else:
        css["left"] = px(x)
    if v == "bottom" and round(y + child["height"]) == 0:
        # drawn to end exactly on the parent's top edge: it hangs above the parent and
        # follows it when the parent grows (the fade over a composer that gets taller)
        css["bottom"] = "100%"
    elif v == "bottom":
        css["bottom"] = px(bottom)
    elif v == "top" and round(y) == round(parent["height"]):
        css["top"] = "100%"   # the mirror: drawn to start on the parent's bottom edge
    elif v == "topbottom":
        css.update({"top": px(y), "bottom": px(bottom), "height": "auto"})
    elif v == "center":
        css.update({"top": "50%", "margin-top": px(-child["height"] / 2)})
    else:
        css["top"] = px(y)
    return css


COLUMN = re.compile(r"col-(\d+)$")


def column_share(rd: Reader, shape: dict, parent: dict, role: str, label: str) -> dict:
    """A frame named `col-<n>` in a row takes n shares of the row: `col-1` beside `col-2`
    is a third and two thirds, two `col-1` are halves, at any width of the row.

    Penpot has no weights: "fill" gives equal shares, and a third can only be drawn as a
    fixed number of pixels that is a third at one width of the step and at no other. So
    the share is in the name, where the layer tree shows it, and the drawn width is only
    the picture of it. A drawing that says something else than the name is reported."""
    m = COLUMN.match(role)
    if not m or (parent.get("layoutFlexDir") or "column").startswith("column"):
        return {}
    share = int(m.group(1)) or 1
    columns = [(c, COLUMN.match(typename(c.get("name")) or "")) for c in sorted_children(rd, parent)]
    columns = [(c, int(k.group(1)) or 1) for c, k in columns if k]
    if len(columns) == len(sorted_children(rd, parent)):   # a row of columns only: the drawing can be checked
        room = sum(c["width"] for c, _ in columns)
        meant = room * share / sum(n for _, n in columns)
        if abs(shape["width"] - meant) > max(8, 0.1 * meant):
            rd.findings.append(f"{label}: named {role} ({share} of {sum(n for _, n in columns)} shares, about {round(meant)}px here) "
                               f"but drawn {round(shape['width'])}px wide; the name decides - draw it to match, or rename it")
    return {"flex": f"{share} 1 0", "min-width": "0", "width": "auto"}


def painted_by_rect(rd: Reader, frame: dict) -> dict:
    """A frame without paint around one rect (a fade: the gradient is the rect, the frame
    places it) with the rect's paint as its own: the rect is the frame's background. Any
    other frame comes back as it is."""
    kids = rd.children(frame)
    if (frame.get("fills") or []) or len(kids) != 1 or kids[0]["type"] != "rect" or not (kids[0].get("fills") or []):
        return frame
    rtok = kids[0].get("appliedTokens") or {}
    return {**frame, "fills": kids[0]["fills"],
            "appliedTokens": {**(frame.get("appliedTokens") or {}), **({"fill": rtok["fill"]} if rtok.get("fill") else {})}}


def read_tree(rd: Reader, frame: dict, label: str, lookup: dict, path: tuple = ()) -> dict:
    """{path: {"kind", "css", "shape"}} for every part below a state frame, by role."""
    out = {}
    if fitted_slot(rd, frame) is not None:   # the box is the slot; its inner frame is not compiled
        return out
    siblings = sorted_children(rd, frame, with_hidden=True)
    # Columns of one name side by side (two `col-1` in a row): each is read under its own
    # place first (`col-1@2`), and told_apart() below gives them one selector again where
    # they are drawn alike. Only columns: their name is their share and cannot say more. Any
    # other layers of one name are a repeat (the rows of a list, which grows at run time and
    # must not be addressed by place) and share one selector; where they differ, a finding
    # asks for names
    own_roles = [part_name(c.get("name"))[0] or c["type"] for c in siblings if not instance_of(c)]
    twins = {}   # role -> the paths of its layers, in order
    for position, ch in enumerate(siblings, 1):
        role = part_name(ch.get("name"))[0] or ch["type"]   # without the bracket that names a parameter
        inst = instance_of(ch)
        if inst:          # keyed by type: which colour or state the sample shows is content
            role = inst[0]
        p = path + (role,)
        same_role = None
        if not inst and own_roles.count(role) > 1 and COLUMN.match(role):
            p = path + (f"{role}@{position}",)
            twins.setdefault(role, []).append(p)
        elif not inst:
            same_role = out.get(p)   # a repeat is fine, a differently drawn second one is reported below
        plabel = f"{label}/{'/'.join(p)}"
        if not inst and css_class(role) == css_class(label.split(".")[0].split("/")[0]):
            # a part named like its component shares the root's class: the root's fill and
            # frame would land on the part (seen on form/form, 2026-10-31)
            rd.findings.append(f"{plabel}: part is named like its component and inherits the root's rules; name it by its role (body, columns, ...)")
        elif not inst and role in KNOWN_TYPES:
            # a part named like ANOTHER type carries that type's class: its rules reach in
            # (`.form > .header` clipped the glow of the dot in a vocab's `form` part,
            # 2026-11-18; `card-media` as a vocab's picture field took the card's rules)
            rd.findings.append(f"{plabel}: part is named like the type '{role}' and takes that type's rules; name it by its role (panel, stage, ...)")
        if ch["type"] == "text":
            css = rd.text(ch, plabel)
            if role.strip() == css.get("@label", "").strip():
                rd.findings.append(f"{plabel}: text layer is named after its content; name it by its role")
            css.update(text_flow(rd, ch, frame, plabel, lookup))
            out[p] = {"kind": "text", "css": css, "shape": ch}
        elif instance_of(ch):                  # a primitive placed here: its own CSS, the parent only places it
            tok = ch.get("appliedTokens") or {}
            if instance_of(ch)[0] == "view-expander" and (ch.get("layoutItemVSizing") or "fix") == "fix":
                # An expander is as high as what it shows: a height of its own would keep it
                # from unfolding. Penpot sets a copy to "fix" on its own (when the main's
                # height changes, when a frame is drawn around it), so the board is not
                # asked: a placed expander always takes its height from its content. No
                # finding: nobody can keep Penpot from doing it, and nothing is wrong after.
                ch = {**ch, "layoutItemVSizing": "auto"}
            css = item_sizing(ch, frame)
            # A variant drawn NARROWER than its type at a fixed width keeps that width under a
            # doubled class (`.list-row.list-row--source { width: 478px }`, see emit_component),
            # so that a compact variant beats the placement of its container. Where the copy
            # itself is set to fill, the container has the say after all: the placement is
            # keyed by type AND variant (`.list > .list-row.list-row--source`), which outranks
            # the doubled class. Before, the rows of list.default.source stopped 22 px short
            # of the list's right edge (user 2026-12-04)
            inst_v = instance_of(ch)
            home = rd.all.get(ch.get("shapeRef")) or {}
            drawn = MAIN_SIZE.get((inst_v[0], "default", inst_v[2]))
            base = MAIN_SIZE.get((inst_v[0], "default", inst_v[2].split(".")[0])) if "." in inst_v[2] else None
            base = base or MAIN_SIZE.get((inst_v[0], "default", ""))
            # (only for a direct child of the root: a placement further in carries three classes
            # or more and outranks the doubled class as it is)
            if inst_v[2] and not path and ch.get("layoutItemHSizing") == "fill" and (home.get("layoutItemHSizing") or "fix") == "fix" \
                    and drawn and base and drawn[0] and base[0] and round(drawn[0]) < round(base[0]):
                p = path + (f"{inst_v[0]}.{inst_v[2]}",)
                plabel = f"{label}/{'/'.join(p)}"
            upright = abs((ch.get("rotation") or 0) % 180 - 90) < 1
            if upright:
                # turned by a quarter (a divider standing upright in a row): Penpot keeps the
                # shape's own width and height and says "rotated"; CSS has no such thing in a
                # flex flow, so the axes swap - the drawn thickness becomes the width, the
                # length follows the parent's sizing (fill = stretch, set by item_sizing)
                css["width"] = f"{round(ch['height'])}px"
                if ch.get("layoutItemVSizing") != "fill":
                    css["height"] = f"{round(ch['width'])}px"
            if "height" not in css:   # a primitive's own min-height (a 40 px trigger) must survive the placement
                css.pop("min-height", None)
            margin = ch.get("layoutItemMargin") or {}
            for key, side in MARGINS.items():
                if tok.get(key):
                    css[f"margin-{side}"] = var(tok[key])
                elif margin.get(key):
                    css[f"margin-{side}"] = f"{round(margin[key])}px"
                # A margin on a copy is how a copy is placed (user 2026-11-28): it is compiled
                # and not reported. Not even the missing token is: Penpot drops a copy's token
                # links when the main syncs (penpot/penpot#12294), the bare number stays, and
                # nobody can keep the token there.
            # a copy may override its padding (a message indented in a thread by p4) or its
            # opacity (a loader faded by alpha.zero until a state shows it): only a token that
            # differs from the drawn state frame's is an override and goes on the placement rule
            main = MAIN_TOKENS.get((inst[0], inst[1], inst[2])) or MAIN_TOKENS.get((inst[0], "default", inst[2])) or {}
            for key, side in SIDES.items():
                if tok.get(key) and tok.get(key) != main.get(key):
                    css[f"padding-{side}"] = var(tok[key])
            if tok.get("opacity") and tok.get("opacity") != main.get("opacity"):
                css["opacity"] = var(tok["opacity"])
            for k in ("width", "height"):
                # a copy may resize a hull whose MAIN carries its size as a token (a bigger dot);
                # a copy's own size token on a hull the main sizes otherwise (a trigger's iconbox,
                # sized by its mark) is not a resize and stays with the primitive's rule
                if upright:
                    # its axes are swapped: the main's height token is the thickness, here the
                    # width, and the length stays the copy's own (the sidebar's edge line was
                    # 2 px long once the divider's height had a token, 2026-12-28)
                    if k == "width" and main.get("height"):
                        css["width"] = var(tok.get("height") or main["height"])
                    continue
                if main.get(k):
                    css.pop(k, None)   # the primitive's own rule sizes it; a drawn px here would freeze the token
                    if tok.get(k) and tok.get(k) != main.get(k):
                        css[k] = var(tok[k])
            # With the proportion lock a new width token is the whole size, as for an icon
            # (mark_of): Penpot scales the height along but leaves the old height token on
            # the copy (a thumb set to icon.xl in a list row stayed icon.xxl high, 60 x 100)
            if ch.get("proportionLock") and "width" in css and "height" not in css and main.get("width") and main.get("width") == main.get("height"):
                css["height"] = css["width"]
            if inst[0] == "static-preview" and ch.get("layoutItemHSizing") == "fill" and ch.get("layoutItemVSizing") != "fill":
                # The field that shows a result keeps a shape, not a height (user 2026-12-04):
                # placed to fill the width, its height follows the width. The shape is the one
                # the primitive itself is drawn in (a square), not the copy's: a copy that fills
                # is as wide as its frame happens to be pulled, and Penpot cannot hold a ratio in
                # a flex layout, so the copy's height says nothing. The application sets
                # --media-ratio from the format chosen in the form, as it does for a media slot.
                w, h = MAIN_SIZE.get((inst[0], "default", inst[2])) or MAIN_SIZE.get((inst[0], "default", "")) or (ch.get("width"), ch.get("height"))
                css["aspect-ratio"] = f"var(--media-ratio, {round(w)} / {round(h)})" if w and h else "var(--media-ratio, 1 / 1)"
                css["height"] = "auto"
                css["width"] = "auto"   # not the primitive's own (a token on the main): the place gives the width
            if (inst[0], inst[2]) in GROWING and "height" in css:   # a textarea drawn taller starts there and grows on
                css["min-height"] = css.pop("height")
            elif (inst[0], inst[2]) in GROWING and ch.get("layoutItemVSizing") == "auto":
                # drawn hug: as tall as its text, one line to start with, not the primitive's
                # drawn minimum (the prompt field of an open vocab, 2026-11-11)
                css["--field-min"] = "0px"
            # a copy may resize the mark (icon.sm in a message's actions): the primitive reads
            # its mark size as var(--mark-size, <own>), so the placement rule sets the variable
            ico = rd.find(ch, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/"))
            if ico and (ico.get("appliedTokens") or {}).get("width"):
                css["--mark-size"] = var(ico["appliedTokens"]["width"])
            # a copy may colour the mark (user 2026-11-18): the ports of a vocab are muted
            # while it lies there, bright while it matches - the colour says something about
            # the vocab, not about the port, so it is the placement's and not a port state.
            # Only a token counts, and only on the copy's own mark (the icon directly below
            # its root). It is a rule on that one icon, not a variable on the copy: a custom
            # property inherits, and a first try with --mark-color recoloured the icons of
            # everything nested in a copy (sidebar, page, chat; pixel diff 2026-11-18)
            mark_colour = None
            main_ico = rd.all.get(ico.get("shapeRef")) if ico and ico.get("shapeRef") and ico.get("parentId") == ch["id"] else None
            if main_ico is not None:
                # Penpot's own record of "changed on this copy" decides (`touched`): an icon
                # SWAPPED on a copy brings its master's colour along, and that is no
                # recolouring (the action triggers of a chat message)
                own, drawn = mark_fill_token(rd, ico, touched=True), mark_fill_token(rd, main_ico)
                # ... and a swapped icon set to the colour the primitive gives its mark anyway
                # is none either: the same colour as a rule of the placement would only
                # outrank the primitive's hover and press (the chevrons of input-value,
                # user 2026-12-02). So the copy's primitive is asked too, on whatever page it
                # stands: a component's copy has its primitive on another one, and the icon of
                # the chosen menu item stayed dark (2026-12-28)
                home = rd.all.get(ch.get("shapeRef")) or {}
                home_ico = rd.find_far(home, lambda c: c["type"] == "frame" and norm(c.get("name", "")).startswith("ico/")) if home else None
                usual = mark_fill_token(rd, home_ico, far=True) if home_ico else None
                # a static part's rule names the one icon it is drawn with (`> .ico-type-img`):
                # another icon swapped in is not reached by it and needs the colour said here
                if usual and inst[0].startswith("static-") and norm(home_ico["name"]) != norm(ico["name"]):
                    usual = None
                if own and own != drawn and own != usual:
                    mark_colour = var(own)
            # a copy may turn the mark (rotation on the icon copy: the collapse chevron at 180
            # in the folded sidebar): the primitive reads rotate(var(--mark-turn, 0deg)), so
            # the placement rule sets the variable and the variant's diff carries the change
            # Only for types whose primitive reads the variable (the trigger); an expander's or
            # pulldown's turned chevron is that emitter's own business (@rotation)
            turn = round(float(ico.get("rotation") or 0)) % 360 if ico and inst[0] in MARK_TURN else 0
            if turn:
                css["--mark-turn"] = f"{turn}deg"
            # a fade (one painted rect in a frame) runs the way its copy draws it: the same
            # black fade goes down under a header and leftwards at a sidebar's edge. The type
            # reads var(--fade-turn, <the main's angle>), the placement rule sets it
            fade_main = rd.all.get(ch.get("shapeRef")) if ch.get("shapeRef") else None
            if fade_main is not None and painted_by_rect(rd, ch) is not ch:
                def angle(shape):
                    paint = painted_by_rect(rd, shape)
                    fills = paint.get("fills") or [{}]
                    if not fills[0].get("fillColorGradient"):
                        return None
                    m = re.match(r"linear-gradient\((-?[\d.]+deg)", gradient_css(fills[0], lookup, plabel, []))
                    return m.group(1) if m else None
                own, drawn = angle(ch), angle(fade_main)
                if own and own != drawn:
                    css["--fade-turn"] = own
            # a copy may put the mark on the other side of the label (the Settings entry at the
            # sidebar's foot: label left, icon right, while nav-menu draws icon then label): the
            # nav primitive reads order: var(--mark-order, <drawn>), the placement rule sets it
            if ico and (inst[0], inst[2]) in MARK_ORDER:
                label_t = rd.find(ch, lambda c: c["type"] == "text")
                if label_t:
                    side = "-1" if ico["x"] < label_t["x"] else "1"
                    if side != MARK_ORDER[(inst[0], inst[2])]:
                        css["--mark-order"] = side
            # a list repeats one instance (rows between dividers): same type, same placement,
            # one selector - only a differently placed twin is a clash; a twin of another
            # variant (an input next to an input.textarea) is its own box under its variant class
            def undo(k):
                return "0" if k.startswith(("margin-", "padding-")) else "1" if k == "opacity" else "auto"
            if p in out and out[p]["css"] != css:
                twin = instance_of(out[p]["shape"])
                if inst[2] != twin[2]:
                    # the base's selector (`.trigger`) matches the variant's box too: the variant
                    # gets its own key and undoes the base's sizes, whichever of the two came first
                    if inst[2]:
                        for k in out[p]["css"]:
                            css.setdefault(k, undo(k))
                        p = path + (f"{inst[0]}.{inst[2]}",)
                        plabel = f"{label}/{'/'.join(p)}"
                    else:
                        aside = out.pop(p)
                        for k in css:
                            aside["css"].setdefault(k, undo(k))
                        out[path + (f"{inst[0]}.{twin[2]}",)] = aside
                if p in out and out[p]["css"] != css:
                    # Two copies of one type and variant, placed differently (a divider that
                    # fills and one with a margin): the first keeps the type's selector, which
                    # matches both, and this one is told apart by where it stands
                    # (`.static-divider:nth-child(5)`), undoing what the first one says and it
                    # does not. Before, the later copy's placement silently held for both.
                    for k in out[p]["css"]:
                        if not k.startswith(("@", "--")):
                            css.setdefault(k, undo(k))
                    p = path + (f"{role}@{position}",)
                    plabel = f"{label}/{'/'.join(p)}"
            out[p] = {"kind": "instance", "css": css, "shape": ch}
            if mark_colour:   # `.vocab > .static-port-out > .ico`: outranks the primitive's own icon rule
                out[p + ("ico",)] = {"kind": "mark", "css": {"color": mark_colour}, "shape": ico}
            # Anything STYLED on a copy is not compiled: a copy is placed, not styled (CLAUDE.md,
            # Penpot-Writes rule 2; user 2026-11-11: "primitives stay primitives"). Placement is
            # the Flex-element panel (sizing, alignment, margins) plus, at the copy's root, its
            # padding and opacity tokens; everything else (fill, stroke, radius, shadow, type,
            # a margin or padding on an inner part) comes from the main. Penpot shows such an
            # override as if it counted, so each one is a finding that names the way out.
            # The expander's content slot is the copy's own and is read, not compared
            slot_name = "content" if inst[0] == "view-expander" else None
            FLEX_ITEM = {"layoutItemMaxW", "layoutItemMinW", "layoutItemMaxH", "layoutItemMinH"}   # the Flex-element panel
            ROOT_OWN = set(MARGINS) | set(SIDES) | {"opacity", "width", "height"} | FLEX_ITEM
            # a copy nested in a copy (the dot in a list row placed on a screen) owns its size and
            # padding like a root, but its margins are not compiled: nothing reads a nested copy
            NESTED_OWN = set(SIDES) | {"opacity", "width", "height"} | FLEX_ITEM

            def styled(node, main_node, root, mark=False):
                kt, mt = node.get("appliedTokens") or {}, main_node.get("appliedTokens") or {}
                own = ROOT_OWN if root else NESTED_OWN if node.get("componentId") else ({"width", "height"} if norm(node.get("name", "")).startswith("ico/") else set())
                found = []
                for key in sorted(set(kt) | set(mt)):
                    if key in own or kt.get(key) == mt.get(key):
                        continue
                    if mt.get(key) and not kt.get(key):
                        # Penpot drops a copy's token link when the main syncs (penpot#12294); the
                        # main's token still compiles, so a lost link is no override
                        continue
                    found.append(f"{key} {kt.get(key) or 'no token'} (main: {mt.get(key) or 'no token'})")
                if not root:   # an inner part's margin, drawn without a token
                    km, mm = node.get("layoutItemMargin") or {}, main_node.get("layoutItemMargin") or {}
                    for key, side in MARGINS.items():
                        if not kt.get(key) and round(km.get(key) or 0) != round(mm.get(key) or 0):
                            found.append(f"margin-{side} {round(km.get(key) or 0)}px")

                def paint(x):   # the drawn values behind the tokens, for an override drawn by hand
                    return (tuple((f.get("fillColor"), f.get("fillOpacity")) for f in x.get("fills") or [] if not f.get("fillImage")),
                            tuple((s_.get("strokeColor"), s_.get("strokeWidth"), s_.get("strokeStyle")) for s_ in x.get("strokes") or []),
                            tuple(round(x.get(k) or 0) for k in ("r1", "r2", "r3", "r4")),
                            len(x.get("shadow") or []), x.get("layoutFlexDir"))
                if node["type"] != "text" and paint(node) != paint(main_node):
                    labels = ("fill", "stroke", "radius", "shadow", "layout direction")
                    found.extend(what for what, a, b in zip(labels, paint(node), paint(main_node)) if a != b)
                if mark and kt.get("fill"):
                    # a shape of the copy's own mark recoloured with a token is the mark colour
                    # compiled above; a colour drawn by hand stays a finding
                    found = [x for x in found if not x.startswith("fill")]
                if found:
                    where = "root" if root else node.get("name")
                    OVERRIDES.append({"id": node["id"], "main": main_node["id"], "name": node.get("name"), "root": root,
                                      "where": f"{plabel}/{where}", "found": found})
                    rd.findings.append(f"{plabel}/{where}: styled on a copy ({', '.join(found)}) - not compiled; a copy is placed, "
                                       "not styled: colour = a tone of the main, anything else = a variant, rhythm = the container's gap or padding")

            def overrides(node):
                for k in rd.children(node):
                    if k.get("name") == slot_name:
                        continue
                    main_k = rd.all.get(k.get("shapeRef")) if k.get("shapeRef") else None
                    if main_k is not None:
                        styled(k, main_k, root=False, mark=bool(mark_colour) and node["id"] == ico["id"])
                    if k["type"] == "frame":
                        overrides(k)
            main_root = rd.all.get(ch.get("shapeRef")) if ch.get("shapeRef") else None
            if main_root is not None:
                styled(ch, main_root, root=True)
            overrides(ch)
            # A copy's own choice below its root: the eye switched off on one of its parts
            # (the `secondary` block of the menu list in the folded sidebar). The part itself
            # comes from the main (the compiler never reads a copy's structure), the copy
            # only says "not here" - a placement rule on the part, display: none. Twins that
            # differ (two of the menu list's four dividers off in the folded sidebar) are
            # told apart by their position: the markup renders the main's children in this
            # same order, hidden ones included, so `role@n` becomes `.role:nth-child(n)`
            kids = sorted_children(rd, ch, with_hidden=True)

            def kid_role(k):
                kinst = instance_of(k)
                return kinst[0] if kinst else (typename(k.get("name")) or k["type"])
            roles = [kid_role(k) for k in kids]
            for index, kid in enumerate(kids):
                # the main hiding the same layer (a closed expander's content) is the
                # main's state, not this copy's choice: the state rule keeps it switchable
                main_kid = rd.all.get(kid.get("shapeRef")) if kid.get("hidden") else None
                if kid.get("hidden") and not (main_kid and main_kid.get("hidden")) and not norm(kid.get("name", "")).startswith("ico/"):
                    krole = roles[index]
                    if inst[0] == "select-switch":
                        # a switch writes only the keys that show (keys_of), so a hidden key has no
                        # place in the markup: a rule by position hit a shown one - with five keys on
                        # the main and three switched off, `Settings` was gone from every command
                        continue
                    if inst[0] == "view-expander" and roles.count(krole) > 1:
                        # an expander's markup is its own (divider, header, one content): a second
                        # layer of a part has no place in it, and a rule by position would hit the
                        # real one (a hidden duplicate of `content` kept Advanced Settings shut)
                        rd.findings.append(f"{plabel}: two layers named {krole}; the hidden one is not compiled - delete it")
                        continue
                    if roles.count(krole) > 1:
                        krole = f"{krole}@{index + 1}"
                    out[p + (krole,)] = {"kind": "hidden", "css": {"display": "none"}, "shape": kid}
            if inst[0] == "view-expander":
                # A container copy's slot is transparent: what the component draws inside the
                # expander's `content` is its own and is styled by path like any plain frame,
                # no new variant of anything (the Advanced rows of an open vocab lay unstyled
                # on each other, 2026-11-11). The copy's markup wraps the slot in
                # .content > .content-inner (as_instance), so the path does too
                slot = shown_part(rd, ch, "content")
                if slot and rd.children(slot):
                    inner = p + ("content", "content-inner")
                    # the slot's own flex (direction, gap, alignment) lands on the inner box that
                    # holds the children; margins and padding stay the primitive's (it animates
                    # the fold with them). Without this the rows sat glued together (2026-11-11)
                    lay = frame_layout(rd, slot, f"{plabel}/content")
                    # the slot's padding is the copy's too (room between the fold and its
                    # rows); margins are not, the primitive animates the fold with them
                    lay.update({k: v for k, v in rd.box(slot, f"{plabel}/content").items() if k.startswith("padding-")})
                    if lay:
                        out[inner] = {"kind": "frame", "css": lay, "shape": slot}
                    out.update(read_tree(rd, slot, label, lookup, inner))
        elif norm(role).startswith("ico/"):   # an icon instance: a sprite symbol, coloured by its fill token
            icon = mark_of(rd, frame, plabel, ico=ch) or {}
            # display stated, so a variant that switches the eye on (logo-small in the
            # collapsed sidebar) has a value to diff against the base's display: none
            css = {"flex": "none", "fill": "currentColor", "display": "block", **icon}
            # An icon that fills a frame without a layout and is set to scale with it on both
            # axes has no size of its own: it is as large as the frame, whatever size a copy
            # gives that frame (the file-kind icon of a thumb at 100, 60 or 30 px). Its size
            # token says how large it was drawn, not how large it is.
            if (frame.get("layout") != "flex" and ch.get("constraintsH") == "scale" and ch.get("constraintsV") == "scale"
                    and round(ch["width"]) == round(frame["width"]) and round(ch["height"]) == round(frame["height"])):
                css.update({"width": "100%", "height": "100%"})
            # the icon's own place across the axis (Penpot: align self), as for any other
            # part: the gate's port symbols are bare icons centred on a left-aligned column
            own = ch.get("layoutItemAlignSelf")
            if own and own != "auto":
                css["align-self"] = ALIGN.get(own, own)
            shadow_as_filter(css, ch)
            if (ch.get("appliedTokens") or {}).get("shadow"):
                css["filter"] = var(ch["appliedTokens"]["shadow"] + "-filter")
            out[p] = {"kind": "icon", "css": css, "shape": ch}
        else:
            ch = painted_by_rect(rd, ch)
            css = rd.box(ch, plabel)
            css.pop("min-height", None)
            css.update(frame_layout(rd, ch, plabel))
            css.update(item_sizing(ch, frame))
            css.update(column_share(rd, ch, frame, role, plabel))
            css["box-sizing"] = "border-box"   # Penpot's frame size includes its padding
            shadow_as_filter(css, ch)
            kind = "media" if image_slot(css, ch) else "frame"
            if not ch.get("showContent"):      # Penpot "Clip content" ticked = show-content false
                css["overflow"] = "hidden"
                # A clipping column that takes the rest of its parent's height (Fill in a
                # column) is a window on its content: it holds more than it shows, so what
                # does not fit is reached by scrolling, not lost. Sideways it stays clipped.
                if (ch.get("layoutFlexDir") == "column" and ch.get("layoutItemVSizing") == "fill"
                        and frame.get("layoutFlexDir") == "column"):
                    css["overflow-y"] = "auto"
            if any(c.get("layoutItemAbsolute") for c in rd.children(ch)):
                css["position"] = "relative"   # containing block of its absolute children (absolute_of)
            out[p] = {"kind": kind, "css": css, "shape": ch}
            out.update(read_tree(rd, ch, label, lookup, p))
        if ch.get("layoutItemAbsolute") and p in out:   # out of the flow, pinned to its parent's edges
            # z from the layer order, except a fade (gradient.*): it dims the content that
            # scrolls under a zone and never the zone itself - whichever layer it sits on,
            # it lies above the flow and below every other absolute child (the header
            # vanished behind it twice, 2026-11-07)
            # ... unless the designer set the flex item's Z in Penpot: that number IS the z-index
            # ... and a fade drawn as the LOWEST layer of a zone is the zone's ground: it lies
            # behind what stands in the flow (the title and switch of a page's header). That
            # takes a parent with a Z of its own, or it would sink behind the parent as well
            idx = [c["id"] for c in rd.children(frame)].index(ch["id"])
            zi = ch.get("layoutItemZIndex")
            fade_name = typename(ch.get("name", "")).startswith(("gradient", "static-gradient"))
            ground = fade_name and (frame.get("shapes") or [None])[0] == ch["id"] and frame.get("layoutItemZIndex") is not None
            z = int(zi) if zi is not None else (-1 if ground else 1 if fade_name else idx + 2)
            out[p]["css"].update(absolute_of(ch, frame, z))
            if fade_name:   # paint only: what lies under it can still be clicked
                out[p]["css"]["pointer-events"] = "none"
            # the parent is made the containing block where its own rule is built: a part in
            # the frame branch above, a state frame in its emitter (this call only sees its children)
        elif ch.get("layoutItemZIndex") is not None and p in out:
            # a child in the flow with a Z: it takes part in the stacking (a composer above the
            # plate drawn behind it)
            out[p]["css"].update({"position": "relative", "z-index": str(int(ch["layoutItemZIndex"]))})
        if same_role is not None and p in out and {k: v for k, v in same_role["css"].items() if not k.startswith("@")} != {k: v for k, v in out[p]["css"].items() if not k.startswith("@")}:
            rd.findings.append(f"{plabel}: two parts share this role and differ; the second one overrides the first - name them apart")
        if ch.get("hidden") and p in out:   # the eye is off: the part keeps its rules but takes no room
            alike = [c for c in siblings if (instance_of(c) or (None,))[0] == role] if inst else []
            if len(alike) > 1 and not all(c.get("hidden") for c in alike):
                # One of several placed copies of a type is off (the line above a hidden
                # Advanced part, among the four lines of a command's panel): they share one
                # rule, and `display: none` on it took all of them away - the lines around
                # the switch of /upscale, /expand, /gif and /clip were gone (2026-12-19). The
                # hidden one is addressed by its place, as a copy's own hidden parts are:
                # the markup renders the children in this order, hidden ones included
                out[path + (f"{role}@{position}",)] = {"kind": "hidden", "css": {"display": "none"}, "shape": ch}
            else:
                out[p]["css"]["display"] = "none"
    told_apart(out, path, twins)
    return out


def told_apart(out: dict, path: tuple, twins: dict) -> None:
    """Columns of one name in one row: drawn alike, with all they hold, they are one rule
    under the plain name. Where one of them differs (the label column starts at the left,
    the control column is centred), each keeps the place it was read under and is
    addressed by it: `.col-1:nth-child(2)`. With the share of a column in its name
    (`col-1`, `col-1`) other names are not to be had."""
    for role, keys in twins.items():
        def drawn(key):
            n = len(key)
            return {k[n:]: (v["kind"], {a: b for a, b in v["css"].items() if not a.startswith("@")})
                    for k, v in out.items() if k[:n] == key}
        pictures = [drawn(key) for key in keys]
        if any(pic != pictures[0] for pic in pictures[1:]):
            continue
        plain, n = path + (role,), len(path) + 1
        for i, key in enumerate(keys):
            for k in [k for k in out if k[:n] == key]:
                part = out.pop(k)
                if i == 0:
                    out[plain + k[n:]] = part


def part_classes(name: str) -> str:
    """The classes of a part by its role name, the mirror of path_sel's selector: `gradient.black`
    is `gradient gradient--black`, `trigger.iconbox.green` adds `tone-green`. A plain role is
    its one class. Markup and selector must agree, or a rule finds no element (the sidebar's
    fade measured 0 x 0, 2026-11-04)."""
    t, _, v = name.partition(".")
    variant, *tones = v.split(".") if v else [""]
    return css_class(t) + (f" {css_class(t)}--{css_class(variant)}" if variant else "") + "".join(f" tone-{css_class(x)}" for x in tones)


def render_tree(rd: Reader, shape: dict, disabled: bool = False, copy: bool = False, in_field: bool = False, filled: bool = False,
                rows_off: bool = False) -> str:
    """The markup inside a frame: texts as spans, instances as their own thing, icons as
    sprite symbols, image slots, plain frames as divs - the drawing itself, by role.
    `disabled`: inside a disabled thing every control is disabled too (a dimmed setting
    row must not switch). `copy`: the markup of a placed copy, where a hidden layer is
    this copy's own choice (a row without a picture) and gets `is-hidden`; in a state
    frame's own markup the state rule decides, so the element stays switchable.
    `rows_off`: inside the content of a placed expander a COPY with the eye off is hidden
    too (the rows of the form expander that one form does not use). Elsewhere a hidden
    copy in a copy stays in the markup as it was: screens place such copies, and whether
    they are to show is not settled (2026-12-06)."""
    inner = []
    if fitted_slot(rd, shape) is not None:   # the box is the slot (slot_attrs on its own tag)
        return ""
    for ch in sorted_children(rd, shape, with_hidden=True):
        plain, param = part_name(ch.get("name"))
        role = part_classes(plain or ch["type"])
        # a hidden layer in a copy is the copy's own choice (a row without a picture) unless
        # the main hides it too (logo-small, off in the default sidebar): then the state or
        # variant rule decides, and the markup must stay switchable
        # (looked up in every page: a screen's copy has its main on the components page. Asked
        # of this page only, the main was never found and the small logo of a screen's
        # sidebar stayed hidden when the sidebar was folded, 2026-12-19)
        main_part = rd.all.get(ch.get("shapeRef")) if copy and ch.get("hidden") else None
        own_choice = copy and ch.get("hidden") and not (main_part and main_part.get("hidden"))
        # a layer pulled to zero width or height shows nothing in Penpot (the shell's h1
        # placeholder collapsed in a screen copy): nothing here either
        zero = not round(ch.get("width") or 0) or not round(ch.get("height") or 0)
        hid = " is-hidden" if own_choice or zero else ""
        if ch["type"] == "text":
            typo = (ch.get("appliedTokens") or {}).get("typography")
            tcls = f" {typo.replace('.', '-')}" if typo else ""
            text = html.escape(text_of(ch.get("content")))
            if role == "field" or (in_field and ch.get("growType") == "auto-height"):
                # the typing area: a text part named field, or the growing text inside a `field` frame;
                # the drawn text is the placeholder, or the content when the frame shows a filled state
                inner.append(f'<textarea class="{role}{tcls}{hid}" rows="1" placeholder="{text}"></textarea>' if not filled
                             else f'<textarea class="{role}{tcls}{hid}" rows="1">{text}</textarea>')
            else:
                inner.append(f'<span class="{role}{tcls}{hid}">{text}</span>')
        elif instance_of(ch):
            off = disabled or instance_of(ch)[1] == "disabled"
            placed = instance_markup(ch, render_tree(rd, ch, off, copy=True), off, rd)
            if param and (plain in KNOWN_TYPES or "=" in typename(ch.get("name", "")) or is_row(plain)):
                # a row placed as a copy stands for a parameter like a drawn row does: the
                # attribute goes on the copy's own element (the first tag of its markup).
                # With a state and one word in the bracket (`chat-answer.default (prose)`)
                # the copy is a content sample, as instance_of reads it - unless it is a
                # row: Penpot names a row's copy `row-text-fourth.default`, the designer
                # adds the bracket and leaves the state where it is (is_row)
                placed = re.sub(r"^(<[\w-]+)", lambda m: f'{m.group(1)} data-param="{html.escape(param)}"', placed, count=1)
            if hid:
                # the eye switched off on a copy inside a copy - a row of the expander this
                # form does not use, a slider or a key more than this row needs: this copy's
                # own choice, like on any other part. A rule cannot say it, the copies of one
                # kind share their selector
                placed, n = re.subn(r'^(<[\w-]+[^>]*?\bclass=")', lambda m: m.group(1) + "is-hidden ", placed, count=1)
                if not n:
                    placed = re.sub(r"^(<[\w-]+)", r'\1 class="is-hidden"', placed, count=1)
            inner.append(placed)
        elif norm(ch.get("name", "")).startswith("ico/"):
            inner.append(f'<svg class="{role} ico{hid}" aria-hidden="true"><use href="icons/icons.svg#{norm(ch["name"])[4:]}"/></svg>')
        elif any(x.get("fillImage") for x in (ch.get("fills") or [])):
            pic = sample_picture(API, ch)
            fit = slot_fit(ch)
            img = next(x["fillImage"] for x in ch["fills"] if x.get("fillImage"))
            # the sample stands in for the application's <img>: a ratio slot gets the
            # sample's own ratio
            own = f"--media-ratio:{img['width']} / {img['height']};" if fit == "ratio" and img.get("width") and img.get("height") else ""
            style = f' style="{own}background-image:url({pic});background-size:cover;background-position:center"' if pic else ""
            inner.append(f'<div class="{role}{hid}" data-slot="image" data-fit="{fit}"{style}>{render_tree(rd, ch, disabled, copy, rows_off=rows_off)}</div>')
        else:
            view, mark = VIEW_SLOTS.get(ch["id"], ("", ""))   # a screen's content (or header) as one view of several (compile_screens)
            attr = f' data-view="{html.escape(view)}"' if view else ""
            attr += slot_attrs(rd, ch)
            if param:   # the part stands for a parameter of the form's vocabulary (part_name)
                attr += f' data-param="{html.escape(param)}"'
            inner.append(f'<div class="{role}{hid}"{attr}>{render_tree(rd, ch, disabled, copy, in_field=role == "field", filled=filled, rows_off=rows_off)}</div>'
                         + mark)
    return "".join(inner)


def stage_still(rd: Reader, frame: dict, families: set) -> tuple[str, str, str]:
    """A stage (`list.default` on comp/setting-row) as one gallery cell: the container
    with what it holds, live. Named after the first type it stages. The stage also says
    how its rows sit in it (`.list > .setting-row`): the container's own board only
    knows the children drawn there, this pairing is drawn here."""
    stype = typename(frame["name"]).split(".")[0]
    css, seen, found = [], set(), []

    def walk(node, ntype):
        for c in sorted_children(rd, node):
            inst = instance_of(c) if c["type"] == "frame" else None
            if inst:
                found.append(inst[0])
                # how a copy sits in the copy around it - unless both are one family (a switch
                # and its keys): that pairing is the family's own, drawn on its board, and a
                # compact stage must not reset the base's sizing for every switch (2026-11-07)
                if ntype and (ntype, inst[0]) not in seen and not inst[0].startswith(ntype + "-"):
                    seen.add((ntype, inst[0]))
                    css.append(block(f".{ntype} > .{inst[0]}", item_sizing(c, node)))
                walk(c, inst[0])
            elif c["type"] == "frame":
                walk(c, None)
    walk(frame, stype)
    first = next((t for t in found if t in families), None) or stype
    # the same grid as a component's own cards: the stage takes the width it was drawn in
    grid = (f'<div class="comp-grid" style="grid-template-columns:repeat(auto-fill,minmax(min(100%,{round(frame["width"])}px),1fr))">'
            f'{instance_markup(frame, render_tree(rd, frame, copy=True), False, rd)}</div>')
    cell = f'<div class="cell" style="flex:1 1 100%">{grid}<span class="cap typo-meta">{html.escape(typename(frame["name"]))}; live</span></div>'
    return first, cell, "\n".join(css)


def prose_rules(ptype: str, rd: Reader, variants: dict, base_key: tuple, base_parts: dict, lookup: dict, path_sel) -> list[str]:
    """Rules read from a `<type>.default (prose)` sample: the rhythm and look of rendered
    Markdown inside the part `text`. Every part of the sample that the default frame does
    not have gets a rule by role path (for the sample card) and, under `text`, by the
    tags of PROSE_TAGS (for the real answer): `.chat-answer > .body > .text > :is(.h, h1, h2)`.
    The `text` part itself is a text in the default frame and a column in the sample: the
    sample's layout is added as a diff, the default's typography stays the fallback."""
    out = []
    for tag, frame in rd.samples.get((ptype, base_key[0], "default"), []):
        if tag != "prose":
            continue
        tree = read_tree(rd, frame, frame["name"], lookup)
        for path, part in tree.items():
            decl = {k: v for k, v in part["css"].items() if not k.startswith("@")}
            base = base_parts.get(path)
            if base is not None:
                decl = diff(decl, {k: v for k, v in base["css"].items() if not k.startswith("@")})
                if part["kind"] == "frame":   # a text turned column: the text rules must not reach the blocks
                    decl.update({"display": "flex", "overflow": "visible", "white-space": "normal", "-webkit-line-clamp": "none"})
            if not decl:
                continue
            selector = root_sel(ptype) + path_sel(path)
            if "text" in path and path.index("text") + 1 < len(path):
                for side in MARGINS.values():   # a block states all four margins: the browser's own (p, h2, pre) must not add
                    decl.setdefault(f"margin-{side}", "0")
                # below `text`: the block's role class OR the tags the renderer emits for it
                i = path.index("text") + 1
                block_role, rest = path[i], path[i + 1:]
                if path[i:] == ("code", "text"):   # code keeps its line breaks and wraps long lines; Penpot cannot say that
                    decl.update({"white-space": "pre-wrap", "overflow-wrap": "anywhere"})
                tags = PROSE_TAGS.get(block_role, [])
                first = f" > :is({', '.join(['.' + css_class(block_role)] + tags)})" if tags else path_sel((block_role,))
                inner = PROSE_INNER.get((block_role,) + rest) if rest else None
                tail = (f" > :is({', '.join(['.' + css_class(rest[-1])] + inner)})" if inner else path_sel(rest)) if rest else ""
                selector = root_sel(ptype) + path_sel(path[:i]) + first + tail
            out.append(block(selector, decl))
        # the highlighter's classes, coloured by the text.code.* tokens the library has
        code_sel = root_sel(ptype) + path_sel(("body", "text")) + " > :is(.code, pre) > :is(.text, code)"
        for kind, classes in SYNTAX_CLASSES.items():
            name = f"text.code.{kind}.color"
            if name in lookup:
                out.append(block(", ".join(f"{code_sel} {c}" for c in classes), {"color": var(name)}))
    return out


def root_sel(ptype: str) -> str:
    return f".{ptype}"


def pulses(ptype: str, state: str, decl: dict) -> bool:
    """Does this state of a static primitive breathe? `pulse` does by its name; any other
    does when its frame carries an alpha token of the type itself (alpha.static-dot.*), as a
    copy of the pulse frame has it. A general alpha token only dims."""
    return state == "pulse" or (state != "default" and f"--alpha-{css_class(ptype)}-" in str(decl.get("opacity", "")))


def pulse_of(ptype: str, state: str, decl: dict, lookup: dict, rd: Reader, label: str) -> list[str]:
    """A state of a static primitive that breathes (see pulses): the frame goes between full
    opacity and its own alpha token. Penpot can draw the two ends (the active frame at 1, the
    pulse frame at alpha.<type>.pulse) and name the duration (motion.<type>.<state>, so a dot
    that is busy may blink faster than one that only tells of something new; without it motion.<type>.pulse); the
    interpolation is the compiler's, like a transition. A glow is a filter on the same
    element, so it breathes along. Nothing moves for people who asked for no motion.
    Returns the blocks every type needs once (keyframes, reduced-motion); `decl` is
    the state's root rule and is changed in place."""
    low = decl.pop("opacity", None)
    if low is None:
        rd.findings.append(f"{label}: a pulse state needs an alpha.* token on the frame (the low point of the breath)")
        return []
    name = next((n for n in (f"motion.{ptype}.{state}", f"motion.{ptype}.pulse") if n in lookup), None)
    if name is None:
        rd.findings.append(f"{label}: a pulse state needs motion.{ptype}.pulse (one half-cycle, in ms)")
        return []
    anim = f"{css_class(ptype)}-pulse"
    decl["--pulse-low"] = low
    decl["animation"] = f"{anim} {var(name)} ease-in-out infinite alternate"
    return [f"@keyframes {anim} {{\n  from {{ opacity: 1; }}\n  to {{ opacity: var(--pulse-low); }}\n}}",
            f"@media (prefers-reduced-motion: reduce) {{\n  .{css_class(ptype)}.is-{state} {{ animation: none; }}\n}}"]


def emit_component(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None,
                   *, tag: str = "article", interactive: bool = True):
    """Any comp/* type: <article class=card-tile> with its parts as nested divs and
    spans, selectors by path (.card-tile > .header > .title). The default frame is
    the base; other states and variants are diffs per part. Markup comes from each
    frame itself, so a `(long)` sample shows its own text with the shared CSS.
    Static primitives (prim/static) use the same emitter as an inline <span> that
    never reacts: no tabindex, no :hover, a state is only ever a class (is-active).
    When every frame carries a variant (colour as variant: static-badge.default.blue)
    the first variant's default is the base and that variant's own rule is empty."""
    css, parts, roots = [], {}, {}
    # a root drawn "hug" in the width is as wide as its content (the pill of a small
    # vocab), whatever the container offers; any other root takes the container's width.
    # Inline statics hug by nature. Where a type mixes both, the others say `auto` so a
    # variant switches by diff (2026-11-13)
    forms = {variant: [(t, f) for t, f in rd.samples.get((ptype, variant, "default"), []) if is_form(t)]
             for variant, states in variants.items() if "default" in states}
    # the faces of commands, by the frame each is told against; one without that frame is said and left out
    commands = {}
    for (ctype, variant, state), found in rd.commands.items():
        if ctype != ptype:
            continue
        if state in variants.get(variant, {}):
            commands[(variant, state)] = found
        else:
            rd.findings.append(f"{ptype}: {', '.join(repr(f['name']) for _, _, f in found)} not compiled: "
                               f"no `{ptype}.{state}{'.' + variant if variant else ''}` to tell it against")
    hugs = {id(f): f.get("layoutItemHSizing") == "auto" for f in
            [f for sts in variants.values() for f in sts.values()] + [f for fs in forms.values() for _, f in fs]
            + [f for fs in commands.values() for _, _, f in fs]} if tag != "span" else {}

    def read_frame(frame):
        """(root rule, parts by path) of one drawn frame: a state, or a form."""
        label_ = frame["name"]
        # a type that is one painted rect in a frame (static-gradient): the rect is its paint
        fade = painted_by_rect(rd, frame) is not frame
        r = rd.box(painted_by_rect(rd, frame), label_)
        if fade and r.get("background", "").startswith("linear-gradient("):
            # which way a fade runs belongs to where it is placed (down under a header,
            # leftwards at the edge of a sidebar): a copy says it with --fade-turn
            r["background"] = re.sub(r"^linear-gradient\((-?[\d.]+deg)", r"linear-gradient(var(--fade-turn, \1)", r["background"])
        for k in list(r):
            if k.startswith("margin-") or k == "min-height":
                r.pop(k)
        r.update(frame_layout(rd, frame, label_))
        r.update(item_sizing(frame, frame, root=True))
        if hugs.get(id(frame)):
            r["width"] = "fit-content"
        elif any(hugs.values()):
            r["width"] = "auto"
        r["box-sizing"] = "border-box"
        if any(c.get("layoutItemAbsolute") for c in rd.children(frame)):
            r["position"] = "relative"   # containing block of its absolute children (absolute_of)
        shadow_as_filter(r, frame)
        if not frame.get("showContent"):   # "Clip content" ticked: children never poke out of the corners
            r["overflow"] = "hidden"
        if not interactive:   # an inline thing inside text or a header row, never a block of its own
            r.update({"display": "inline-flex", "vertical-align": "middle", "align-self": "auto"})
            tok = frame.get("appliedTokens") or {}
            if tok.get("width") or tok.get("height"):
                # one token speaks for both sides only of a hull drawn square; a divider with
                # icon.dot-mini on its height came out 2 px wide too (2026-12-28)
                square = round(frame["width"]) == round(frame["height"])
                # the hull carries its size as a token (static-dot: icon.sm on the frame, the
                # mark fills it): a copy resizes by setting another token on the hull, not by
                # reaching into the icon (user, 2026-11-04)
                # One token stands for both sides - unless the hull hugs its content across:
                # static-error carries a height (icon.lg) and is as wide as its message. It
                # compiled to a square of 24px with the text cut off (2026-12-11).
                # (asked of the frame itself: `hugs` is not kept for inline statics)
                if tok.get("width") or not (frame.get("layout") and frame.get("layoutItemHSizing") == "auto"):
                    r["width"] = var(tok.get("width") or tok["height"]) if tok.get("width") or square else f"{round(frame['width'])}px"
                r["height"] = var(tok.get("height") or tok["width"]) if tok.get("height") or square else f"{round(frame['height'])}px"
            elif not rd.children(frame) or fade:   # a divider, an avatar, a fade: the drawn size is the thing itself
                r["width"] = f"{round(frame['width'])}px"
                r["height"] = f"{round(frame['height'])}px"
        # A frame drawn at a fixed height around a field that grows with its text (a form
        # row around input-source) is at least that high: held to it, the field would grow
        # out of its row. Penpot has no "at least" for a row, so the fixed height means it.
        tree = read_tree(rd, frame, label_, lookup)
        for path, part in list(tree.items()):
            grows = part["kind"] == "instance" and (instance_of(part["shape"])[0], instance_of(part["shape"])[2]) in GROWING
            if not grows or "height" in part["css"]:
                continue
            for n in range(len(path) - 1, 0, -1):
                above = tree.get(path[:n])
                if above and above["kind"] == "frame" and "height" in above["css"]:
                    above["css"] = {("min-height" if k == "height" else k): v for k, v in above["css"].items() if k != "min-height"}
        return r, tree

    for variant, states in variants.items():
        for state, frame in states.items():
            roots[(variant, state)], parts[(variant, state)] = read_frame(frame)
    # "Clip content" is written only where it is ticked. Where the frames of one part
    # disagree, the unticked ones must say so, or a state cannot undo the base's clip by
    # diff: the vocab's `meta` clips in the default frame and not in busy, and the Cancel
    # trigger there was cut off when it scaled on hover (user 2026-11-18)
    for path in {q for tree in parts.values() for q in tree}:
        frames = [tree[path] for tree in parts.values() if path in tree and tree[path]["kind"] == "frame"]
        if any(f["css"].get("overflow") == "hidden" for f in frames):
            for f in frames:
                f["css"].setdefault("overflow", "visible")
    if any(r.get("overflow") == "hidden" for r in roots.values()):
        for r in roots.values():
            r.setdefault("overflow", "visible")
    base_key = ("", "default")
    if base_key not in parts:
        defaults = sorted(k for k in parts if k[1] == "default")
        if not defaults:
            rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
            return "", []
        base_key = defaults[0]
    root = f".{ptype}"

    def clean(d):
        return {k: v for k, v in d.items() if not k.startswith("@")}

    path_hues = hues(lookup)

    def path_sel(path):
        """`input.textarea` is the instance's type AND variant class, `.input.input--textarea`:
        both classes, so the variant's placement rule outranks the type's (`> .trigger`),
        which matches the variant's box as well."""
        def seg(r):
            r, _, nth = r.partition("@")   # `static-divider@5`: the fifth child, one of several of its role
            t, _, v = r.partition(".")
            variant, *tones = v.split(".") if v else [""]   # `trigger.iconbox.green`: variant class + tone class
            # `trigger.blue`: no anatomy, only a tone. The types that read a hue as a tone
            # (TONED) write `trigger tone-blue` into the markup; the selector must say the
            # same, or the rule finds no element (the lit trigger of a footer stood at the
            # compact one's 30 px instead of its own 40, 2026-12-16).
            if variant in path_hues and css_class(t) in TONED:
                variant, tones = "", [variant] + tones
            out = f".{css_class(t)}" + (f".{css_class(t)}--{css_class(variant)}" if variant else "")
            out += "".join(f".tone-{css_class(x)}" for x in tones)
            return out + (f":nth-child({nth})" if nth else "")
        return "".join(f" > {seg(r)}" for r in path)

    # a component that holds one control (toggle, check, radio) is "selected" when that
    # control is checked: the setting row with its switch on
    has_control = sum(1 for p in parts[base_key].values() if p["kind"] == "instance" and instance_of(p["shape"])[0] in INSTANCE_MARKUP) == 1
    selected_sel = ":is([aria-selected=true], :has(:checked))" if has_control else "[aria-selected=true]"
    # `filled` follows the typing only where the component types itself: a `field` part of
    # its own (the composer). A placed input copy inside it (the prompt of an open vocab)
    # is a setting, and typing there must not flip the form into its result face (2026-11-11)
    own_field = any("field" in path for path in parts[base_key])

    def sel(variant, state):
        # `medium.green`: the size is the variant class, the colour a tone class, as every
        # placed copy and the prim emitters spell it (`.vocab--medium.tone-green`); one
        # class with a dot in its name matches nothing (2026-11-11)
        base_variant, *tones = variant.split(".") if variant else [""]
        mod = (f"{root}--{base_variant}" if base_variant else root) + "".join(f".tone-{t}" for t in tones)
        forced = mod + (f".is-{state}" if state != "default" else "")
        if not interactive:
            return forced, forced
        off = ":where(:not([aria-disabled=true])):where(:not(.is-disabled))"
        real = {"hover": f"{mod}:hover:where(:not(.is-settled)){off}", "active": f"{mod}:active{off}",
                "focus": f"{mod}:focus-visible", "selected": f"{mod}{selected_sel}",
                "disabled": f"{mod}[aria-disabled=true]", "busy": f"{mod}[aria-busy=true]",
                "dragging": f"{mod}.is-dragging",   # the script sets is-dragging while a row is carried
                "open": f"{mod}[aria-expanded=true]",   # the script expands a composer when `/` is typed
                "filled": f"{mod}:has(textarea:not(:placeholder-shown))" if own_field else forced}.get(state, forced)   # a state without a real trigger is forced only
        return real, forced

    # what a state means beyond its drawing (like disabled's cursor): a carried row
    # sits above its siblings, or its glow would be cut by the next row
    MEANING = {"disabled": {"cursor": "not-allowed"}, "dragging": {"position": "relative", "z-index": "1", "cursor": "grabbing"}}

    def part_diff(part, base_part):
        d = diff(clean(part["css"]), clean(base_part["css"]))
        # a placed copy drawn hug in this variant (the folded sidebar's Settings
        # entry, 24 px) where the base sized it fixed (168 px): item_sizing states no
        # size for hug, so the fixed size survived into the variant and the entry
        # overflowed its 44 px footer with the icon at the left edge (2026-11-06).
        # A missing size against a fixed one means "own content": auto
        if part["kind"] == "instance" and base_part["kind"] == "instance":
            for k in ("width", "height"):
                if k in base_part["css"] and k not in part["css"]:
                    d[k] = "auto"
            # the same for the room around a placed copy: one board insets it by
            # padding, the next by margin, and both sit flush in Penpot. Without the
            # undo the two added up (the settings of a waiting gate stood 20 px
            # inside its neighbours, 2026-11-27)
            for k in base_part["css"]:
                if k.startswith(("margin-", "padding-")) and k not in part["css"]:
                    d[k] = "0"
        return d

    def form_rules():
        """A vocabulary's own form, `<type>.default.<variant> (<vocabulary>)`: the same thing
        with other fields, built as that vocabulary needs it. Told against the default of
        its variant like a state, part by part; what only the form has is written whole.
        The address is the attribute the card carries, `.vocab--large[data-form="clip.generate"]`.
        Its rules stand before the states', so a state still shows on a form (same weight,
        later in the file). A form drawn at another fixed width means that width: it has to
        beat the place that sizes the plain one, hence the type's class on top."""
        out = []
        for variant, found in forms.items():
            against = (variant, "default")
            for form_tag, frame in found:
                form_params(rd, frame, form_tag)
                r, tree = read_frame(frame)
                at = sel(variant, "default")[1] + f'[data-form="{form_tag}"]'
                rules = [(at, diff(r, roots[against]))]
                base_frame = variants[variant]["default"]
                if frame.get("layoutItemHSizing", "fix") == "fix" and round(frame["width"]) != round(base_frame["width"]):
                    rules.append((root + at, {"width": f"{round(frame['width'])}px"}))
                for path, part in tree.items():
                    base_part = parts[against].get(path)
                    rules.append((at + path_sel(path), clean(part["css"]) if base_part is None else part_diff(part, base_part)))
                if form_tag == PATTERN:
                    # The pattern's rows stand in a column; the page also puts rows of every
                    # kind into the expander (the advanced parameters). How a row sits THERE
                    # is drawn once, by the one row the pattern shows in its expander - so
                    # that row's rule is written for whatever lies in the expander's content,
                    # not for its own kind. The rows switched off there keep their own rules.
                    rules = [(m.group(1) + " > *", d) if (m := EXPANDER_ROW.match(s_)) and d.get("display") != "none" else (s_, d)
                             for s_, d in rules]
                    # The error row (row-error) is put into ANY form by the page, behind the
                    # row its reason is about (user 2026-12-11). How it sits in a column and
                    # in an expander is drawn once, here in the pattern: those rules are
                    # written again for every form, or the row lies at the left edge of a
                    # form drawn for a vocabulary, without the margins of a row.
                    # A command's faces (data-command) are forms as well: the chat puts the
                    # row behind the field a dropped file was refused by (user 2026-12-19).
                    for mark in ("[data-form]", "[data-command]"):
                        anywhere = sel(variant, "default")[1] + mark
                        for s_, d in list(rules):
                            rest = s_[len(at):] if s_.startswith(at) else ""
                            if " > .row-error" in rest:
                                rules.append((anywhere + rest, d))
                            elif EXPANDER_ANY.search(rest):
                                rules.append((anywhere + rest[:-1] + ".row-error", d))
                rules = [block(s_, d) for s_, d in rules if d]
                if rules:
                    out.extend([from_board(frame)] + rules)
        return out

    def command_at(variant, state, op, face):
        return sel(variant, state)[1] + f'{root}--{COMMAND}[data-command="{op}"][data-face="{face}"]'

    def command_rules():
        """The faces of a command, `command.<face>.<variant> (<vocabulary>)`: told against
        the state each face shows, part by part, as a form is told against the default.
        The address names the vocabulary and the face and weighs more than a state's rule,
        so where the rules stand in the file decides nothing."""
        out = []
        for against, found in commands.items():
            for op, face, frame in found:
                r, tree = read_frame(frame)
                at = command_at(*against, op, face)
                rules = [(at, diff(r, roots[against]))]
                base_frame = variants[against[0]][against[1]]
                if frame.get("layoutItemHSizing", "fix") == "fix" and round(frame["width"]) != round(base_frame["width"]):
                    rules.append((root + at, {"width": f"{round(frame['width'])}px"}))
                for path, part in tree.items():
                    base_part = parts[against].get(path)
                    rules.append((at + path_sel(path), clean(part["css"]) if base_part is None else part_diff(part, base_part)))
                rules = [block(s_, d) for s_, d in rules if d]
                if rules:
                    out.extend([from_board(frame)] + rules)
        return out

    base_root = roots[base_key]
    pulsed = set()   # the states that already got the rules they need once (pulse_of)
    t = transition(ptype, lookup, ["background", "outline", "shadow", "scale", "width"])
    if t:
        base_root["transition"] = t
    css.append(from_board(variants[base_key[0]][base_key[1]]).lstrip("\n"))
    css.append(block(root, said(base_root, {prop for key in roots if key != base_key for prop in diff(roots[key], base_root)}, root, "frame")
                     if SAY_LESS else base_root))
    for path, part in parts[base_key].items():
        decl = clean(part["css"])
        # a part animates what its states change (an `actions` row fading in, a title
        # changing colour) when the library has motion.<type>.<aspect> for it
        changing = {prop for key in parts if key != base_key and path in parts[key]
                    for prop in diff(clean(parts[key][path]["css"]), decl)}
        t = transition(ptype, lookup, sorted({PART_ASPECT[k] for k in changing if k in PART_ASPECT}))
        if t:
            decl["transition"] = t
        # a frame or a text of the component is a div or a span with this one rule: what the
        # browser does anyway is not said. On a placed copy the rule overrides the copy's own
        # type, so a line stays wherever a rule of that type sets the property (a trigger
        # brings its min-height, a pulldown its min-width): for a primitive every such rule
        # is known by now (reach_scan). The copy of another component keeps every line, its
        # type may be compiled after this one
        lean = SAY_LESS and (part["kind"] in ("frame", "text")
                             or part["kind"] == "instance" and instance_of(part["shape"])[0] in PRIM_TYPES)
        css.append(block(root + path_sel(path), said(decl, changing, root + path_sel(path), part["kind"]) if lean else decl))
    css.extend(prose_rules(ptype, rd, variants, base_key, parts[base_key], lookup, path_sel))
    css.extend(form_rules())
    css.extend(command_rules())
    for key in sorted(parts, key=lambda k: (k[0] != "", k)):
        if key == base_key:
            continue
        variant, state = key
        against = (variant, "default") if state != "default" and (variant, "default") in parts else base_key
        # A tone that is drawn in this state only (`large.red` exists as done, not at rest) is
        # its variant in that state, in another colour: the element carries the variant's
        # class and the state, so the variant's state rule already applies, and the tone says
        # what it draws differently. Against the base it repeated that whole rule (the meta
        # of a finished vocab stood four times, once per colour)
        if "." in variant and against == base_key and (variant.split(".")[0], state) in parts:
            against = (variant.split(".")[0], state)
        real, forced = sel(variant, state)
        # The type's own state rule (`.trigger:active`) has the specificity of a variant's
        # base rule (`.trigger--secondary`) and comes later in the file, so whatever the
        # type's state changes shadows the variant's base (the secondary trigger lost its
        # outline while pressed: trigger.active sets stroke.null). A variant's state
        # therefore restates every property the type's state touches, where its own
        # drawn value differs from the type's
        type_state = ("", state)
        # The same holds one level down: a tone (`medium.red`) carries its variant's class,
        # so the variant's own state rule (`.vocab--medium.is-done`) matches the toned
        # element too. What that rule changes and the tone draws differently has to be
        # restated, or the plain state shows through - the failed step's output port was
        # lit like a finished one, although it is drawn in its resting ink (2026-11-20)
        parent = variant.split(".")[0] if "." in variant else None
        parent_state, parent_base = (parent, state), (parent, "default")

        def shadow(v_css, t_state_css, t_base_css):
            if not variant or state == "default" or t_state_css is None or t_base_css is None:
                return {}
            return {k: v_css[k] for k in diff(t_state_css, t_base_css) if k in v_css and v_css[k] != t_state_css.get(k)}
        rules = [("", {**shadow(roots[key], roots.get(type_state), roots.get(base_key)),
                       **(shadow(roots[key], roots.get(parent_state), roots.get(parent_base)) if parent else {}),
                       **diff(roots[key], roots[against]), **scale_of(ptype, state, lookup), **MEANING.get(state, {})})]
        # a root's width is the container's business (item_sizing), except when a variant
        # is drawn NARROWER at a fixed width (sidebar.default.collapsed: 70 instead of 220):
        # a compact variant means its width, and it must beat the placement rule of the
        # container (`.page > .sidebar`, two classes), hence the doubled class. A variant
        # drawn wider (card-tile.default.flow) still fills its cell like the base
        fv, fa = variants[variant][state], variants[against[0]][against[1]]
        if variant and state == "default" and fv.get("layoutItemHSizing", "fix") == "fix" and round(fv["width"]) < round(fa["width"]):
            css.append(block(f"{root}{root}--{variant}", {"width": f"{round(fv['width'])}px"}))
        for path, part in parts[key].items():
            base_part = parts[against].get(path)
            if base_part is None:
                # A part that only this board has is drawn so: the approval of a gate is
                # there once the gate asks, not while it waits (user 2026-11-28: a layer
                # that is not there, or whose eye is off, does not exist in that state).
                # Worth a word is only the part that the board it is told against has
                # too, under the same name in another place, and not where this board has
                # it: then one board is built differently, and the part is written twice.
                moved = [q for q, other in parts[against].items()
                         if q[-1] == path[-1] and other["kind"] == part["kind"] and q not in parts[key]]
                above_is_new = len(path) > 1 and path[:-1] not in parts[against]   # said once, for the part that moved
                if moved and not above_is_new and not (variant and state == "default"):
                    rd.findings.append(f"{ptype}: {'.'.join(k for k in (variant, state) if k)} has {'/'.join(path)} where "
                                       f"{'.'.join(k for k in against if k)} has {'/'.join(moved[0])}; the boards are built differently, "
                                       f"so the part is written twice - give it the same place in both")
                d = clean(part["css"])
            else:
                d = part_diff(part, base_part)
            t_part, t_base = parts.get(type_state, {}).get(path), parts[base_key].get(path)
            d = {**shadow(clean(part["css"]), clean(t_part["css"]) if t_part else None, clean(t_base["css"]) if t_base else None), **d}
            if parent:
                p_part, p_base = parts.get(parent_state, {}).get(path), parts.get(parent_base, {}).get(path)
                d = {**shadow(clean(part["css"]), clean(p_part["css"]) if p_part else None, clean(p_base["css"]) if p_base else None), **d}
            rules.append((path_sel(path), d))
        named = False
        for suffix, d in rules:
            if not d:
                continue
            if not named:   # the first rule of this board: say where it comes from
                css.append(from_board(variants[variant][state]))
                named = True
            if not suffix and not interactive and pulses(ptype, state, d):
                extra = pulse_of(ptype, state, d, lookup, rd, f"{ptype}.{state}.{variant}")
                if extra and state not in pulsed:
                    css.extend(extra[1:] if pulsed else extra)   # the keyframes are the same for all of them
                    pulsed.add(state)
            if state == "disabled" and not suffix and interactive:
                d["cursor"] = "not-allowed"
            if state == "hover" and interactive:
                css.append(block(forced + suffix, d))
                css.append(hover_media(block(real + suffix, d)))
            elif real != forced:
                css.append(block(f"{real}{suffix}, {forced}{suffix}", d))
            else:
                css.append(block(forced + suffix, d))

    # a type without states of its own (page, sidebar, notify: only default, maybe variants)
    # is a container, not a thing to reach by Tab: its controls inside are
    has_states = any(st != "default" for sts in variants.values() for st in sts)

    def markup(frame, variant, state, forced=False, form=None, command=None):
        base_variant, *tones = variant.split(".") if variant else [""]
        cls = ptype + (f" {ptype}--{base_variant}" if base_variant else "") + "".join(f" tone-{t}" for t in tones)
        cls += f" {ptype}--{COMMAND}" if command else ""
        cls += f" is-{state}" if (forced or not interactive) and state != "default" else ""
        attrs = "" if forced or not interactive else {"selected": ' aria-selected="true"', "disabled": ' aria-disabled="true"', "busy": ' aria-busy="true"'}.get(state, "")
        attrs += ' tabindex="0"' if interactive and has_states else ""

        attrs += f' data-form="{html.escape(form)}"' if form else ""
        attrs += f' data-command="{html.escape(command[0])}" data-face="{html.escape(command[1])}"' if command else ""
        attrs += slot_attrs(rd, frame)
        return f'<{tag} class="{cls}"{attrs}>{render_tree(rd, frame, state == "disabled", filled=state == "filled")}</{tag}>'

    stills = []
    width = round(variants[base_key[0]]["default"]["width"])
    staged = ptype in rd.staged   # shown by its container (the thread): only content samples get a card of their own
    for variant, states in sorted(variants.items(), key=lambda kv: (kv[0] != "", kv[0])):
        if interactive and variant in TYPED_VARIANTS:
            continue
        # a variant may exist only in a state (a coloured dot is always active; off is the
        # grey default): then the row shows just those states
        samples = [(t, f) for t, f in rd.samples.get((ptype, variant, "default"), []) if not is_form(t)] if "default" in states else []
        cards = ([markup(states["default"], variant, "default")] if "default" in states and not staged else []) + [markup(f, variant, "default") for _, f in samples]
        # a state the live card reaches by typing (`/` opens, text fills) needs no still of
        # its own: one working composer instead of three frozen ones (user, 2026-11-01)
        typed = {s for s in TYPED_STATES if s in states and (s != "filled" or own_field)} if interactive else set()
        cards += [markup(states[s], variant, s, forced=True) for s in STATES if s in states and s != "default" and s not in typed and not staged]
        shown = (([states["default"]] if "default" in states and not staged else []) + [f for _, f in samples]
                 + [states[s] for s in STATES if s in states and s != "default" and s not in typed and not staged])
        caps = (["default"] if "default" in states and not staged else []) + [f"({t})" for t, _ in samples] + [s for s in STATES if s in states and s != "default" and s not in typed and not staged]
        if not cards:
            continue
        if interactive:
            # the track is the drawn width, not a share of the row: a root takes its width
            # from the container, and a stretching track showed every component wider than
            # Penpot draws it (a 500 px vocab at 563, user 2026-11-13)
            # ... except the shell: a page is the viewport, it takes the row it is given and
            # was shown small at its drawn 1257 px (user 2026-11-18)
            # ... and a variant drawn wider than the base one gets its own width: the open
            # vocab, drawn 600, stood in a 500 track and its stage stuck out (user 2026-12-21)
            wide = max([width] + [round(f["width"]) for f in shown if f.get("layoutItemHSizing") != "auto"])
            track = f"minmax(min(100%,{width}px),1fr)" if ptype == "page" else f"min(100%,{wide}px)"
            # ... and the row is the drawn height where every frame of the card is drawn at
            # one height that is not hug: a root takes its height from the container too, and without
            # one the folded vocab sidebar (40 x 642 in Penpot) stood there 48 px high beside
            # an open one of 464 (user 2026-11-21). On the grid, not on the root: the lab
            # clones these roots and must not inherit a height. `minmax(.., auto)`, so a
            # card whose content outgrows the drawing still pushes the caption down
            # A root drawn "fill" has no height of its own either (sidebar.default fills the
            # page): its drawn height stands in for the container. Only a hug root is left
            # alone, its content is its height
            sized = [f for f in shown if f.get("layoutItemVSizing") != "auto"]
            heights = {round(f["height"]) for f in sized}
            rows = f";grid-auto-rows:minmax({heights.pop()}px,auto)" if len(heights) == 1 and len(sized) == len(shown) else ""
            grid = (f'<div class="comp-grid" style="grid-template-columns:repeat(auto-fill,{track}){rows}">'
                    + "".join(cards) + "</div>")
            cap = (f'{html.escape(" · ".join(caps))}; live: hover, Tab' + "".join(f", {TYPED_STATES[s]}" for s in STATES if s in typed)
                   + "".join(f", {TYPED_VARIANTS[v]}" for v in variants if v in TYPED_VARIANTS and not variant))
            stills.append((f"{ptype}--{variant}" if variant else ptype, f'<div class="cell" style="flex:1 1 100%">{grid}<span class="cap typo-meta">{cap}</span></div>'))
            # a form may be drawn wider than the plain thing: a row of its own, as wide as it is drawn
            for form_tag, f in forms.get(variant, []):
                grid = (f'<div class="comp-grid" style="grid-template-columns:min(100%,{round(f["width"])}px)">'
                        + markup(f, variant, "default", form=form_tag) + "</div>")
                stills.append((f"{ptype}--{variant}" if variant else ptype,
                               f'<div class="cell" style="flex:1 1 100%">{grid}<span class="cap typo-meta">{html.escape(f"({form_tag})")}: the form of this vocabulary</span></div>'))
            # the faces of the commands: each a row of its own, as a form has one
            for (cvariant, cstate), found in commands.items():
                for op, face, f in found if cvariant == variant else []:
                    grid = (f'<div class="comp-grid" style="grid-template-columns:min(100%,{round(f["width"])}px)">'
                            + markup(f, variant, cstate, forced=cstate != "default", command=(op, face)) + "</div>")
                    stills.append((f"{ptype}--{variant}" if variant else ptype,
                                   f'<div class="cell" style="flex:1 1 100%">{grid}<span class="cap typo-meta">{html.escape(f"({op}) {face}")}: a face of this vocabulary called as a command</span></div>'))
        else:   # small inline things: one row per variant, states side by side
            row = f'<span style="display:inline-flex;gap:{space_var(lookup, 16)};align-items:center">{"".join(cards)}</span>'
            stills.append(("", f'<div class="cell">{row}<span class="cap typo-meta">{html.escape(variant or ptype)}: {html.escape(" · ".join(caps))}</span></div>'))
    if not interactive and stills:   # all variants in one section, not one h3 per colour
        stills = [("", "".join(inner for _, inner in stills))]
    return "\n".join(c for c in css if c), stills


def emit_static(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/static: display-only pieces, see emit_component."""
    return emit_component(ptype, variants, rd, lookup, siblings, tag="span", interactive=False)


def emit_input_drop(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/input, input-drop: the field that takes files. Its parts are plain (an icon, a
    label, the thumbs of what was dropped), so it is read like a component: the default
    frame is the base, every other state a diff per part. What a click, a file dragged
    over it and a drop do is base.js.
    A component gets its height from where it is placed; a field brings its own: the height
    the default frame is held to is the least it is high."""
    css, stills = emit_component(ptype, variants, rd, lookup, siblings, tag="div")
    default = next((sts["default"] for sts in variants.values() if "default" in sts), None)
    own = {"cursor": "pointer"}
    if default and default.get("layoutItemVSizing") == "fix":
        ht = (default.get("appliedTokens") or {}).get("height")
        own = {"min-height": var(ht) if ht else f"{round(default['height'])}px", **own}
    out = [css, block(f".{ptype}", own)]
    # The field changes its state while it stands on the page (base.js sets .is-filled on
    # the same element), so what `filled` no longer draws - the label next to the plus -
    # has to go: a layer that is not there does not exist in that state.
    def layers(frame, path=()):
        found = set()
        for c in rd.children(frame):
            if c.get("hidden"):
                continue
            here = path + (css_class(c["name"]),)
            found.add(here)
            if c["type"] == "frame" and not instance_of(c):
                found |= layers(c, here)
        return found
    for variant, sts in variants.items():
        if "default" in sts and "filled" in sts:
            gone = layers(sts["default"]) - layers(sts["filled"])
            gone = sorted(p for p in gone if p[:-1] not in gone)   # a part that went takes its children along
            mod = f".{ptype}--{variant.split('.')[0]}" if variant else f".{ptype}"
            if gone:
                out.append(block(", ".join(f"{mod}.is-filled > " + " > ".join(f".{r}" for r in p) for p in gone), {"display": "none"}))
    return "\n".join(out), stills


VALUE_TEXT = re.compile(r'<span class="value([^"]*)">([^<]*)</span>')


def emit_input_value(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/input, input-value: a number that is stepped by two triggers or typed. Its parts
    are plain (two triggers around a text), so the look is read like a component.
    The text `value` is drawn as one text, number and unit together ("9.999s"): that is how
    it stands centred in Penpot. Here the number becomes the field and what follows it the
    unit, a text after the field that typing cannot reach. The frame's drawn width is the
    least the field is wide, a longer number widens it. The field is as wide as its
    number (a hidden twin of the number gives the width, the field lies over it), so number
    and unit stay together where the one text was drawn. Stepping and typing is base.js;
    step and limits are the placed field's own (data-step, data-min, data-max)."""
    css, stills = emit_component(ptype, variants, rd, lookup, siblings, tag="div")

    def working(m):
        cls, text = m.group(1), html.unescape(m.group(2)).strip()
        num = re.match(r"[-+]?[\d.,]*", text).group(0)
        unit = text[len(num):].strip()
        n = html.escape(num)
        return (f'<span class="value{cls}"><span class="number" data-value="{n}">'
                f'<input type="text" inputmode="decimal" autocomplete="off" value="{n}" aria-label="{html.escape(unit or "value")}"></span>'
                + (f'<span class="unit">{html.escape(unit)}</span>' if unit else "") + "</span>")
    stills = [(title, VALUE_TEXT.sub(working, cell)) for title, cell in stills]
    num = f".{ptype} > .value > .number"
    # the drawn text has no gap between number and unit and cannot break; its two halves must not either
    value = {"cursor": "text"}
    # The width the frame is drawn at is the least the field is wide; a longer number widens
    # it, as a growing text field's drawn height is its minimum. Penpot has no minimum width
    # for a frame that hugs, so the field is drawn fixed and this is said here: the root
    # hugs, and the text keeps the width it is drawn at as its least.
    default = next((sts["default"] for sts in variants.values() if "default" in sts), None)
    text = rd.find(default, lambda c: c["type"] == "text" and c.get("name") == "value") if default else None
    root = {}
    if text and default.get("layoutItemHSizing") != "auto":
        css, least = re.subn(rf"(\.{ptype} > \.value \{{[^}}]*?min-width: )0", rf"\g<1>{round(text['width'])}px", css, count=1)
        if not least:
            value["min-width"] = f"{round(text['width'])}px"
        root = {"width": "fit-content"}
    css, said_ = re.subn(rf"(\.{ptype} > \.value \{{[^}}]*?white-space: )normal", r"\1nowrap", css, count=1)
    if not said_:
        value["white-space"] = "nowrap"
    own = ([block(f".{ptype}", root)] if root else []) + [block(f".{ptype} > .value", value),
           # the twin (::after) is the width, the field lies over it; an emptied field keeps a place to click
           block(num, {"display": "inline-block", "position": "relative", "min-width": "1ch"}),
           block(f"{num}::after", {"content": "attr(data-value)", "visibility": "hidden", "white-space": "pre"}),
           block(f"{num} > input", {"position": "absolute", "inset": "0", "width": "100%", "padding": "0", "margin": "0", "border": "0",
                                    "background": "none", "font": "inherit", "color": "inherit", "text-align": "inherit", "outline": "0"})]

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A value field placed in a component: the working field with the copy's own text
        (another number, another unit)."""
        inner = render_tree(rd_, shape, state == "disabled", copy=True) if shape and rd_ else ""
        return f'<div class="{instance_classes(shape) if shape else ptype}">{VALUE_TEXT.sub(working, inner)}</div>'
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join([css] + own), stills


def emit_input_slider(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/input, input-slider and input-slider-labeled: a number that is set by dragging.
    Its parts are plain (a `track` holding `fill` and `knob`; a text `value` if the number is
    shown, anywhere in the slider), so the look is read like a component. The knob stands right behind the fill, so the one thing that moves is the
    fill's width: drawn as a number of pixels, it is the share of the way the knob can go
    (track less knob) and is said as --slider-at, 0 to 1, with the drawn share as fallback.
    A state may be drawn at another value; that is a sample, not the state's look, and is
    not read. The text `value` is one text, number and unit ("999px"): the number becomes
    what base.js writes, the unit stays. Drawn with its widest value, that text is the
    least the place is wide, so the track does not change length while the number does.
    Dragging, keys and the event are base.js; range and step are the placed slider's own
    (data-min, data-max, data-step)."""
    default = next((sts["default"] for sts in variants.values() if "default" in sts), None)

    def named(frame, name):
        return rd.find(frame, lambda c: c.get("name") == name) if frame else None
    track, fill, knob, text = (named(default, n) for n in ("track", "fill", "knob", "value"))
    if not (track and fill and knob):
        rd.finding(f"{ptype}: needs the parts track > fill + knob; compiled as drawn, without behaviour")
        return emit_component(ptype, variants, rd, lookup, siblings, tag="div")
    for states in variants.values():
        for state, frame in states.items():
            other = named(frame, "fill") if state != "default" else None
            if other:   # the sample value of another state: the fill is as long as the default's
                other["width"] = fill["width"]
    css, stills = emit_component(ptype, variants, rd, lookup, siblings, tag="div")
    way = track["width"] - knob["width"]
    share = round(fill["width"] / way, 4) if way > 0 else 0
    knob_w = re.search(rf"\.{ptype} > \.track > \.knob \{{[^}}]*?\n  width: ([^;]+);", css)
    at = f"calc((100% - {knob_w.group(1) if knob_w else '0px'}) * var(--slider-at, {share}))"
    css, said = re.subn(rf"(\.{ptype} > \.track > \.fill \{{[^}}]*?\n  width: )[^;]+", lambda m: m.group(1) + at, css, count=1)
    own = [] if said else [block(f".{ptype} > .track > .fill", {"width": at})]
    # dragging must not select text or scroll the page; the whole track takes the pointer
    own.append(block(f".{ptype} > .track", {"cursor": "pointer", "touch-action": "none"}))
    still = {"user-select": "none", "-webkit-user-select": "none"}
    if track.get("parentId") == default.get("id") and track.get("layoutItemVSizing") == "fill":
        # The track fills the slider's height, the knob the track's: the slider itself has
        # to say how high that is. A placed copy takes no height from where it stands (a
        # primitive keeps its own), so without this line a slider in a form's row was as
        # high as its fill, 2 px, and the knob with it (user 2026-12-08). As `height`, not
        # `min-height`: a placement repeats the lines its type sets, and every placement
        # carries `min-height: auto` - that would take a least height away again.
        still["height"] = f"{round(default['height'])}px"
    own.append(block(f".{ptype}", still))
    if text:
        # the least the text is wide is its drawn (widest) value as the browser sets it, not
        # Penpot's pixel count of it: the two differ by a pixel, and one pixel is a track that
        # twitches at 888. A hidden twin of the drawn text holds the width, without a height.
        # the text may lie deeper (input-slider-labeled: in the `head`, beside the label); the rule
        # goes by the text's own path, as compiled, so it reaches no other `value`
        at_value = re.search(rf"^(\.{ptype}(?: > \.[\w-]+)* > \.value) \{{", css, re.M)
        own.append(block(f"{at_value.group(1) if at_value else f'.{ptype} > .value'}::after", {"content": "attr(data-widest)", "display": "block", "height": "0",
                                                        "visibility": "hidden", "overflow": "hidden", "white-space": "pre"}))

    def working(markup, sample=False):
        """The slider that works: the root says what it is, the text is number + unit. A
        gallery sample takes the drawn number as its upper end and stands where it is drawn."""
        found = VALUE_TEXT.search(markup)
        drawn = html.unescape(found.group(2)).strip() if found else ""
        num = re.match(r"[-+]?[\d.,]*", drawn).group(0)
        unit = drawn[len(num):].strip()
        if found:
            markup = VALUE_TEXT.sub(lambda m: f'<span class="value{m.group(1)}" data-widest="{html.escape(drawn)}"><span class="number">{html.escape(num)}</span>'
                                    + (f'<span class="unit">{html.escape(unit)}</span>' if unit else "") + "</span>", markup)
        try:
            top = float(num.replace(",", "."))
        except ValueError:
            top = None
        # a sample without a number (the bare slider) stands where it is drawn in the plain range, 0 to 100
        data = "" if not sample else (f' data-max="{num}" data-value="{round(top * share)}"' if top else f' data-value="{round(100 * share)}"')
        # a gallery cell holds one slider per drawn state, a placed one is the markup itself
        return re.sub(rf'<div class="({ptype}(?: [^"]*)?)"[^>]*>', lambda m: f'<div class="{m.group(1)}" tabindex="0" role="slider"{data}>', markup)
    stills = [(title, working(cell, sample=True)) for title, cell in stills]

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A slider placed in a component: the working slider with the copy's own text
        (another number, another unit). Its range is the placing page's to say."""
        inner = render_tree(rd_, shape, state == "disabled", copy=True) if shape and rd_ else ""
        return working(f'<div class="{instance_classes(shape) if shape else ptype}">{inner}</div>')
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join([css] + own), stills


def emit_select_option(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/select, select-radio-option and select-check-option: a mark with its word, one
    thing to click. Drawn as a copy of the mark (select-radio, select-check) beside a text
    `label`; on and off are the same option with the mark's copy swapped, so the off frame
    is read for the look - what is checked is the mark's own business (its input). The one
    thing the on frame says of its own is the ink of the word: a chosen option is drawn in
    another ink than the ones beside it, and that follows the mark's input (:has).
    The option is the <label>, so a click on the word checks the mark; the mark inside it
    is a <span> (a label in a label is no HTML). Radio options placed side by side in one
    hull are one group and share a name from that hull."""
    mark = ptype[:-len("-option")]
    off = (variants.get("off") or variants.get("") or {}).get("default")
    on = (variants.get("on") or {}).get("default")
    if not off:
        rd.findings.append(f"{ptype}: no {ptype}.default.off frame; nothing compiled")
        return "", []
    css, _ = emit_component(ptype, {"": {"default": off}}, rd, lookup, siblings, tag="label", interactive=False)
    chosen = []
    word_off, word_on = rd.part(off, "label"), rd.part(on, "label") if on else None
    if word_off and word_on:
        ink_off = rd.text(word_off, f"{ptype}.default.off/label").get("color")
        ink_on = rd.text(word_on, f"{ptype}.default.on/label").get("color")
        if ink_on and ink_on != ink_off:
            chosen.append(f"/* from {ptype}.default.on */\n" + block(f".{ptype}:has(> .{mark} > input:checked) > .label", {"color": ink_on}))

    def working(inner: str, group: str = "", cls: str = ptype) -> str:
        inner = re.sub(rf'<label class="({mark}(?: [^"]*)?)">(.*?)</label>', r'<span class="\1">\2</span>', inner, flags=re.S)
        inner = re.sub(r' name="[^"]*"', "", inner)
        if group and mark.endswith("radio"):
            inner = re.sub(rf'(<input type="radio" class="{mark}-input"[^>]*?)>', rf'\1 name="{group}">', inner)
        return f'<label class="{cls}">{inner}</label>'

    def as_instance(variant, state="default", shape=None, rd_=None):
        """An option placed in a component: the copy's own word, checked if the copy shows
        the mark on; radios of one hull are one group."""
        inner = render_tree(rd_, shape, state == "disabled", copy=True) if shape and rd_ else ""
        group = f"{ptype}-{shape['parentId'][-12:]}" if shape and shape.get("parentId") else ""
        return working(inner, group, instance_classes(shape).replace(f" {ptype}--off", "").replace(f" {ptype}--on", "") if shape else ptype)
    INSTANCE_MARKUP[ptype] = as_instance
    samples = [working(render_tree(rd, f), "demo-option") for f in ([on] if on else []) + [off, off]]
    live = (f'<div class="cell"><span style="display:inline-flex;gap:{space_var(lookup, 12)}">{"".join(samples)}</span>'
            f'<span class="cap typo-meta">click on mark or word, Tab + {"arrows" if mark.endswith("radio") else "Space"}</span></div>')
    return "\n".join([css, *chosen, block(f".{ptype}", {"cursor": "pointer"})]), [("", live)]


def emit_select_color(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/select, select-color: a colour that is picked, not typed. The frame is the
    swatch, the text `value` the colour's hex. Its parts are plain, so the look is read
    like a component. What is drawn is the sample: on the page the swatch shows the colour
    that is chosen (base.js sets it on the element, with a text colour that can be read on
    it) and a click opens the browser's own colour picker - the <input type=color> lies
    over the whole swatch, unseen."""
    css, stills = emit_component(ptype, variants, rd, lookup, siblings, tag="label")
    default = next((sts["default"] for sts in variants.values() if "default" in sts), None)
    if not (default and rd.find(default, lambda c: c["type"] == "text" and c.get("name") == "value")):
        rd.findings.append(f"{ptype}: needs a text named value (the hex of the colour); the picker is left out")
        return css, stills

    def working(inner: str) -> str:
        def field(m):
            digits = re.sub(r"[^0-9a-fA-F]", "", html.unescape(m.group(2)))
            colour = "#" + (digits[:6].lower() if len(digits) >= 6 else "000000")
            return f'<input type="color" class="{ptype}-input" value="{colour}" aria-label="colour">' + m.group(0)
        return VALUE_TEXT.sub(field, inner, count=1)
    stills = [(title, working(cell)) for title, cell in stills]
    # a component gets its size from where it is placed; a field brings its own: the swatch
    # is as large as it is drawn
    size = {}
    for axis in ("width", "height"):
        tok = (default.get("appliedTokens") or {}).get(axis)
        size[axis] = var(tok) if tok else f"{round(default[axis])}px"
    own = [block(f".{ptype}", {**size, "position": "relative", "cursor": "pointer"}),
           block(f".{ptype}-input", {"position": "absolute", "inset": "0", "width": "100%", "height": "100%", "padding": "0",
                                     "margin": "0", "border": "0", "opacity": "0", "cursor": "pointer"})]

    def as_instance(variant, state="default", shape=None, rd_=None):
        """A colour placed in a component: the working field with the copy's own hex."""
        inner = render_tree(rd_, shape, state == "disabled", copy=True) if shape and rd_ else ""
        return f'<label class="{instance_classes(shape) if shape else ptype}">{working(inner)}</label>'
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join([css] + own), stills


def name_copied_texts(file: dict) -> None:
    """A text in a placed copy that is called like what is written in it gets the name it has
    in its main, in memory, before any page is read. Penpot renames a text layer after its
    words when it is typed into, so the `title` of a card became `Pilot Bot` and came out
    without its colour. What it is stands in the main; the copy only says what it reads."""
    everything = {oid: o for page in file["data"]["pagesIndex"].values() for oid, o in page["objects"].items()}
    for o in everything.values():
        main = everything.get(o.get("shapeRef")) if o["type"] == "text" else None
        if (main and o.get("name") != main.get("name") and (o.get("name") or "").strip() == text_of(o.get("content")).strip()
                and (main.get("name") or "").strip() != text_of(main.get("content")).strip()):
            o["name"] = main["name"]


def name_screen_parts(file: dict) -> None:
    """Give the parts a screen draws for itself names that tell them apart, in memory.

    Inside a component a role is the address of a rule and the designer names it. A screen
    is composed: a dozen frames called `row` and `Board`, texts called `53%`. Two rows that
    are built differently then share one address and the later one's rules land on the
    former, and `.53` is no class at all. So here, among the children of one frame:
      a text called like its words    gets its place among the texts: `text-1`, `text-2`
      parts of one name that differ   get a letter each: `row.a`, `row.b`; the class `row`
                                      stays beside it, so a script finds the row as before
      one of a repeat switched off    is left out: the row is in the page already, and its
                                      `display: none` would hold for all of them
    Frames built alike (the rows of a table) stay one role: they are a repeat. Only the
    content of a screen that has no views is read; the others are named by hand already."""
    page = page_by_name(file, SCREENS_PAGE)
    if page is None:
        return
    objs = page["objects"]

    def kids(o):
        return [objs[k] for k in o.get("shapes") or [] if k in objs]

    def alone(o):   # drawn here, not a copy of something: a copy's parts are its main's
        return not o.get("shapeRef") and not o.get("componentId") and instance_of(o) is None

    def build(o):
        """What makes two frames the same row again: the layout, not the words or the widths."""
        inst = instance_of(o)
        if inst:
            return inst[0]
        if o["type"] == "text":
            return ("text", (o.get("appliedTokens") or {}).get("fill"), (o.get("appliedTokens") or {}).get("typography"))
        keys = ("layoutFlexDir", "layoutGap", "layoutPadding", "layoutAlignItems", "layoutJustifyContent", "layoutWrapType",
                "layoutItemHSizing", "layoutItemVSizing", "layoutItemMargin")
        return (typename(o.get("name")), json.dumps([o.get(k) for k in keys], sort_keys=True), tuple(build(k) for k in kids(o)))

    def walk(o):
        own = [k for k in reversed(kids(o)) if k["type"] in ("frame", "text") and alone(k)]
        texts = [k for k in own if k["type"] == "text"]
        for n, t in enumerate(texts, 1):
            if (t.get("name") or "").strip() == text_of(t.get("content")).strip() or not re.match(r"[A-Za-z][\w -]*$", t.get("name") or ""):
                t["name"] = f"text-{n}"
        groups = {}
        for f in own:
            groups.setdefault(typename(f.get("name")), {}).setdefault(build(f), []).append(f)
        spare = {f["id"] for builds in groups.values() for same in builds.values() for f in same
                 if f.get("hidden") and any(not g.get("hidden") for g in same)}
        if spare:
            o["shapes"] = [k for k in o["shapes"] if k not in spare]
        for f in own:
            if f["type"] == "frame":
                walk(f)
        for name, builds in groups.items():
            if len(builds) > 1 and "." not in name:
                for letter, frames in zip("abcdefghijklmnopqrstuvwxyz", builds.values()):
                    for f in frames:
                        f["name"] = f"{name}.{letter}"

    for board in kids(objs["00000000-0000-0000-0000-000000000000"]):
        if board["type"] != "frame" or not norm(board["name"]).startswith("screen/"):
            continue
        shells = [c for c in kids(board) if c["type"] == "frame" and typename(c.get("name")).startswith("page.")]
        if len(shells) != 1:
            continue
        todo = [shells[0]]
        while todo:
            o = todo.pop()
            if o.get("name") == "content":
                for k in kids(o):
                    if k["type"] == "frame" and alone(k):
                        walk(k)
            else:
                todo += [k for k in kids(o) if k["type"] == "frame"]


# --- the small controls of the pixel studio -------------------------------------
# A colour that is picked from the design's own colours, the size of a preview, a slider
# that stands upright. Their markup is not the drawing's layer tree (a field with a menu, a
# track that is turned), so they are built here and read their look off the drawn frames.

def worn(shape: dict | None, key: str, prop: str, unit: str = "") -> dict:
    """{prop: value} a layer wears: the token applied to `key`, else nothing."""
    token = ((shape or {}).get("appliedTokens") or {}).get(key)
    return {prop: var(token) + unit} if token else {}


def worn_line(rd: Reader, shape: dict) -> dict:
    """The outline a layer is drawn with, as Reader.box says it (an outline, or a ring where
    something inside glows), for the types that write their rules by hand: they read fill and
    corner only, and the drawn line went missing (2026-12-28)."""
    seen = len(rd.findings)
    drawn = rd.box(shape, shape.get("name", ""))
    rd.findings[seen:] = [f for f in rd.findings[seen:] if "stroke" in f]
    line = {k: drawn[k] for k in ("outline", "outline-offset", "box-shadow") if k in drawn}
    return {k: v for k, v in line.items() if v not in ("none", "0 solid transparent")}


def worn_text(shape: dict | None) -> str:
    typo = ((shape or {}).get("appliedTokens") or {}).get("typography")
    return f" {typo.replace('.', '-')}" if typo else ""


def layer(objs: Reader, frame: dict, name: str) -> dict | None:
    return objs.find(frame, lambda c: c.get("name") == name) if frame else None


def name_picked_texts(file: dict) -> None:
    """Two names of the colour controls that say something else than the compiler reads,
    set right in memory before any page is read.

    The one text of a colour field is its hex. Penpot renames a text layer after its words
    when it is typed into, so `value` became `000000` - and the field lost its picker, in
    every form that uses it (2026-12-23). A field with one text needs no name to be told.
    And the swatch for "no colour" is drawn as `color-swatch.none`: a kind, not a state."""
    for page in file["data"]["pagesIndex"].values():
        objs = page["objects"]
        for o in objs.values():
            if o["type"] != "frame":
                continue
            name = typename(o.get("name", ""))
            if name.startswith(("select-color.", "select-brand-color.")):
                texts = [objs[c] for c in o.get("shapes") or [] if objs[c]["type"] == "text"]
                if len(texts) == 1:
                    texts[0]["name"] = "value"
            elif name == "color-swatch.none":
                o["name"] = "color-swatch.default.none"


def emit_color_swatch(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/static, color-swatch: one colour to pick. Its fill is the placed swatch's own (a
    colour token), the states are a line around it; the kind `none` is the empty swatch
    with a stroke across: no colour."""
    default = variants.get("", {}).get("default")
    if not default:
        rd.findings.append(f"{ptype}: needs a {ptype}.default frame")
        return "", []

    def line(frame):
        stroke = next(iter(frame.get("strokes") or []), None)
        if not stroke:
            return {}
        inside = stroke.get("strokeAlignment") == "inner"
        width = f"{round(stroke.get('strokeWidth') or 1)}px"
        return {"outline": f"{width} solid {worn(frame, 'strokeColor', 'c').get('c') or stroke.get('strokeColor')}",
                "outline-offset": f"-{width}" if inside else "0px"}
    css = [block(f".{ptype}", {"display": "block", "width": f"{round(default['width'])}px", "height": f"{round(default['height'])}px",
                               **worn(default, "fill", "background"), **worn(default, "r1", "border-radius"), "cursor": "pointer"})]
    none = variants.get("none", {}).get("default")
    if none:
        bar = next((c for c in rd.children(none) if c["type"] == "rect"), None)
        half = f"{round((bar or {}).get('height') or 3) / 2:g}px"
        ink = worn(bar, "fill", "c").get("c") or "currentColor"
        css.append(block(f".{ptype}--none", {**line(none), "background": f"linear-gradient(to bottom right, transparent calc(50% - {half}), {ink} calc(50% - {half}), "
                                                                         f"{ink} calc(50% + {half}), transparent calc(50% + {half}))"}))
    for state, sel in (("hover", f".{ptype}:hover, .{ptype}:focus-visible, .{ptype}.is-hover"), ("selected", f'.{ptype}[aria-selected="true"], .{ptype}.is-selected')):
        frame = variants.get("", {}).get(state)
        if frame:
            css.append(block(sel, line(frame)))
        else:
            rd.findings.append(f"{ptype}: no {ptype}.{state} frame; the swatch does not say it")
    cells = "".join(f'<div class="cell"><span class="{ptype}{cls}"></span><span class="cap typo-meta">{cap}</span></div>'
                    for cls, cap in (("", "default"), (" is-hover", "hover"), (" is-selected", "selected"), (f" {ptype}--none", "none")))
    return "\n".join(css), [("", cells)]


def emit_select_brand_color(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/select, select-brand-color: a colour of the design, picked and never typed.
    `default` is the field: the hex and, below it, the colour. `open` is the same box, grown
    over what stands around it: the hex and the rows of swatches, one a drawn copy of
    color-swatch with a colour token of its own - which colours can be picked is what is
    drawn there. base.js opens and closes it and fires `color-change` ({value: the custom
    property, "" for none})."""
    default, opened = (variants.get("", {}).get(s) for s in ("default", "open"))
    if not (default and opened):
        rd.findings.append(f"{ptype}: needs {ptype}.default and {ptype}.open")
        return "", []
    text = layer(rd, default, "value")
    colour = next((c for c in rd.children(default) if c["type"] == "rect"), None)
    if not (text and colour):
        rd.findings.append(f"{ptype}: needs a text (the hex) and a rectangle (the colour)")
        return "", []
    rows = [r for r in rd.children(opened) if r["type"] == "frame" and r.get("name") == "row"]
    rows.sort(key=lambda r: r["y"])
    drawn = []   # rows of (token, hex, words)
    for row in rows:
        line = []
        for sw in sorted((c for c in rd.children(row) if c["type"] == "frame"), key=lambda c: c["x"]):
            if typename(sw.get("name", "")).endswith(".none"):
                line.append(("", "", "none"))
                continue
            token, hex_ = (sw.get("appliedTokens") or {}).get("fill"), color_of(sw.get("fills") or [])
            if not token:
                rd.findings.append(f"{ptype}.open: a swatch ({hex_}) without a colour token is left out")
                continue
            line.append((token, hex_, token.replace("color.", "", 1).replace(".", " ")))
        drawn.append(line)
    box, open_box = f".{ptype} > .box", f".{ptype}.is-open > .box"
    margin = {f"margin-{side}": (worn(colour, f"m{i}", "m").get("m") or "0") for i, side in enumerate(("top", "right", "bottom", "left"), 1)}
    none = "linear-gradient(to bottom right, transparent calc(50% - 1px), var(--ink-muted) calc(50% - 1px), var(--ink-muted) calc(50% + 1px), transparent calc(50% + 1px))"
    head = round(text["height"])
    css = [block(f".{ptype}", {"position": "relative", "display": "inline-flex", **(worn(default, "width", "width") or {"width": f"{round(default['width'])}px"}),
                               **(worn(default, "height", "height") or {"height": f"{round(default['height'])}px"})}),
           block(box, {"position": "absolute", "left": "0", "top": "0", "width": "100%", "height": "100%", "display": "flex", "flex-direction": "column",
                       "align-items": "center", **worn(opened, "rowGap", "row-gap"), **worn(default, "fill", "background"), **worn(default, "r1", "border-radius"),
                       **worn_line(rd, default), "overflow": "hidden", "transition": "width var(--motion-base), height var(--motion-base)"}),
           block(open_box, {"width": f"{round(opened['width'])}px", "height": f"{round(opened['height'])}px", "z-index": "20"}),
           block(f"{box} > .field", {"display": "flex", "flex-direction": "column", "align-items": "center", "flex": "1 1 auto", "align-self": "stretch", "cursor": "pointer"}),
           block(f"{open_box} > .field", {"flex": "0 0 auto", "height": f"{head}px"}),
           block(f"{box} > .field > .value", {**worn(text, "fill", "color")}),
           block(f"{box} > .field > .colour", {"flex": "1 1 auto", "align-self": "stretch", **margin, **worn(colour, "r1", "border-radius"),
                                               "background": f"var(--picked, {none})"}),
           block(f"{open_box} > .field > .colour", {"display": "none"}),
           block(f"{box} > .menu", {"display": "none", "flex-direction": "column", **worn(opened, "rowGap", "row-gap")}),
           block(f"{open_box} > .menu", {"display": "flex"}),
           block(f"{box} > .menu > .row", {"display": "flex", **(worn(rows[0], "columnGap", "column-gap") if rows else {})})]

    def markup(open_=False):
        lines = "".join('<div class="row">' + "".join(
            f'<button type="button" class="prim-reset color-swatch{"" if token else " color-swatch--none"}" role="option" aria-selected="false" '
            f'data-value="{"--" + css_class(token.replace(".", "-")) if token else ""}" data-hex="{hex_ or ""}" aria-label="{html.escape(words)}"'
            + (f' style="background:{var(token)}"' if token else "") + "></button>" for token, hex_, words in line) + "</div>" for line in drawn)
        return (f'<div class="{ptype}{" is-open" if open_ else ""}"><div class="box"><button type="button" class="prim-reset field" aria-haspopup="listbox" '
                f'aria-expanded="{"true" if open_ else "false"}"><span class="value{worn_text(text)}">none</span><span class="colour"></span></button>'
                f'<div class="menu" role="listbox">{lines}</div></div></div>')
    INSTANCE_MARKUP[ptype] = lambda variant, state="default", shape=None, rd_=None: markup()
    return "\n".join(c for c in css if c), [("", f'<div class="cell">{markup()}<span class="cap typo-meta">click, Esc</span></div>')]


def emit_select_pulldown_icon(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/select, select-pulldown-icon: the pulldown for a narrow place - a mark, below it
    the value. `open` is the same box, grown by the list that takes the value's place. The
    options drawn there are samples (a page brings its own); their looks are the
    select-pulldown-icon-option.<state> frames. Behaviour is the pulldown's (base.js)."""
    default, opened = (variants.get("", {}).get(s) for s in ("default", "open"))
    options = (siblings or {}).get(f"{ptype}-option", {}).get("", {})
    if not (default and opened and options.get("default")):
        rd.findings.append(f"{ptype}: needs {ptype}.default, {ptype}.open and {ptype}-option.default")
        return "", []

    def words(frame):
        return next((c for c in rd.children(frame) if c["type"] == "text"), None)
    plain, picked = words(options["default"]), words(options.get("selected") or options["default"])
    pad = [worn(default, f"p{i}", "p").get("p") or "0" for i in (1, 2, 3, 4)]
    gap = worn(default, "rowGap", "row-gap")
    option = f".{ptype} > .menu > .option"
    css = [block(f".{ptype}", {"position": "relative", "display": "flex", "flex-direction": "column",
                               **(worn(default, "width", "width") or {"width": f"{round(default['width'])}px"}),
                               **worn(default, "fill", "background"), **worn(default, "r1", "border-radius"), **worn_line(rd, default)}),
           block(f".{ptype} > .field", {"display": "flex", "flex-direction": "column", "align-items": "center", **gap, "padding": " ".join(pad), "width": "100%", "cursor": "pointer"}),
           block(f".{ptype} > .field > .chevron", {"width": "16px", "height": "16px", "color": "var(--ink-primary)", "transition": "transform var(--motion-select-pulldown-chevron)"}),
           block(f".{ptype}.is-open > .field > .chevron", {"transform": "rotate(90deg)"}),
           block(f".{ptype} > .field > .value", {**worn(picked, "fill", "color")}),
           block(f".{ptype}.is-open > .field > .value", {"display": "none"}),
           block(f".{ptype} > .menu", {"display": "none", "flex-direction": "column", **gap, "margin": "0", "padding": f"0 0 {pad[2]}", "list-style": "none"}),
           block(f".{ptype}.is-open > .menu", {"display": "flex"}),
           block(option, {**worn(plain, "fill", "color"), "text-align": "center", "cursor": "pointer"}),
           block(f"{option}:hover, {option}.is-focus, {option}.is-selected", {**worn(picked, "fill", "color")}),
           block(f"{option}.is-disabled", {"opacity": "var(--alpha-disabled)", "cursor": "not-allowed"})]
    samples = [text_of(t.get("content")) for c in sorted(rd.children(opened), key=lambda c: c["y"]) for t in [words(c)]
               if t and not t.get("hidden") and not c.get("hidden")]

    def markup():
        opts = "".join(f'<li class="option{worn_text(plain)}" role="option" aria-selected="false">{html.escape(s)}</li>' for s in samples)
        return (f'<div class="{ptype}"><button type="button" class="prim-reset field" aria-haspopup="listbox" aria-expanded="false">'
                f'<svg class="chevron ico" aria-hidden="true"><use href="icons/icons.svg#chevron-right"/></svg>'
                f'<span class="value{worn_text(plain)}">{html.escape(samples[0]) if samples else ""}</span></button>'
                f'<ul class="menu" role="listbox">{opts}</ul></div>')
    INSTANCE_MARKUP[ptype] = lambda variant, state="default", shape=None, rd_=None: markup()
    return "\n".join(c for c in css if c), [("", f'<div class="cell">{markup()}<span class="cap typo-meta">click, arrows, Enter, Esc</span></div>')]


def emit_input_mixer(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/input, input-mixer-labeled: the slider that stands upright, one channel of a
    mixer - its number above, its name below. In Penpot the track is the lying one, turned
    by 270 degrees: its width is the way the knob goes, its height how wide it is. Here it
    is a column filled from below. Range, step and event are the slider's (base.js,
    data-axis="y"). No hover is drawn; it takes the labelled slider's, the same control."""
    default = variants.get("", {}).get("default")
    track, fill, knob = (layer(rd, default, n) for n in ("track", "fill", "knob"))
    if not (track and fill and knob):
        rd.findings.append(f"{ptype}: needs {ptype}.default with the parts track > fill + knob")
        return "", []
    texts = sorted((c for c in rd.children(default) if c["type"] == "text"), key=lambda c: c["y"])
    if len(texts) != 2:
        rd.findings.append(f"{ptype}: needs two texts, the number above the track and the name below it")
        return "", []
    root, thick, long_ = f".{ptype}", round(track["height"]), round(knob["width"])
    css = [block(root, {"display": "flex", "flex-direction": "column", "align-items": "center", **worn(default, "rowGap", "row-gap"),
                        **(worn(default, "width", "width") or {"width": f"{round(default['width'])}px"}), "height": f"{round(default['height'])}px",
                        "user-select": "none", "-webkit-user-select": "none"}),
           block(f"{root} > .value", worn(texts[0], "fill", "color")),
           block(f"{root} > .label", {**worn(texts[1], "fill", "color"), "white-space": "nowrap"}),
           block(f"{root} > .track", {"display": "flex", "flex-direction": "column-reverse", "align-items": "center", "flex": "1 1 auto", "min-height": "0",
                                      "width": f"{thick}px", **worn(track, "fill", "background"), **worn(track, "r1", "border-radius"),
                                      **worn_line(rd, track), "overflow": "hidden", "cursor": "pointer", "touch-action": "none"}),
           block(f"{root} > .track > .fill", {"width": f"{round(fill['height'])}px", "height": f"calc((100% - {long_}px) * var(--slider-at, 0))",
                                              **worn(fill, "fill", "background")}),
           block(f"{root} > .track > .knob", {"width": "100%", "height": f"{long_}px", **worn(knob, "fill", "background"), **worn(knob, "r1", "border-radius")}),
           block(f"{root}:focus-visible > .value, {root}.is-hover > .value", {"color": "var(--ink-primary)"}),
           block(f"{root}:focus-visible > .track > .knob, {root}.is-hover > .track > .knob", {"background": "var(--ink-primary)"}),
           hover_media(block(f"{root}:hover > .value", {"color": "var(--ink-primary)"})),
           hover_media(block(f"{root}:hover > .track > .knob", {"background": "var(--ink-primary)"}))]

    def markup(number="50", name="label"):
        return (f'<div class="{ptype}" tabindex="0" role="slider" aria-orientation="vertical" data-axis="y"><span class="value{worn_text(texts[0])}">'
                f'<span class="number">{html.escape(number)}</span></span><div class="track"><div class="fill"></div><div class="knob"></div></div>'
                f'<span class="label{worn_text(texts[1])}">{html.escape(name)}</span></div>')

    def as_instance(variant, state="default", shape=None, rd_=None):
        own = sorted((c for c in rd_.children(shape) if c["type"] == "text"), key=lambda c: c["y"]) if shape and rd_ else []
        if len(own) != 2:
            return markup()
        return markup(re.match(r"[-+]?[\d.,]*", text_of(own[0].get("content"))).group(0) or "0", text_of(own[1].get("content")))
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), [("", f'<div class="cell">{markup()}<span class="cap typo-meta">drag, arrows</span></div>')]


def emit_value_meter(ptype: str, variants: dict, rd: Reader, lookup: dict, siblings: dict = None):
    """prim/static, value-meter and value-meter-multi: a bar that shows a share of a whole.
    The drawn length is a picture of a value, so it is one here: `--value` (0 to 1) says how
    much of the track a fill takes. The page sets it; until then it is the drawn share. With
    several fills each wears the tone its colour token names (`color.green.60`: tone-green),
    the names the dots beside the figures go by."""
    default = variants.get("", {}).get("default")
    track = layer(rd, default, "track")
    fills = [c for c in sorted_children(rd, track) if c.get("name") == "fill"] if track else []
    if not fills:
        rd.findings.append(f"{ptype}: needs {ptype}.default with the parts track > fill")
        return "", []
    multi = len(fills) > 1
    root = f".{ptype}"

    def tone(shape):
        token = ((shape.get("appliedTokens") or {}).get("fill") or "").split(".")
        return token[1] if len(token) > 2 else ""

    paint = {**worn(fills[0], "fill", "background"), **worn(fills[0], "shadow", "box-shadow")}
    css = [block(root, {"display": "flex", "min-width": "0"}),
           block(f"{root} > .track", {"display": "flex", "align-items": "center", "flex": "1 1 auto", "min-width": "0", "height": f"{round(track['height'])}px",
                                      **worn(track, "columnGap", "column-gap"), **worn(track, "fill", "background"), **worn(track, "r1", "border-radius")}),
           block(f"{root} > .track > .fill", {"height": f"{round(fills[0]['height'])}px", **worn(fills[0], "r1", "border-radius"), **({} if multi else paint),
                                              **({"flex": "var(--value, 0) 1 0", "min-width": "0"} if multi else
                                                 {"width": "calc(clamp(0, var(--value, 0), 1) * 100%)", "transition": "width var(--motion-base)"})})]
    seen = set()
    for f in fills if multi else []:
        if not tone(f):
            rd.findings.append(f"{ptype}: a fill without a colour token; its tone has no name")
        elif tone(f) not in seen:
            seen.add(tone(f))
            css.append(block(f"{root} > .track > .fill.tone-{tone(f)}", {**worn(f, "fill", "background"), **worn(f, "shadow", "box-shadow")}))

    def markup(shapes, room):
        bars = "".join(f'<div class="fill{" tone-" + tone(f) if multi and tone(f) else ""}" style="--value:{round(f["width"] / room, 3):g}"></div>' for f in shapes)
        return f'<div class="{ptype}"><div class="track">{bars}</div></div>'

    def as_instance(variant, state="default", shape=None, rd_=None):
        own_track = layer(rd_, shape, "track") if shape and rd_ else None
        own = [c for c in sorted_children(rd_, own_track) if c.get("name") == "fill"] if own_track else []
        return markup(own, own_track["width"]) if own else markup(fills, track["width"])
    INSTANCE_MARKUP[ptype] = as_instance
    return "\n".join(c for c in css if c), [("", f'<div class="cell"><div style="width:{round(default["width"])}px">{markup(fills, track["width"])}</div></div>')]


EMITTERS = {"trigger": emit_trigger, "toggle": emit_toggle,
            "select-pulldown": emit_select_pulldown, "select-pulldown-option": emit_consumed,
            "select-check": emit_select_mark, "select-radio": emit_select_mark, "select-chip": emit_select_chip,
            "select-check-option": emit_select_option, "select-radio-option": emit_select_option,
            "select-chip-row": emit_select_chip_row,
            # select-chip-step: the chip that names where a field's value comes from (a step of
            # the flow). Same anatomy as a chip, no mark; its own class, so the chip toggle in
            # base.js leaves it alone - the field it sits in decides what a click does
            "select-chip-step": emit_select_chip,
            # input-title: the same field without a box, in a heading's type (the name of a step)
            "input": emit_input, "input-title": emit_input, "view-expander": emit_view_expander,
            "input-source": emit_input_source, "input-drop": emit_input_drop,
            "input-value": emit_input_value, "input-slider": emit_input_slider,
            # the same slider with a line above it: what it sets (label) and where it stands (value)
            "input-slider-labeled": emit_input_slider,
            # the words that open and cut a long text: read by input-source, no markup of their own
            "input-final-expand": emit_consumed, "input-final-reduce": emit_consumed,
            "view-tab": emit_view_tab, "view-tabs": emit_view_tabs,
            "select-switch": emit_select_switch, "select-switch-option": emit_select_switch_option,
            "select-color": emit_select_color, "select-brand-color": emit_select_brand_color, "color-swatch": emit_color_swatch,
            "select-pulldown-icon": emit_select_pulldown_icon, "select-pulldown-icon-option": emit_consumed,
            "input-mixer-labeled": emit_input_mixer,
            "nav-link": emit_nav, "nav-menu": emit_nav, "nav-breadcrumb": emit_nav, "nav-text": emit_nav,
            "view-tooltip": emit_view_tooltip,
            "value-meter": emit_value_meter, "value-meter-multi": emit_value_meter}


# --- screens --------------------------------------------------------------------

SCREENS_PAGE = "03 screens"
VIEW_SLOTS = {}              # frame id -> (view name, mark), while a screen with views is rendered
VIEW_MARK = "<!--views-->"   # where the other views' content boxes go, after the first one
HEAD_MARK = "<!--view-headers-->"   # the same for the other views' headers


def screen_path_sel(path) -> str:
    """The selector of a part by its path, as emit_component builds it (type and variant
    class of an instance, nth-child for a repeated role)."""
    def seg(r):
        r, _, nth = r.partition("@")
        t, _, v = r.partition(".")
        variant, *tones = v.split(".") if v else [""]
        out = f".{css_class(t)}" + (f".{css_class(t)}--{css_class(variant)}" if variant else "")
        out += "".join(f".tone-{css_class(x)}" for x in tones)
        return out + (f":nth-child({nth})" if nth else "")
    return "".join(f" > {seg(r)}" for r in path)


def screen_css(rd: Reader, shell: dict, name: str, state: str, main, lookup: dict, findings: list,
               views: list = (), contents: dict = None, headers: dict = None) -> str:
    """The placements a screen adds to the shell: every part of the copy that the shell's
    main does not have (a thread in the content, a composer in the footer) gets its rule,
    a part both have gets the diff. Scoped to this screen, so screens never leak into
    each other or into the gallery. With views, each view's content is its own box
    (`.content[data-view=<view>]`): the hull's rules come from the first copy, every
    copy's content rules are scoped to its box, and the boxes of the other views are
    hidden by the body's data-view. `headers` (view -> frame) is given when the views do
    not share one header: the header is then a box per view in the same way."""
    base = read_tree(main[0], main[1], "page.default", lookup) if main else {}
    scope = f"body[data-screen=\"{name}\"][data-state=\"{state}\"] > .page"
    out = [f"/* GENERATED by scripts/penpot-to-gallery.py from screen/{name}.{state} - do not edit. */"]
    slots = {"content": contents or {}, "header": headers or {}}
    hull = {}   # slot -> the path of what holds its boxes

    def emit(copy, view=None, content_only=False):
        parts = read_tree(rd, copy, f"screen/{name}", lookup)
        cpaths = {}   # this copy's slot paths
        for slot, frames in slots.items():
            cp = next((p for p, part in parts.items() if view and part["shape"] is frames.get(view)), None)
            if cp:
                cpaths[slot] = cp
                hull.setdefault(slot, cp[:-1])
        for path, part in parts.items():
            slot, cpath = next(((sl, cp) for sl, cp in cpaths.items() if path[:len(cp)] == cp), ("", None))
            in_content = bool(cpath)
            if content_only and not in_content:
                continue
            css = {k: v for k, v in part["css"].items() if not k.startswith("@")}
            against = base.get(path)
            healed = set()
            if against:
                # Penpot drops a copy's token links when the main syncs (penpot/penpot#12294):
                # the shell says space.200, its copy on the screen says 200px. The same
                # number is the same statement, so the copy takes the main's token back, and
                # what was reported about the bare number is taken back too
                for k, v in list(css.items()):
                    token = against["css"].get(k)
                    if isinstance(token, str) and token.startswith("var(--") and token != v and token_worth(token, lookup) == v:
                        css[k] = token
                        healed.add(k)
                        at = f"screen/{name}/{'/'.join(path)}: {k} = {v} ("
                        findings[:] = [f for f in findings if not f.startswith(at)]
            d = diff(css, {k: v for k, v in against["css"].items() if not k.startswith("@")}) if against else css
            if in_content:   # the content segment carries the view: the rule reaches only this view's box
                i = len(cpath)
                sel = screen_path_sel(path[:i - 1]) + f' > .{slot}[data-view="{view}"]' + screen_path_sel(path[i:])
            else:
                sel = screen_path_sel(path)
            if not against:
                # a layer only this screen has: a div or a span with this one rule, or a
                # copy whose type's rules are all known by now, so what the browser does
                # anyway is not said (see said)
                d = said(d, set(), scope + sel, part["kind"])
            elif healed:
                # The bare number made a rule of its own, and that rule held against a sheet
                # written by hand (screen.css gives the content the footer's height as its
                # bottom padding). With the token back the screen says what the shell says,
                # so it is said again only where such a rule reaches: nothing changes on the
                # page, the line just carries its token
                reached = reached_at(scope + sel, part["kind"])
                d.update({k: css[k] for k in healed if family(k) in reached})
            out.append(block(scope + sel, d))

    if views:
        for n, (view, copy) in enumerate(views):
            emit(copy, view, content_only=n > 0)
        for slot, hull_path in hull.items():
            for view, _ in views:   # what the body says is shown, the other boxes are not
                out.append(block(f"body[data-screen=\"{name}\"][data-state=\"{state}\"][data-view=\"{view}\"] > .page"
                                 + screen_path_sel(hull_path) + f' > .{slot}:not([data-view="{view}"])', {"display": "none"}))
    else:
        emit(shell)
    return "\n".join(c for c in out if c) + "\n"



def uses_vocab_form(name):
    """Whether the screen's own script (js/screen-<name>.js) works with window.vocabForm."""
    path = os.path.join(UI, "js", f"screen-{name}.js")
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        return "window.vocabForm" in f.read()


# the cuts every screen shows at once (css/fonts.css has them all): loaded with the page, not
# after the first text asked for them - the words stood in the browser's serif for a moment
SCREEN_FONTS = ("Geist-Regular.ttf", "Geist-SemiBold.ttf", "Geist-Bold.ttf", "JetBrainsMono-Regular.woff2", "JetBrainsMono-Bold.woff2")


def screen_html(name: str, state: str, inner: str, heights: dict, lookup: dict, own_css: str = "", view: str = "") -> str:
    """One compiled screen: the shell copy as the whole page. The stylesheets are the
    gallery's; screen.css holds what Penpot cannot draw (the viewport, the scrolling
    content under its zones) and reads the drawn zone heights from the root."""
    style = "".join(f"--shell-{k}-h:{v}px;" for k, v in heights.items())
    title = f"{name}" + (f" · {state}" if state != "default" else "")
    return "\n".join([
        "<!doctype html>", "<html lang=\"en\" data-theme=\"dark\">", "<head>", "<meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        f"<title>{html.escape(title)}</title>",
        "<!-- the fonts early and the scripts before the first paint: the browser keeps the page one leaves on show until this one is filled -->",
        "<base href=\"../\">",   # the markup is the gallery's: icons/, css/, js/ relative to the ui folder
        *(f"<link rel=\"preload\" as=\"font\" href=\"fonts/{f}\" crossorigin>" for f in SCREEN_FONTS),
        "<link rel=\"stylesheet\" href=\"css/fonts.css\">", "<link rel=\"stylesheet\" href=\"css/base.css\">",
        "<link rel=\"stylesheet\" href=\"css/tokens.css\">", "<link rel=\"stylesheet\" href=\"css/primitives.css\">",
        "<link rel=\"stylesheet\" href=\"css/components.css\">",
        *([f"<link rel=\"stylesheet\" href=\"next/{own_css}\">"] if own_css else []),   # the screen's own placements
        "<link rel=\"stylesheet\" href=\"css/screen.css\">",   # mechanics last: the viewport and the scroll win
        "<link rel=\"stylesheet\" href=\"css/asset-view.css\">",   # one asset large, on every screen (js/asset-view.js)
        # the screen's own mechanics, when it has any (css/screen-<name>.css, by hand like screen.css)
        *([f"<link rel=\"stylesheet\" href=\"css/screen-{name}.css\">"] if os.path.exists(os.path.join(UI, "css", f"screen-{name}.css")) else []),
        "<link rel=\"stylesheet\" href=\"css/phone.css\">",   # every screen on a phone, by hand; it speaks only under html.is-phone (js/phone.js)
        "<link rel=\"stylesheet\" href=\"css/motion.css\">",   # what the motion studio sets, over all of it (scripts/motion-to-css.py)
        "<script src=\"js/auth.js\" defer blocking=\"render\"></script>",   # API_BASE and the token wrapper, before any script that calls the API
        "<script src=\"js/vendor/highlight.min.js\" defer blocking=\"render\"></script>", "<script src=\"js/marked.min.js\" defer blocking=\"render\"></script>",
        "<script src=\"js/base.js\" defer blocking=\"render\"></script>", "<script src=\"js/asset-view.js\" defer blocking=\"render\"></script>",
        "<script src=\"js/filter-bar.js\" defer blocking=\"render\"></script>",   # the bar above a list (library, sessions, flows, agents)
        "<script src=\"js/thread.js\" defer blocking=\"render\"></script>",   # a conversation and the turns of an agent (chat, agents)
        # A screen whose script fills forms from the vocabulary needs the shared form logic
        # before it. The page is written anew on every run, so a tag put in by hand is gone
        # with the next one (2026-12-16: the chat's command forms were the bare drawing).
        *(["<script src=\"js/vocab-form.js\" defer blocking=\"render\"></script>"] if uses_vocab_form(name) else []),
        # the screen's own behaviour, when the code has one (js/screen-<name>.js: data in and out of the markup)
        *([f"<script src=\"js/screen-{name}.js\" defer blocking=\"render\"></script>"] if os.path.exists(os.path.join(UI, "js", f"screen-{name}.js")) else []),
        "<script src=\"js/phone.js\" defer blocking=\"render\"></script>",   # the bar and the two sides of a phone, over what the screen built
        "</head>", f"<body class=\"screen typo-body\" data-screen=\"{html.escape(name)}\" data-state=\"{html.escape(state)}\""
        + (f" data-view=\"{html.escape(view)}\"" if view else "") + f" style=\"{style}\">",
        inner, "</body>", "</html>", ""])


DRAWER_BY_SCRIPT = ("flows",)   # screens whose script puts the drawn sidebar in place itself


def compile_screens(file: dict, lookup: dict, findings: list, out_dir: str) -> None:
    """Page `03 screens`: every board `screen/<name>.<state>` holds one copy of the shell
    (page.default) with the screen's own content, footer and header. The copy's markup
    is the component's live markup, so the shell's CSS applies, and it is written as a
    whole page to <out_dir>/<name>.html (<name>.<state>.html for other states). Nothing
    is compiled from the board itself: a screen composes, it does not define."""
    page = page_by_name(file, SCREENS_PAGE)
    if page is None:
        return
    objs = page["objects"]
    rd = Reader(objs, children_index(objs), findings)
    rd.lookup = lookup
    rd.all = {oid: o for pg in file["data"]["pagesIndex"].values() for oid, o in pg["objects"].items()}
    # the shell's main, for the diff: a screen only states what its copy places differently
    comp = page_by_name(file, "02 components")
    main = None
    if comp:
        crd = Reader(comp["objects"], children_index(comp["objects"]), findings)
        crd.lookup, crd.all = lookup, rd.all
        pm = next((o for o in comp["objects"].values() if o["type"] == "frame" and typename(o.get("name", "")) == "page.default"), None)
        main = (crd, pm) if pm else None
    written = []
    for k in rd.kids.get("00000000-0000-0000-0000-000000000000", []):
        board = objs[k]
        if board["type"] != "frame" or not norm(board["name"]).startswith("screen/"):
            continue
        seg = typename(norm(board["name"])[7:]).split(".")
        if len(seg) > 1 and seg[1] not in STATES:
            findings.append(f"screens: board {board['name']!r} ignored (expected screen/<name>[.<state>])")
            continue
        name, state = seg[0], (seg[1] if len(seg) > 1 else "default")   # a screen without a state is its default
        shells = [c for c in sorted_children(rd, board) if c["type"] == "frame" and (instance_of(c) or ("",))[0] == "page"]
        if not shells:
            findings.append(f"screen/{name}: no copy of page.* on the board; a screen is the shell with content")
            continue
        # several copies `page.<screen>.view.<view>` are the views of ONE page (flows: catalogue,
        # apps, runs): the hull is the first copy's, every copy's content is one view, and the
        # tab whose label (lowercased) is the view's name shows it. Drawn order = reading order.
        views = [(typename(norm(c["name"])).split(".")[3], c) for c in shells
                 if len(typename(norm(c["name"])).split(".")) >= 4 and typename(norm(c["name"])).split(".")[2] == "view"]
        if views:
            for c in shells:
                if all(c is not v for _, v in views):
                    findings.append(f"screen/{name}: copy {c['name']!r} is neither the first shell nor a view "
                                    f"(page.{name}.view.<view>); ignored - a screen of its own wants its own board")
        elif len(shells) > 1:
            findings.append(f"screen/{name}: {len(shells)} shell copies; the first is the screen, views are named page.{name}.view.<view>")
        shell = views[0][1] if views else shells[0]
        contents = {}
        for view, c in views:
            vb = rd.find(c, lambda x: x["type"] == "frame" and x.get("name") == "body")
            ct = next((x for x in rd.children(vb) if x["type"] == "frame" and x.get("name") == "content"), None) if vb else None
            if ct is None:
                findings.append(f"screen/{name}: view {view!r} has no body > content frame; skipped")
                continue
            # A drawer that lies over the page's right edge is drawn absolute in the row, beside
            # the body (it stands under the icon column and does not scroll). It belongs to this
            # view alone, so it goes out with the view's content; the page's script puts it at
            # the edge (base.js: edgeDrawer). Known by its name, `sidebar-...`. The flow builder
            # clones its own from the gallery (js/vocab-lab.js), so there it is only drawn.
            row = next((x for x in rd.children(rd.find(c, lambda x: x["type"] == "frame" and x.get("name") == "main") or c)
                        if x["type"] == "frame" and x.get("name") == "row"), None)
            for x in rd.children(row) if row and name not in DRAWER_BY_SCRIPT else []:
                if x.get("layoutItemAbsolute") and typename(norm(x["name"])).startswith("sidebar-") and x["id"] not in rd.kids.get(ct["id"], []):
                    rd.kids.setdefault(ct["id"], []).append(x["id"])
            contents[view] = ct
        views = [(v, c) for v, c in views if v in contents]
        # The header is the hull's as long as every view draws the same one. A view that draws
        # its own (flows: the builder's title, switch and action) makes the header a box per
        # view like the content: each rendered from its own copy, the body's data-view shows one.
        headers = {}
        for view, c in views:
            vb = rd.find(c, lambda x: x["type"] == "frame" and x.get("name") == "body")
            hd = next((x for x in rd.children(vb) if x["type"] == "frame" and x.get("name") == "header"), None) if vb else None
            if hd is not None:
                headers[view] = hd
        if len(headers) != len(views) or len({render_tree(rd, h, copy=True) for h in headers.values()}) < 2:
            headers = {}
        heights = {}
        body = rd.find(shell, lambda c: c["type"] == "frame" and c.get("name") == "body")
        for zone in ("header", "footer"):   # the body's own zones, not a message's header
            z = next((c for c in rd.children(body) if c["type"] == "frame" and c.get("name") == zone), None) if body else None
            if z:
                heights[zone] = round(z["height"])
        VIEW_SLOTS.clear()
        if views:
            VIEW_SLOTS[contents[views[0][0]]["id"]] = (views[0][0], VIEW_MARK)
            if headers:
                VIEW_SLOTS[headers[views[0][0]]["id"]] = (views[0][0], HEAD_MARK)
        inner = instance_markup(shell, render_tree(rd, shell, copy=True), False, rd)
        VIEW_SLOTS.clear()
        if views:   # the other views' content boxes follow the first, each rendered from its own copy
            others = "".join(f'<div class="{part_classes("content")}" data-view="{html.escape(v)}">{render_tree(rd, contents[v], copy=True)}</div>'
                             for v, _ in views[1:])
            inner = inner.replace(VIEW_MARK, others, 1)
            heads = "".join(f'<div class="{part_classes("header")}" data-view="{html.escape(v)}">{render_tree(rd, headers[v], copy=True)}</div>'
                            for v, _ in views[1:]) if headers else ""
            inner = inner.replace(HEAD_MARK, heads, 1)
        os.makedirs(out_dir, exist_ok=True)
        stem = f"{name}" if state == "default" else f"{name}.{state}"
        fn = os.path.join(out_dir, f"{stem}.html")
        try:
            with open(fn, "w") as fh:
                fh.write(screen_html(name, state, inner, heights, lookup, f"{stem}.css", views[0][0] if views else ""))
            with open(os.path.join(out_dir, f"{stem}.css"), "w") as fh:
                fh.write(screen_css(rd, shell, name, state, main, lookup, findings, views, contents, headers))
        except PermissionError as exc:   # one locked screen must not take the others down (two users compile)
            findings.append(f"NOT WRITTEN: {exc.filename} (permission); the screen keeps its old file")
            continue
        written.append(fn)
    if written:
        print("screens:", " ".join(written))


# --- page ---------------------------------------------------------------------

HEADER = """/* GENERATED by scripts/penpot-to-gallery.py from the %s boards — do not edit.
   Penpot leads: draw the state, re-run the compiler. Resets live in base.css. */
"""

GALLERY_CSS = """
body { margin: 0; background: var(--surface-page); color: var(--text-body-color); padding: %(s40)s %(s24)s; }
h1 { margin: 0 0 %(s8)s; color: var(--text-h1-color); }
h2 { margin: %(s40)s 0 %(s16)s; color: var(--text-h2-color); }
h3 { margin: %(s24)s 0 %(s8)s; color: var(--text-h3-color); }
.lead { max-width: 70ch; margin: 0 0 %(s24)s; }
/* The page's own rows, cells and captions, addressed from the body: a bare `.row` reached
   every layer named row inside a component shown here (the settings table of a gate
   wrapped its two columns, on this page only). */
body > .row { display: flex; flex-wrap: wrap; gap: %(s24)s; align-items: flex-start; }
body > .row > .cell { display: flex; flex-direction: column; gap: %(s8)s; align-items: flex-start; }
body > .row > .cell > .cap { color: var(--text-meta-color); }
.on-page { padding: %(s16)s; border-radius: var(--radius-md); margin-top: %(s8)s; position: relative; background: var(--surface-page); }
body > .row > .ground { position: absolute; right: %(s8)s; top: %(s4)s; color: var(--text-meta-color); }
.findings { color: var(--text-small-color); max-width: 90ch; }
.findings li { margin-bottom: %(s4)s; }
.bar { display: flex; gap: %(s16)s; align-items: center; margin-bottom: %(s24)s; }
.ico { fill: currentColor; vertical-align: middle; }
.ico-cell { display: inline-flex; align-items: center; gap: %(s8)s; color: var(--text-body-color); }
.comp-grid { display: grid; gap: %(s16)s; align-items: stretch; width: 100%%; }
"""


def gallery_css(lookup: dict) -> str:
    """GALLERY_CSS with the spacing steps resolved by value (see space_var)."""
    return GALLERY_CSS % {"s4": space_var(lookup, 4), "s8": space_var(lookup, 8), "s16": space_var(lookup, 16), "s24": space_var(lookup, 24), "s40": space_var(lookup, 40)}



def gallery_html(pages: list, findings: list, lookup: dict) -> str:
    """pages = [(title, sections)]; sections = [(type, [(subtitle, inner html)])]."""
    parts = ["<!doctype html>", "<html lang=\"en\" data-theme=\"dark\">", "<head>", "<meta charset=\"utf-8\">",
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
             "<title>Design gallery</title>",
             "<link rel=\"stylesheet\" href=\"css/fonts.css\">", "<link rel=\"stylesheet\" href=\"css/base.css\">",
             "<link rel=\"stylesheet\" href=\"css/tokens.css\">", "<link rel=\"stylesheet\" href=\"css/primitives.css\">",
             "<link rel=\"stylesheet\" href=\"css/components.css\">",
             "<link rel=\"stylesheet\" href=\"css/motion.css\">",
             "<script src=\"js/vendor/highlight.min.js\" defer></script>",   # code blocks of a (prose) sample / rendered Markdown
             "<script src=\"js/base.js\" defer></script>",
             f"<style>{gallery_css(lookup)}</style>", "</head>",
             "<body class=\"typo-body\">",
             "<div class=\"bar\"><h1 class=\"typo-h1\">Primitives</h1>"
             "<button class=\"prim-reset typo-small\" style=\"color:var(--text-small-color)\" "
             "onclick=\"var h=document.documentElement;h.dataset.theme=h.dataset.theme==='dark'?'light':'dark'\">"
             "toggle light / dark</button></div>",
             "<p class=\"lead typo-small\">Compiled from the prim/* and comp/* boards in Penpot. Every element is live: the states you "
             "draw there appear here when you hover, press, Tab or click.</p>"]
    for i, (title, sections) in enumerate(pages):
        if i:
            parts.append(f"<h1 class=\"typo-h1\" style=\"margin-top:{space_var(lookup, 40)}\">{html.escape(title)}</h1>")
        for ptype, stills in sections:
            # the id is the section's address: the copy on a Penpot board points here
            # (gallery.html#notify), so a change is checked where it lands
            parts.append(f"<h2 id=\"{html.escape(ptype)}\" class=\"typo-h2\">{html.escape(ptype)}</h2>")
            for subtitle, inner in stills:
                if ptype == "page":   # the shell once, on its own ground, live: fold the menu, scroll
                    parts.append(f"<div class=\"row on-page\">{inner}</div>")
                    continue
                # every row once, on the page ground: surface.page is the one base (gray.10,
                # user 2026-11-05); boxes on it (forms, teasers) are gray.00 with alpha, so a
                # second ground row per element showed nothing the first did not
                if subtitle:
                    parts.append(f"<h3 class=\"typo-h3\">{html.escape(subtitle)}</h3>")
                parts.append(f"<div class=\"row on-page\">{inner}<span class=\"ground typo-meta\">on surface.page</span></div>")
    sprite_path = os.path.join(UI, "icons", "icons.svg")
    if os.path.exists(sprite_path):
        names = re.findall(r'<symbol id="([^"]+)"', open(sprite_path).read())
        if names:
            parts.append("<h2 id=\"icons\" class=\"typo-h2\">icons</h2>")
            for size, cap in (("icon.sm", "typo-small"), ("icon.md", "typo-body"), ("icon.lg", "typo-h3")):
                row = "".join(f"<span class=\"ico-cell {cap}\"><svg class=\"ico\" style=\"width:{var(size)};height:{var(size)}\">"
                              f"<use href=\"icons/icons.svg#{n}\"/></svg>{html.escape(n)}</span>" for n in names)
                parts.append(f"<div class=\"row on-page\">{row}<span class=\"ground typo-meta\">{size} beside {cap[5:]}</span></div>")
        # an icon copy whose component was deleted or renamed still names its old symbol and
        # shows nothing (the bucket of the page's float trigger pointed at a deleted
        # `bucketx`, 2026-11-18): say so instead of leaving a silent hole
        for missing in sorted(set(re.findall(r'icons/icons\.svg#([^"]+)"', "".join(parts))) - set(names)):
            findings.append(f"icon '{missing}' is used but 04 icons has no board ico/{missing} (component deleted or renamed?); swap the icon on the copy")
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


def board_frames(board: dict, rd: Reader) -> list[dict]:
    """The frames a board holds for the compiler.

    A board may be laid out as a style-guide page: `header` (the headline), `body` with
    `content` (the drawn frames) and `copy` (the description for whoever opens the
    file). That furniture is for the reader in Penpot and no part of the family: where
    a board has `body > content`, the children of `content` are the board's frames, as
    if they stood on the board itself. A board without it is read as before."""
    kids = [o for o in rd.children(board) if o["type"] == "frame"]
    body = next((o for o in kids if norm(o["name"]) == "body"), None)
    content = next((o for o in rd.children(body) if o["type"] == "frame" and norm(o["name"]) == "content"), None) if body else None
    return [o for o in rd.children(content) if o["type"] == "frame"] if content else kids


# Words of the board template the user clones (99 scratch): a board that still carries
# one of them has no copy of its own yet.
COPY_PLACEHOLDERS = ("HIER EIN JUMPMARK", "ich will hier die links", "2-3 Sätze", "1-3 Sätze")
COPY_PATH = re.compile(r"\b(?:apps|scripts|assets|packages|docker)/[\w./-]+\.\w+")
COPY_ANCHOR = re.compile(r"gallery\.html#([\w-]+)")
COPY_TOKENS = re.compile(r"\b((?:motion|delay|curve|scale|alpha)\.[\w-]+)\.\*")   # a token group named in the copy: motion.trigger.*


def copy_findings(board: dict, rd: Reader, sections: set[str]) -> list[str]:
    """What the description on a style-guide board promises and the repository no longer
    keeps. The copy tells the reader which files a board compiles into and where the
    gallery shows it; nobody rereads it, so it is checked on every compile instead:
    a named file must exist, a `search for:` marker must occur in the file named
    before it, a gallery anchor must be a section of this run, and the headline must be
    the board's own name. Whether a describing sentence is still true is not checked -
    those are kept short for that reason."""
    kids = [o for o in rd.children(board) if o["type"] == "frame"]
    body = next((o for o in kids if norm(o["name"]) == "body"), None)
    if not body or not any(norm(o["name"]) == "content" for o in rd.children(body)):
        return []
    label = norm(board["name"])
    out = []

    def paragraphs(shape):
        sets = ((shape.get("content") or {}).get("children") or [])
        return ["".join(leaf.get("text", "") for leaf in para.get("children") or []).strip()
                for pset in sets for para in pset.get("children") or []]

    def texts(frame):
        for ch in rd.children(frame):
            if ch["type"] == "text":
                yield ch
            elif ch["type"] in ("frame", "group"):
                yield from texts(ch)

    header = next((o for o in kids if norm(o["name"]) == "header"), None)
    headline = " ".join(t for sh in (texts(header) if header else []) for t in paragraphs(sh))
    # The headline is the designer's wording (`navigation` on prim/nav). Only what the
    # cloned template left behind is reported: no headline, or another board's address
    stale = re.fullmatch(r"\w+\s*/\s*[\w-]+", headline.strip()) and norm(headline.strip()) != label
    if header and (not headline.strip() or stale):
        out.append(f"{label}: the headline reads {headline!r}; it is still the template's, name the board")
    copy = next((o for o in rd.children(body) if o["type"] == "frame" and norm(o["name"]) == "copy"), None)
    if copy is None:
        return out
    root = os.path.join(HERE, "..")
    placeholder = False
    for shape in texts(copy):
        last = None   # the file a following `search for:` line refers to
        for para in paragraphs(shape):
            placeholder = placeholder or any(w in para for w in COPY_PLACEHOLDERS)
            for path in COPY_PATH.findall(para):
                last = path if os.path.isfile(os.path.join(root, path)) else None
                if last is None:
                    out.append(f"{label}: the copy names {path}, which does not exist")
            if para.lower().startswith("search for:") and last:
                marker = para.split(":", 1)[1].strip()
                with open(os.path.join(root, last), errors="replace") as fh:
                    if marker not in fh.read():
                        out.append(f"{label}: the copy says to search {last} for {marker!r}; it is not in the file")
            for sec in COPY_ANCHOR.findall(para):
                if sec not in sections:
                    out.append(f"{label}: the copy links to gallery.html#{sec}; the gallery has no such section")
            for group in COPY_TOKENS.findall(para):
                if not any(name.startswith(group + ".") for name in getattr(rd, "lookup", {})):
                    out.append(f"{label}: the copy names the tokens {group}.*; no token of that group exists")
    if placeholder:
        out.append(f"{label}: the copy still holds the template's placeholder text")
    return out


def motion_board_findings(file: dict, lookup: dict) -> list[str]:
    """Lines of the board `tok / motion` (page 00 tokens) that no longer say what their
    token says. Motion, scale and alpha tokens sit on no shape, so that board is where
    the designer reads them; it is a transcript written by penpot-motion-board.py, and
    a transcript goes stale the moment a token changes. Each line is a text layer
    `row <token>` ending in the value; a line pointing to another token names it."""
    page = page_by_name(file, "00 tokens")
    if page is None:
        return []
    objs = page["objects"]
    kids = children_index(objs)
    board = next((o for o in objs.values() if o["type"] == "frame" and norm(o.get("name", "")) == "tok/motion"), None)
    if board is None:
        return []
    rows = {}

    def walk(o):
        for k in kids.get(o["id"], []):
            ch = objs[k]
            if ch["type"] == "text" and ch.get("name", "").startswith("row "):
                rows[ch["name"][4:]] = text_of(ch.get("content") or {})
            elif ch["type"] in ("frame", "group"):
                walk(ch)

    walk(board)
    tokens = {n: t for n, t in lookup.items() if n.split(".")[0] in ("motion", "delay", "curve", "scale", "alpha")}
    wrong = []
    for name, tok in tokens.items():
        fields = [f.strip() for f in rows.get(name, "").split("·")]
        raw = str(tok["$value"])
        bend = curve_of(lookup, name)
        value = f"{float(resolve(raw, lookup)):g}"
        if name not in rows:
            wrong.append(f"{name} (no line)")
        elif bend:                      # a line that names a curve ends in the curve, not in a number
            if fields[-1] != bend:
                wrong.append(f"{name} (is the curve {bend})")
        elif fields[-1].removesuffix("ms").strip() != value or (raw.startswith("{") and raw[1:-1] not in fields):
            wrong.append(f"{name} (is {raw.strip('{}')} = {value})")
    wrong += [f"{name} (no such token)" for name in rows if name not in tokens]
    if not wrong:
        return []
    return [f"tok/motion: {len(wrong)} line(s) out of date: {', '.join(sorted(wrong)[:6])}{' ...' if len(wrong) > 6 else ''}"
            f" - run scripts/penpot-motion-board.py"]


def motion_token_findings(lookup: dict) -> list[str]:
    """Curve and delay tokens that change nothing. A token belongs to a type through its
    name alone, so a slip in the name is silent: curve.view-tab.highlighter (no s) is a
    valid token that no movement ever reads. Reported: a curve.* or delay.* assignment
    whose motion token does not exist or is one the compiler does not turn into a
    transition, and a curve assignment that points to no curve."""
    out = []
    for name in sorted(lookup):
        parts = name.split(".")
        if parts[0] not in ("curve", "delay") or len(parts) < 3:
            continue                                    # delay.short: a base value
        if parts[0] == "curve" and len(parts) == 3 and all(f"curve.{parts[1]}.{k}" in lookup for k in ("x1", "y1", "x2", "y2")):
            continue                                    # curve.spring.x1: one number of a curve
        ptype, aspect = parts[1], ".".join(parts[2:])
        motion = f"motion.{ptype}.{aspect}"
        if motion not in lookup:
            known = sorted(n for n in lookup if n.startswith(f"motion.{ptype}."))
            hint = f"; {ptype} has {', '.join(known)}" if known else f"; nothing is called motion.{ptype}.* - check the type's name"
            out.append(f"{name}: does nothing, there is no {motion}{hint}")
        elif aspect not in MOTION_ASKED.get(ptype, ()):
            out.append(f"{name}: does nothing, {motion} is not a transition the compiler builds (an animation or script reads it)")
        elif parts[0] == "curve" and curve_of(lookup, name) is None:
            out.append(f"{name}: does nothing, its value {lookup[name]['$value']!r} points to no curve; "
                       f"use one number of a curve, e.g. {{curve.spring.x1}}")
    return out


COLLAPSED_PATTERN = "vocab.collapsed.command"


def collapsed_command_rules(file: dict) -> list[str]:
    """What a collapsed command shows, from the one pattern that draws it.

    A command in the chat folds to its header on a click and opens again. The drawing
    says how that looks once (`vocab.collapsed.command`: the panel with its header, the
    rest switched off); the faces of the commands are derived frames with more in their
    panels than the pattern holds - the switch, the advanced part, the footer, the result.
    So the rule is told from what the pattern SHOWS: every part of a command's panel that
    is not among the pattern's visible parts is gone while the command is collapsed
    (`.is-collapsed`, set by the chat). Only commands fold; a step in a flow has its
    medium form for that."""
    for page in file["data"]["pagesIndex"].values():
        objs = page["objects"]
        for o in objs.values():
            if norm(o.get("name", "")) != COLLAPSED_PATTERN:
                continue
            panel = next((objs[k] for k in o.get("shapes", []) if k in objs and part_name(objs[k].get("name"))[0] == "panel"), None)
            if not panel:
                return []
            shown = [css_class(part_name(objs[k].get("name"))[0]) for k in panel.get("shapes", [])
                     if k in objs and not objs[k].get("hidden")]
            shown = [c for c in dict.fromkeys(shown) if c]
            if not shown:
                return []
            # the pattern's plain header stands for the component the faces carry (command-header), and
            # what the pattern's header does not hold - the switch - is gone from it as well
            header = next((objs[k] for k in panel.get("shapes", []) if k in objs and part_name(objs[k].get("name"))[0] == "header"), None)
            if "header" in shown:
                shown.append(COMMAND_HEADER)
            keep = "".join(f":not(.{c})" for c in shown)
            switch = header and any(norm(objs[k].get("name", "")).startswith("select-switch") and not objs[k].get("hidden")
                                    for k in header.get("shapes", []) if k in objs)
            face = f".{COMMAND_OF}.{COMMAND_OF}--large.{COMMAND_OF}--{COMMAND}[data-command][data-face].is-collapsed > .panel"
            also = "" if switch else f",\n{face} > .{COMMAND_HEADER} > .select-switch"
            return [f"/* from {COLLAPSED_PATTERN}: a collapsed command shows what its pattern shows ({', '.join(shown)}) */\n"
                    # as specific as a face's own rules for its parts (they name the command and
                    # the face), and after them in the sheet: this one has the last word
                    f"{face} > {keep}{also} "
                    f"{{\n  display: none;\n}}"]
    return []


def _watcher(name: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HERE, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sizing_layers(file: dict) -> dict | None:
    """What the sizing watcher sees in the file as Penpot holds it: read before
    drop_stale_spacing_tokens() changes the copy in memory. None if the watcher fails;
    sizing_findings() then says so."""
    try:
        return _watcher("penpot-sizing-check").layers_of(file)
    except BaseException:   # noqa: BLE001 - the watcher is a check, never a reason to stop (it may SystemExit)
        return None


def guard_findings(ref: str, lookup: dict) -> list[str]:
    """Stale tokens and unnoted overrides, from scripts/penpot-override-guard.py, and a
    full copy of the file for scripts/penpot-swap-restore.py and penpot-draw-restore.py.

    Why here: both states look fine in the editor and cost the copies their settings the
    next time a token is saved (2026-12-19: 13,500 layers rewritten by one save). Like the
    other watchers this is a check, never a reason to stop: if it fails, that is a finding."""
    try:
        return _watcher("penpot-override-guard").compile_findings(API, ref, lookup)
    except Exception as exc:   # noqa: BLE001 - see above
        return [f"guard: the check could not run ({exc}); stale tokens and unnoted overrides are not checked, no full copy was kept"]


def sizing_findings(file: dict, ref: str, layers: dict | None = None) -> list[str]:
    """What Penpot (or the designer) changed in the sizing of a layer since the last
    compile, from scripts/penpot-sizing-check.py.

    Why here: Penpot sets Fill to Fix on its own when a frame is moved, pasted or made a
    component, and shows it nowhere; the columns of the form kit lost their Fill that way
    and it was found a day later (2026-12-06). A compile is the moment the drawing is read
    anyway. The watcher is a check, never a reason to stop: if it fails, that is a finding."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("penpot_sizing_check", os.path.join(HERE, "penpot-sizing-check.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compile_findings(file, ref, layers=layers)
    except Exception as exc:   # noqa: BLE001 - see above
        return [f"sizing: the watcher could not run ({exc}); sizing flips are not checked"]


def component_findings(file: dict, ref: str) -> list[str]:
    """Copies without a main and components lost since the last compile, from
    scripts/penpot-component-check.py.

    Why here: cutting and pasting a frame that holds mains deletes the components and
    leaves copies that look the same; the mains of prim / input went that way and it was
    found two days later (2026-12-06). Like the sizing watcher this is a check, never a
    reason to stop: if it fails, that is a finding."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("penpot_component_check", os.path.join(HERE, "penpot-component-check.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.compile_findings(file, ref)
    except Exception as exc:   # noqa: BLE001 - see above
        return [f"components: the watcher could not run ({exc}); lost mains are not checked"]


def parse_states(board: dict, rd: Reader) -> dict:
    """{type: {variant: {state: frame}}} for one prim/<family> board.

    A board holds a family; a frame's first dot-segment is its type, which must
    start with the family name: `select-pulldown.open` and `select-chip.selected`
    both live on prim/select. Hyphens say which thing, dots say which state."""
    family = norm(board["name"]).split("/", 1)[1]
    out = {}

    def register(o, nested=False):
        name, sample = typename(o["name"]), None
        if (m := SAMPLE.match(name)):           # `card-tile.default (long)`: a content sample of that state
            name, sample = typename(m.group(1)), m.group(2)
        parts = name.split(".")
        ptype = parts[0]
        if ptype == COMMAND and sample and (is_form(sample) or sample == ALL_COMMANDS) and len(parts) >= 2 and parts[1] in COMMAND_FACES:
            # a face of a command: a form of the vocabulary's step (see COMMAND)
            if not nested:
                rd.commands.setdefault((COMMAND_OF, ".".join(parts[2:]), COMMAND_FACES[parts[1]]), []).append((sample, parts[1], o))
            return
        if sample and is_form(sample) and not ptype.startswith(family) and len(parts) >= 2 and parts[1] in STATES:
            # the forms of the vocabularies may fill a board of their own, whatever it is
            # called: a form names its type and its vocabulary, that is address enough
            if not nested:
                rd.samples.setdefault((ptype, ".".join(parts[2:]), parts[1]), []).append((sample, o))
            return
        if (not ptype.startswith(family) or len(parts) < 2) and not (not nested and guest_type(o, family)):
            # a frame of another family on this board (`list.default` on comp/setting-row) is a
            # stage: it shows this family's rows in context and is compiled where it belongs.
            # (A family without a board of its own is compiled here: guest_type.)
            if norm(name).lower().startswith("playground"):
                pass   # a sketch beside the boards: looked at, never compiled, nothing to report
            elif not nested and not (len(parts) >= 2 and parts[1] in STATES):
                rd.findings.append(f"{family}: frame {o['name']!r} ignored (expected {family}[-kind].<state>[.<variant>])")
            elif not nested:
                rd.stages.append(o)
            return
        state, variant = parts[1], ".".join(parts[2:])
        if state not in STATES:
            if not nested:
                rd.findings.append(f"{ptype}: unknown state {state!r} in {o['name']!r}")
            return
        variants = out.setdefault(ptype, {})
        if sample:
            if not nested:   # a sample inside a container is content of the container, shown there
                rd.samples.setdefault((ptype, variant, state), []).append((sample, o))
            return
        if state in variants.setdefault(variant, {}):
            if not nested:   # the one drawn in a container is the same frame the container places
                rd.findings.append(f"{ptype}: {o['name']!r} exists twice; the first one wins")
            return
        variants[variant][state] = o
        MAIN_TOKENS.setdefault((ptype, state, variant), o.get("appliedTokens") or {})
        MAIN_SIZE.setdefault((ptype, state, variant), (o.get("width"), o.get("height")))

    # `<type>.<state>.phone` is that type on a phone, the main the layouts of page "06 mobile"
    # are built from. The browser gets a phone's look from css/phone.css, written by hand on
    # the same markup, so nothing is compiled from it (2026-12-26)
    tops = [o for o in board_frames(board, rd) if "phone" not in typename(o["name"]).split(".")[2:]]
    for o in tops:
        register(o)
    # The states of one type may be drawn inside a container of the family (the rows
    # inside `list.default`): the container is their stage, the designer judges them in
    # context. Second pass, so a frame on the board always wins over one in a container,
    # and silent: a part that happens to carry a dotted name (`select-pulldown.title`)
    # is not a state. Only originals count - a library instance has a component id and
    # is placed, not defined, here.
    for o in tops:
        for ch in rd.children(o):
            if ch["type"] == "frame" and not ch.get("componentId"):
                register(ch, nested=True)
    # a type drawn inside another frame of the board (rows in list.default) is shown by
    # that container; the gallery needs no cards of its own for it. An absolute child
    # is not staged: it is pinned onto its container (the dot on a notify), a
    # decoration, and its own cards stay
    # A `playground` frame is the user's look sketch, not a container of the family: a
    # vocab sidebar sketched there must not hide every vocab card from the gallery
    # (the whole family vanished without a word, 2026-11-11)
    for o in tops:
        if typename(o["name"]).startswith("playground"):
            continue
        for ch in rd.children(o):
            seg = typename(ch.get("name", "")).split(".")
            # `select-pulldown.title` is a part that carries its family's name, no state of the
            # pulldown: it took the pulldown's own cards from the gallery (2026-12-23)
            if (ch["type"] == "frame" and len(seg) >= 2 and seg[1] in STATES and seg[0] in out and seg[0] != typename(o["name"]).split(".")[0]
                    and not ch.get("layoutItemAbsolute")):
                rd.staged.add(seg[0])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--out-css", default=os.path.join(UI, "css", "primitives.css"))
    ap.add_argument("--out-html", default=os.path.join(UI, "gallery.html"))
    ap.add_argument("--out-components-css", default=os.path.join(UI, "css", "components.css"))
    ap.add_argument("--out-screens", default=os.path.join(UI, "next"), help="folder of the compiled screens (03 screens)")
    ap.add_argument("--out-defaults", default=os.path.join(HERE, "..", "lib", "mora02_core", "src", "mora02_core", "pipeline", "defaults", "vocab_defaults.json"),
                    help="the values the drawn forms start on, read by the vocabulary as its defaults")
    args = ap.parse_args()

    global API
    API = Penpot()
    file = API.file(args.file)
    lookup = token_lookup(file)
    watched = sizing_layers(file)                     # the file as Penpot holds it, tokens and all
    stale = drop_stale_spacing_tokens(file, lookup)   # before anything reads a layer
    name_icon_copies(file)
    name_expander_kinds(file)
    name_picked_texts(file)
    name_copied_texts(file)
    findings, pages, outs = stale, [], {"prim/": args.out_css, "comp/": args.out_components_css}
    described = []   # (board, its page's reader): style-guide boards, their copy is checked at the end
    pages_css = {}   # prefix -> the rules of that page, as they are written
    for page_name, prefix, title in PAGES:
        page = page_by_name(file, page_name)
        if page is None:
            findings.append(f"page {page_name!r} not found")
            continue
        objs = page["objects"]
        rd = Reader(objs, children_index(objs), findings)
        rd.lookup = lookup   # gradient stops are matched to colour tokens by value
        # a copy's main usually lives on another page (prim/* for a comp/* copy): shape-ref
        # lookups need the whole file, the page index alone found nothing (2026-11-05)
        rd.all = {oid: o for pg in file["data"]["pagesIndex"].values() for oid, o in pg["objects"].items()}
        css, sections, boards = [HEADER % f"{prefix}*"], [], []
        global SAY_LESS
        SAY_LESS = prefix == "comp/"
        if SAY_LESS:
            # what reaches into a component from outside: the primitives compiled a moment ago,
            # the hand-written sheets beside them, and the pages with styles of their own (a lab)
            reach_scan("\n".join(pages_css.get("prim/", [])))
            ui = os.path.dirname(os.path.dirname(os.path.abspath(args.out_components_css)))
            for name in ("base.css", "screen.css"):
                path = os.path.join(ui, "css", name)
                if os.path.exists(path):
                    reach_scan(open(path).read())
            for name in sorted(os.listdir(ui)) if os.path.isdir(ui) else []:
                if name.endswith(".html") and os.path.abspath(os.path.join(ui, name)) != os.path.abspath(args.out_html):
                    reach_scan("\n".join(re.findall(r"<style[^>]*>(.*?)</style>", open(os.path.join(ui, name)).read(), flags=re.S)))
        pages_css[prefix] = css
        KNOWN_TYPES.update(declared_types(file))   # also what a later page draws: a copy of it may stand on this one
        for k in rd.kids.get("00000000-0000-0000-0000-000000000000", []):
            board = objs[k]
            if board["type"] != "frame" or not norm(board["name"]).startswith(prefix):
                continue
            boards.append(parse_states(board, rd))
            described.append((board, rd))
            KNOWN_TYPES.update(boards[-1])   # before emitting: `list` holds `list-row` instances, whichever board comes first
        for types in boards:
            # a kind that extends another kind of the board (select-chip-row, select-chip) is
            # emitted after it: its markup is built from the other's
            for ptype in sorted(types, key=lambda t: sum(1 for u in types if t.startswith(u + "-"))):
                variants = types[ptype]
                emitter = EMITTERS.get(ptype) or (emit_component if prefix == "comp/" else emit_static if ptype.startswith("static-") else None)
                if emitter is None:
                    findings.append(f"{ptype}: drawn, but the compiler has no emitter for this type yet")
                    continue
                rules, stills = emitter(ptype, dict(sorted(variants.items(), key=lambda kv: (kv[0] != "", kv[0]))), rd, lookup, types)
                if rules and prefix == "prim/":
                    rules = own_parts(rules, ptype, findings)
                if rules:
                    css.append(f"/* {ptype} */\n{gather(rules)}")
                if stills and (ptype not in rd.staged or emitter is emit_component):   # staged: shown by its container; emit_component keeps only its samples
                    sections.append((ptype, stills))
        families = {t for types in boards for t in types}
        for frame in rd.stages:
            if instance_of(frame) is None:
                if norm(typename(frame["name"])).lower().startswith("playground"):
                    continue   # a sketch, see parse_states
                # a frame of another family with a valid state, but that family is compiled
                # nowhere (`chat-answer.default` on comp/chat-message): a naming slip, not a stage
                findings.append(f"{typename(frame['name'])!r}: no type of this board and no known type anywhere; "
                                f"rename it to <family>[-kind].<state> or draw it on its own comp/<family> board")
                continue
            first, cell, rules = stage_still(rd, frame, families)
            sections.append((first, cell))
            if rules:
                css.append(f"/* {typename(frame['name'])} staged on this board */\n{rules}")
        sections = [(t, [c for sec in sections if sec[0] == t for c in (sec[1] if isinstance(sec[1], list) else [("", sec[1])])])
                    for t in dict.fromkeys(t for t, _ in sections)]
        if prefix == "comp/":
            css.extend(collapsed_command_rules(file))
        css.insert(1, ground_rule({t for types in boards for t in types}))
        if prefix == "prim/":
            PRIM_TYPES.update(t for types in boards for t in types)
        try:
            with open(outs[prefix], "w") as fh:
                fh.write("\n\n".join(css) + "\n")
        except PermissionError as exc:   # one locked file must not take the whole gallery down
            findings.append(f"NOT WRITTEN: {exc.filename} (permission); the gallery shows the old css of this page")
        pages.append((title, sections))
    # a screen places its layers into copies of components: their rules reach in as well
    reach_scan("\n".join(pages_css.get("comp/", [])))
    name_screen_parts(file)
    global SAY_FONTS
    SAY_FONTS = True
    compile_screens(file, lookup, findings, args.out_screens)
    # after every page: a board's copy may point at a section of the other page, and the
    # files it names are the ones written just above
    section_ids = {t for _, secs in pages for t, _ in secs} | {"icons"}
    for board, brd in described:
        findings.extend(copy_findings(board, brd, section_ids))
    findings.extend(motion_board_findings(file, lookup))
    findings.extend(motion_token_findings(lookup))   # after every emitter ran: MOTION_ASKED is complete
    findings.extend(sizing_findings(file, args.file, watched))
    findings.extend(component_findings(file, args.file))
    findings.extend(guard_findings(args.file, lookup))
    # read by scripts/penpot-motion-board.py; generated, so it lives with the other output
    slots = os.path.join(HERE, "..", "output", "_default", "gallery", "motion-slots.json")
    try:
        os.makedirs(os.path.dirname(slots), exist_ok=True)
        with open(slots, "w") as fh:
            json.dump({t: sorted(a) for t, a in sorted(MOTION_ASKED.items())}, fh, indent=1)
    except OSError as exc:
        findings.append(f"NOT WRITTEN: {slots} ({exc.strerror}); tok / motion cannot show the free places")
    # One thing, one line: a screen is a copy of the shell, and what is said about a layer
    # of `page.default` need not be said again for every screen that shows it
    said_once, seen = [], set()
    for f in findings:
        shell = re.sub(r"^screen/[\w-]+/", "page.default/", f)
        if f in seen or (shell != f and shell in findings):
            continue
        seen.add(f)
        said_once.append(f)
    findings[:] = said_once
    write_defaults(args.out_defaults, findings)
    with open(args.out_html, "w") as fh:
        fh.write(gallery_html(pages, findings, lookup))
    print(args.out_css, "|", args.out_components_css, "|", args.out_html, "|", [s[0] for _, secs in pages for s in secs])
    for f in findings:
        print("  finding:", f)


def write_defaults(path: str, findings: list) -> None:
    """The starts the forms carry, as a file the vocabulary reads its defaults from.

    {vocabulary: {parameter: value}}, only what a form says; everything else stays the
    code's default. The file changes how flows run that do not set the parameter, so every
    change is said out loud, and nothing is written while a vocabulary could not be read
    (an empty file would silently put every default back)."""
    if FORM_DEFAULTS.pop(None, None):
        print("  defaults: NOT written, the vocabulary could not be read")
        return
    new = {op: dict(sorted(vals.items())) for op, vals in sorted(FORM_DEFAULTS.items()) if vals}
    try:
        with open(path) as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = {}
    for op in sorted(set(old) | set(new)):
        for param in sorted(set(old.get(op, {})) | set(new.get(op, {}))):
            was, now = old.get(op, {}).get(param), new.get(op, {}).get(param)
            if was != now:
                print(f"  defaults: {op}.{param}: " + (f"{was!r} -> {now!r}" if was is not None and now is not None
                                                      else f"starts on {now!r}" if was is None else f"{was!r} taken away, the code's default holds again"))
    if new == old:
        return
    try:
        tmp = path + ".tmp"   # replaced, not overwritten: the file may belong to another user of the machine
        with open(tmp, "w") as fh:
            json.dump(new, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        findings.append(f"NOT WRITTEN: {path} ({exc.strerror}); the forms' starts do not reach the vocabulary")


if __name__ == "__main__":
    main()
    if os.environ.get("PENPOT_OVERRIDES_JSON"):   # the reset script reads the compiler's own judgement
        with open(os.environ["PENPOT_OVERRIDES_JSON"], "w") as fh:
            json.dump(OVERRIDES, fh, indent=1)
