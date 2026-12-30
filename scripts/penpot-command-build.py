#!/usr/bin/env python3
"""Make the command forms of a vocabulary from its drawn form: footer on, typed inputs.

A vocabulary's form (`vocab.default.large (<vocabulary>)`) is a step of a flow: the run
starts it, so its footer with the trigger is switched off, and what a step before it can
hand over is picked from those steps (`row-source-*`). The same vocabulary called by
hand - a slash command in the chat - has no step before it and needs its triggers. A
command is a run with four faces, each a frame of its own:

    command.default.large (<vocabulary>)    not run yet: the form and the trigger that starts it
    command.edit.large (<vocabulary>)       run, its settings: the same form, the trigger runs it again
    command.busy.large (all)                running, its result to be: a stand-in where the result will show
    command.done.large (all)                run, its result: what the step made and what to do with it

The two that show a result look the same for every command, so they are drawn once
(ALL_COMMANDS); the chat writes the command's title into them. They are built from the
first command of a run that has its forms built.

The header is a component of its own, one main per face (HEADERS, on the board `comp / row`);
a face holds a copy of it and writes nothing but its title into it. To change every
header, change the mains. The switch in its middle (SWITCH, its keys SWITCH_WORDS) goes from the settings to the result and back; before the first run its result key is
disabled (SWITCH_FACE). The two forms are taken from the vocabulary's form as it stands
now, hand-arranged or built, and stand on their own: no link to the frame's main, the
expander loosed as well; the rows stay copies of their components. A result is the
frame of a step that runs or is done (RESULT_MAINS, the done one with its lamp lit) without
its settings expander and framed as the form is; the one that is done carries the footer
of the forms, the one that runs its Cancel as a small trigger.
What differs from the step's form:

  - the ports go: a command is not wired to other steps
  - a row that picks a text from a step before becomes a text area (TEXT_ROW), one that
    picks an image, a sound or a video becomes a drop zone (DROP_ROW)
  - what a step must be handed through its port has no row in the form; the command
    gets one on top of its first column, a drop zone named `input` (PORT_INPUT)
  - the footer is shown and holds the triggers of the state (TRIGGERS) in a copy of
    TRIGGER_ROW with the label switched off: the state's main trigger is the lit one,
    the others are the compact ones; what the row is drawn with beyond that is hidden

The default forms stand under the vocabularies' forms on one height, the other states
on one height each under them. Faces that are built again keep the column the designer
moved them to, one under the other. A vocabulary without an entry in TRIGGERS is not built.

Which vocabularies are commands is the chat's business (the classifier's prefixes and
the command palette); COMMANDS below names the vocabulary behind each prefix.

    penpot-command-build.py FILE                 show what would be built
    penpot-command-build.py FILE --write         build (the file's tab must be closed)
    penpot-command-build.py FILE --only a,b      only these vocabularies

A command form that is drawn already is left alone; --replace builds it again.
"""
import argparse
import copy
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
from penpot_api import t_add  # noqa: E402

_spec = importlib.util.spec_from_file_location("form_build", os.path.join(HERE, "penpot-form-build.py"))
fb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fb)

# slash prefix (apps/pilot/classifier.py, CMD_LIST in apps/pilot/ui/js/chat.js) -> vocabulary
COMMANDS = {
    "/img": "image.generate", "/sketch": "image.render", "/expand": "image.expand", "/upscale": "image.upscale", "/vid": "video.generate",
    "/pix": "pixeltext.render", "/gif": "gif.create", "/clip": "clip.generate", "/typ": "text.overlay",
    "/edit-image": "image.edit", "/stock": "stock.search", "/search": "web.search", "/music": "music.generate", "/voice": "tts.speak",
}
GAP_BELOW = 200   # between the lowest form and the row of commands
GAP_STATES = 100  # between the row of default forms and the row of done forms
GAP_MIN = 20      # a face that stood closer than this under the one before it is set anew
STATES = ("default", "edit", "busy", "done")
ALL_COMMANDS = "all"  # the tag of a face that is drawn once for every command (penpot-to-gallery.py reads it)
# The words on the triggers of each state, as the chat's panels carry them today
# (apps/pilot/ui/pages/*.html, js/*.js): (the main trigger or None, the others in order).
TRIGGERS = {
    "image.generate": {"default": ("Generate", []), "edit": ("Regenerate", []), "done": ("Download", ["Bucket", "Create New"])},
    "video.generate": {"default": ("Generate", []), "edit": ("Regenerate", []), "done": ("Download", ["Bucket", "Create New"])},
    "clip.generate": {"default": ("Assemble", []), "edit": ("Reassemble", []), "done": ("Download", ["Bucket", "Create New"])},
    "gif.create": {"default": ("Create", []), "edit": ("Recreate", []), "done": ("Download", ["Bucket", "Create New"])},
    "image.expand": {"default": ("Expand", []), "edit": ("Expand again", []), "done": ("Download", ["Bucket", "Create New"])},
    "image.render": {"default": ("Render", []), "edit": ("Render again", []), "done": ("Download", ["Bucket", "Create New"])},
    "image.upscale": {"default": ("Upscale", []), "edit": ("Upscale again", []), "done": ("Download", ["Bucket", "Create New"])},
    # the Edit Image family (vocab.FAMILIES): its form is drawn once, the mode picks the op
    "image.edit": {"default": ("Edit", []), "edit": ("Edit again", []), "done": ("Download", ["Bucket", "Create New"])},
}
# The faces that show a result are the frames of a step that runs / is done: header, settings, output.
RESULT_MAINS = {"busy": "vocab.busy.large", "done": "vocab.done.large"}
DOT = "static / static-dot."                   # the lamp in the header: static-dot.<state>.<tone>
FRAME_KEYS = ("~:strokes",)                    # what frames a panel; with the tokens named ~:stroke-*
SWITCH = "select-switch.default.compact.gray (2 keys)"   # between the settings and the result of a command, in the header
HEADER = "command-header"   # the header of a command, a component with a main per face; a copy says its title, no more
HEADERS = {"default": f"{HEADER}.default", "edit": f"{HEADER}.default.edit", "busy": f"{HEADER}.busy", "done": f"{HEADER}.done"}
LAMP = {"busy": (20, "icon.md"), "done": (24, "icon.lg")}   # how wide the lamp is while it is lit
HEADER_STEP = 32   # from one main of the header to the next, on the board of the rows
SIDE = (20, "space.020")        # the header's own space at the sides
PANEL_TOP = (16, "space.016")   # above the header: the panel's padding, on every face
SWITCH_WORDS = ("Settings", "Result")          # its keys
DISABLED_KEY = "select-switch-option.disabled.compact"   # a key that leads nowhere yet
# face -> (the key that is chosen, the keys that are disabled): a command that has not run has no result
SWITCH_FACE = {"default": (0, (1,)), "edit": (0, ()), "busy": (1, ()), "done": (1, ())}
TEXT_ROW = "row-textarea-fourth"   # a text typed by hand, whatever its length
DROP_ROW = "row-drop-fourth"       # an image, a sound or a video dropped by hand
PORT_INPUT = "input"               # the row for what a step takes through its port and a command has no port for
STEP_INPUT = "in"                  # a form's row for where a step's input comes from: the port's row in a command
TRIGGER_ROW = "row-trigger-full_compact"   # drawn with a label, compact triggers and a lit one (`trigger.*.blue`), the last


SMALL_TRIGGER = "trigger.default.compact.blue"   # what a lit trigger outside of a row is swapped for: no command holds a tall one


def rects(objs: dict, ids: list) -> dict:
    return {s: tuple(round(fb.rect_of(objs[s])[k], 1) for k in ("~:x1", "~:y1", "~:width", "~:height")) for s in ids}


def take_out(new: dict, shapes: list, o: dict) -> int:
    """Remove a part with all it holds from the shapes being built; returns the place it
    had among its parent's children."""
    inside, todo = set(), [o["~:id"]]
    while todo:
        sid = todo.pop()
        inside.add(sid)
        todo.extend(new[sid].get("~:shapes", []))
    holder = new[o["~:parent-id"]]
    at = holder["~:shapes"].index(o["~:id"])
    holder["~:shapes"] = [c for c in holder["~:shapes"] if c != o["~:id"]]
    shapes[:] = [x for x in shapes if x["~:id"] not in inside]
    for sid in inside:
        new.pop(sid)
    return at


def row_sources(objs: dict, everything: dict) -> dict:
    """{row type: (shape, the dict it lives in, is it the main)} - the row as it stands in
    the pattern form where the pattern holds one of its own, else the row's main."""
    found = {}

    def collect(sid):
        for c in objs[sid].get("~:shapes", []):
            o = objs[c]
            if fb.is_row(o):
                key = str(o["~:name"]).split(" (")[0].split(".")[0]
                if o.get("~:component-root") and key not in found:
                    found[key] = (o, objs, False)
            else:
                collect(c)

    pattern = [o for o in objs.values() if o.get("~:name") == fb.PATTERN and o.get("~:type") == "~:frame"]
    if len(pattern) == 1:
        collect(pattern[0]["~:id"])
    for o in everything.values():
        if o.get("~:main-instance") and o.get("~:component-root") and fb.is_row(o):
            found.setdefault(str(o["~:name"]).split(".")[0], (o, everything, True))
    return found


def copy_of_main(home: dict, main: dict, parent: dict) -> list:
    """The shapes of a new copy of a main component under `parent`, head first, made as
    the editor makes one: every layer points at its twin in the main."""
    rs, twins = fb.clone(home, main["~:id"], parent["~:id"], parent["~:id"])
    twin_of = {v: k for k, v in twins.items()}
    for o in rs:
        o["~:shape-ref"] = twin_of[o["~:id"]]
        for k in ("~:main-instance", "~:component-root", "~:touched"):
            o.pop(k, None)
    return rs


def main_named(everything: dict, name: str) -> dict:
    hits = [o for o in everything.values() if o.get("~:main-instance") and o.get("~:component-root") and o.get("~:name") == name]
    if len(hits) != 1:
        sys.exit(f"main {name!r}: {len(hits)} found, one is expected")
    return hits[0]


def result_main(everything: dict, state: str) -> dict:
    """The frame a result face is made from. A step that is done is drawn once plain
    (the lamp off) and once per tone with the lamp lit (`<main>.<tone>`); a command that
    has run keeps its lamp on, in the tone the running one pulses in."""
    if state != "done":
        return main_named(everything, RESULT_MAINS[state])
    busy = main_named(everything, RESULT_MAINS["busy"])
    header = fb.child_named(everything, fb.child_named(everything, busy, "panel"), "header")
    dots = fb.kids(everything, header, DOT)
    if len(dots) != 1:
        sys.exit(f"{RESULT_MAINS['busy']}: {len(dots)} lamps ({DOT}*) in its header, one is expected")
    tone = str(dots[0]["~:name"]).rsplit(".", 1)[-1]
    return main_named(everything, f"{RESULT_MAINS[state]}.{tone}")


def frame_like(panel: dict, like: dict) -> None:
    """A command is not a step of a flow: whatever face it shows, its panel is framed as
    its form is - not as a step that runs or is done."""
    for k in FRAME_KEYS:
        panel[k] = copy.deepcopy(like.get(k, []))
    tokens = {k: v for k, v in (panel.get("~:applied-tokens") or {}).items() if not k.startswith("~:stroke-")}
    tokens.update({k: v for k, v in (like.get("~:applied-tokens") or {}).items() if k.startswith("~:stroke-")})
    panel["~:applied-tokens"] = tokens


def write_label(new: dict, holder: dict, label: dict, word: str) -> None:
    """Words on a label inside a part that hugs it. A label drawn at a fixed width gets
    the width of its words - the part would not follow them otherwise."""
    grew = fb.set_text(label, word)
    if not str(label.get("~:grow-type", "")).endswith("auto-width"):
        leaf = label["~:content"]["~:children"][0]["~:children"][0]["~:children"][0]
        shown = word.upper() if str(leaf.get("~:text-transform", "")) == "uppercase" else word
        try:
            wide = fb.text_width(shown, str(leaf.get("~:font-family", "")), leaf.get("~:font-weight", 400),
                                 float(str(leaf.get("~:font-size", 0)).replace("px", "")),
                                 float(str(leaf.get("~:letter-spacing", 0) or 0).replace("px", "")))
        except ValueError:
            wide = None
        if wide:
            wide = -(-wide // 1)
            grew = wide - fb.rect_of(label)["~:width"]
            fb.set_width(label, wide)
            label["~:touched"] = fb.touched_with(label, "~:geometry-group")
    fb.grow_hug(new, holder, grew)


def key_kind(option: dict) -> str:
    name = str(option.get("~:name", ""))
    return "disabled" if ".disabled" in name else "chosen" if fb.is_chosen(option) else "plain"


def add_switch(new: dict, shapes: list, everything: dict, header: dict, face: str) -> None:
    """The switch between settings and result, in the middle of the header (user
    2026-12-30, before that a row of its own under it). It is taken out of the header's
    flow and pinned to its centre both ways: title and lamp are of different widths, in the
    flow the middle would wander with the title. Each key is drawn as the face asks:
    chosen, plain or disabled; a key drawn another way is swapped for a copy of that kind,
    as "swap component" does."""
    chosen, disabled = SWITCH_FACE[face]
    rs = copy_of_main(everything, main_named(everything, SWITCH), header)
    head = rs[0]
    head["~:component-root"] = True
    for o in rs:
        new[o["~:id"]] = o
    shapes.extend(rs)
    # listed bottom-up: right after the title (the last), so the Tab key comes to it after the title
    header["~:shapes"].insert(len(header["~:shapes"]) - 1, head["~:id"])
    options = fb.kids(new, head, "select-switch-option")
    kinds = {}   # how a key is drawn -> the main of a key drawn that way
    for o in options:
        kinds.setdefault(key_kind(o), next(m for m in everything.values()
                                           if m.get("~:main-instance") and m.get("~:component-id") == o.get("~:component-id")))
    off = [m for m in everything.values() if m.get("~:main-instance") and m.get("~:component-root") and m.get("~:name") == DISABLED_KEY]
    if len(off) == 1:
        kinds.setdefault("disabled", off[0])
    if not {"chosen", "plain"} <= set(kinds) or len(options) < len(SWITCH_WORDS):
        sys.exit(f"{SWITCH}: drawn with {len(options)} keys; a chosen and a plain one are needed, and {len(SWITCH_WORDS)} at least")
    for i, option in enumerate(options):
        if i >= len(SWITCH_WORDS):
            fb.hide(option)
            continue
        want = "chosen" if i == chosen else "disabled" if i in disabled else "plain"
        if want not in kinds:
            print(f"note: {SWITCH_WORDS[i]} is not drawn {want}: no main component {DISABLED_KEY!r}")
            want = "plain"
        if key_kind(option) != want:
            fresh = copy_of_main(everything, kinds[want], head)
            key = fresh[0]
            key["~:touched"] = ("TAG", "set", [f"~:swap-slot-{str(option['~:shape-ref'])[2:]}"])
            for k in [k for k in key if k.startswith("~:layout-item-")]:   # its place is the old key's
                key.pop(k)
            for k in [k for k in option if k.startswith("~:layout-item-")]:
                key[k] = option[k]
            for o in fresh:
                new[o["~:id"]] = o
            was, now = fb.rect_of(option), fb.rect_of(key)
            fb.move(new, key["~:id"], was["~:x1"] - now["~:x1"], was["~:y1"] - now["~:y1"])
            at = take_out(new, shapes, option)   # first: it gives the switch a new list of children
            head["~:shapes"].insert(at, key["~:id"])
            shapes.extend(fresh)
            option = key
        for label in fb.kids(new, option, "label", "text"):
            write_label(new, option, label, SWITCH_WORDS[i])
    # the switch hugs the keys that show and stands in the middle of the header
    shown = [o for o in fb.kids(new, head, "select-switch-option") if not o.get("~:hidden")]
    pad, gap = head.get("~:layout-padding") or {}, (head.get("~:layout-gap") or {}).get("~:column-gap", 0)
    fb.set_width(head, pad.get("~:p4", 0) + sum(fb.rect_of(o)["~:width"] for o in shown) + gap * (len(shown) - 1) + pad.get("~:p2", 0))
    head["~:touched"] = fb.touched_with(head, "~:geometry-group")
    head.update({"~:layout-item-absolute": True, "~:constraints-h": "~:center", "~:constraints-v": "~:center"})
    at, now = fb.rect_of(header), fb.rect_of(head)
    fb.move(new, head["~:id"], at["~:x1"] + (at["~:width"] - now["~:width"]) / 2 - now["~:x1"],
            at["~:y1"] + (at["~:height"] - now["~:height"]) / 2 - now["~:y1"])
    fb.flow_row(new, head)


def rows_board(everything: dict) -> dict:
    """The frame on the board `comp / row` that holds the mains of the rows."""
    board = next(o for o in everything.values() if o.get("~:name") == "comp / row" and o.get("~:type") == "~:frame")
    return fb.child_named(everything, fb.child_named(everything, board, "body"), "content")


def place_for_headers(everything: dict, holder: dict) -> tuple[float, float]:
    """Where the headers go among the rows (user 2026-12-30): under the last row of the right
    column, one under the other (HEADER_STEP) - there is room for four there, and a board is
    made taller by hand only."""
    x = max(fb.rect_of(o)["~:x1"] for o in fb.kids(everything, holder, "row-mixer-many"))
    low = max(fb.rect_of(everything[c])["~:y2"] for c in holder["~:shapes"] if fb.rect_of(everything[c])["~:x2"] > x)
    return x, low + 28


def make_header(everything: dict, form: dict, face: str, fid: str, into: dict, x: float, y: float) -> list:
    """A main of the commands' header (HEADERS), drawn once per face: the title as plain
    text - nothing in a command is named by hand, so no input-title -, the switch in the
    middle, the lamp. Made from the header of a vocabulary's form, whose words and lamp it
    keeps. The space at the sides is the header's own padding, so a copy says nothing but
    its title; the space above it is the panel's (PANEL_TOP). Only made while there is none:
    from then on the drawing in Penpot is the one that counts."""
    drawn = fb.child_named(everything, fb.child_named(everything, form, "panel"), "header")
    shapes, _ = fb.clone(everything, drawn["~:id"], form["~:parent-id"], form["~:frame-id"])
    new = {o["~:id"]: o for o in shapes}
    head = shapes[0]
    field = fb.kids(new, head, "input-title")[0]
    title = fb.kids(new, field, "", "text")[0]
    at = take_out(new, shapes, title)
    at = take_out(new, shapes, field)
    for k in fb.LINKS:
        title.pop(k, None)
    title.update({"~:name": "title", "~:parent-id": head["~:id"], "~:frame-id": head["~:id"]})
    new[title["~:id"]] = title
    shapes.append(title)
    head["~:shapes"].insert(at, title["~:id"])
    if face in RESULT_MAINS:   # the lamp of a step that runs or is done
        lamp = fb.kids(new, head, DOT)[0]
        panel = fb.child_named(everything, result_main(everything, face), "panel")
        lit = fb.kids(everything, fb.child_named(everything, panel, "header"), DOT)[0]
        fresh, _ = fb.clone(everything, lit["~:id"], head["~:id"], head["~:id"])   # as it is drawn there: a bar, wider than the dot's main
        wide, token = LAMP[face]   # said as a token: a bare width of a mark is not read by the compiler
        fb.set_width(fresh[0], wide)
        fresh[0]["~:applied-tokens"] = {**(fresh[0].get("~:applied-tokens") or {}), "~:width": token}
        fresh[0]["~:touched"] = fb.touched_with(fresh[0], "~:geometry-group")
        for o in fresh:
            new[o["~:id"]] = o
        at = take_out(new, shapes, lamp)   # first: it gives the header a new list of children
        head["~:shapes"].insert(at, fresh[0]["~:id"])
        shapes.extend(fresh)
    pad = {"~:p1": 0, "~:p2": SIDE[0], "~:p3": 0, "~:p4": SIDE[0]}
    tokens = {k: v for k, v in (head.get("~:applied-tokens") or {}).items() if k not in ("~:m1", "~:m2", "~:m3", "~:m4")}
    head.update({"~:name": HEADERS[face], "~:layout-padding": pad, "~:layout-item-h-sizing": "~:fix",
                 "~:applied-tokens": {**tokens, "~:p2": SIDE[1], "~:p4": SIDE[1]}})
    head.pop("~:layout-item-margin", None)
    fb.set_width(head, fb.rect_of(form)["~:width"])
    fb.set_height(head, fb.rect_of(title)["~:height"])
    r = fb.rect_of(head)
    for o in fb.kids(new, head):   # title at the left, lamp at the right, both on the middle line
        q = fb.rect_of(o)
        to = r["~:x1"] + SIDE[0] if o is title else r["~:x1"] + r["~:width"] - SIDE[0] - q["~:width"]
        fb.move(new, o["~:id"], to - q["~:x1"], r["~:y1"] + (r["~:height"] - q["~:height"]) / 2 - q["~:y1"])
    add_switch(new, shapes, everything, head, face)
    for o in shapes[1:]:
        o.pop("~:component-root", None)   # inside a main only the main itself is a root
    head.update({"~:parent-id": into["~:id"], "~:frame-id": into["~:id"]})
    head.update({"~:component-id": fb.t_uuid(), "~:component-file": f"~u{fid}", "~:component-root": True, "~:main-instance": True})
    fb.move(new, head["~:id"], x - r["~:x1"], y - r["~:y1"])
    return shapes


def small_triggers(new: dict, shapes: list, everything: dict, panel: dict) -> set:
    """The triggers a running step offers in its output (Cancel), small as every trigger of
    a command (user 2026-12-30: tall and small ones side by side are out). Swapped as
    "swap component" does; returns the frames around them, whose height follows."""
    around = set()
    for old in [o for o in new.values() if str(o.get("~:name", "")).startswith("trigger.") and ".compact" not in str(o["~:name"])]:
        words = fb.text_of(fb.kids(new, old, "", "text")[0]).strip()
        holder = new[old["~:parent-id"]]
        rs = copy_of_main(everything, main_named(everything, SMALL_TRIGGER), holder)
        head = rs[0]
        head["~:component-root"] = True
        for o in rs:
            new[o["~:id"]] = o
        was, now = fb.rect_of(old), fb.rect_of(head)
        fb.move(new, head["~:id"], was["~:x1"] - now["~:x1"], was["~:y1"] - now["~:y1"])
        at = take_out(new, shapes, old)   # first: it gives the holder a new list of children
        holder["~:shapes"].insert(at, head["~:id"])
        shapes.extend(rs)
        fb.grow_hug(new, head, fb.set_text(fb.kids(new, head, "", "text")[0], words))
        fb.flow_row(new, holder)
        fb.set_height(holder, fb.rect_of(holder)["~:height"] + fb.rect_of(head)["~:height"] - was["~:height"])
        up = new[holder["~:parent-id"]]
        while up["~:id"] != panel["~:id"]:
            around.add(up["~:id"])
            up = new[up["~:parent-id"]]
    return around


def set_header(new: dict, shapes: list, everything: dict, panel: dict, face: str, words: str, switch: bool = True) -> None:
    """The header of a face: a copy of its main (HEADERS) in the place of the one that is
    there, with the command's title; `switch` off where a command has no result to go to."""
    old = next(o for o in fb.kids(new, panel) if o["~:name"] == "header" or str(o["~:name"]).startswith(HEADER + "."))
    rs = copy_of_main(everything, main_named(everything, HEADERS[face]), panel)
    head = rs[0]
    head.update({"~:component-root": True, "~:layout-item-h-sizing": "~:fill"})
    for o in rs:
        new[o["~:id"]] = o
    at = take_out(new, shapes, old)   # first: it gives the panel a new list of children
    panel["~:shapes"].insert(at, head["~:id"])
    shapes.extend(rs)
    fb.move(new, head["~:id"], fb.rect_of(panel)["~:x1"] - fb.rect_of(head)["~:x1"], 0)
    by = fb.rect_of(panel)["~:width"] - fb.rect_of(head)["~:width"]
    if by:   # a wider form: what is pinned to the middle or stands at the right goes along
        fb.set_width(head, fb.rect_of(panel)["~:width"])
        for o in fb.kids(new, head):
            if o["~:name"] != "title":
                fb.move(new, o["~:id"], by / 2 if o.get("~:layout-item-absolute") else by, 0)
    fb.set_text(fb.child_named(new, head, "title"), words)
    if not switch:
        fb.hide(fb.kids(new, head, "select-switch")[0])
    panel["~:layout-padding"] = {**panel["~:layout-padding"], "~:p1": PANEL_TOP[0]}
    panel["~:applied-tokens"] = {**(panel.get("~:applied-tokens") or {}), "~:p1": PANEL_TOP[1]}


def title_of(objs: dict, panel: dict) -> str:
    """What the header of a form or a face says."""
    for head in fb.kids(objs, panel):
        if head["~:name"] == "header" or str(head["~:name"]).startswith(HEADER + "."):
            holder = (fb.kids(objs, head, "input-title") or [head])[0]
            return fb.text_of(fb.kids(objs, holder, "", "text")[0]).strip()
    return ""


def put(new: dict, shapes: list, sources: dict, key: str, into: dict, at: int, like: dict, in_expander: bool) -> dict:
    """A copy of the row `key` in the place of the row `like` (already taken out): its
    width, its position, its margins. From the main the copy is made as the editor's
    "swap component" makes it: every layer points at its twin in the main."""
    if key not in sources:
        sys.exit(f"no row {key!r}: neither in the pattern form nor as a main")
    src, home, is_main = sources[key]
    rs = copy_of_main(home, src, into) if is_main else fb.clone(home, src["~:id"], into["~:id"], into["~:id"])[0]
    head = rs[0]
    head["~:component-root"] = True
    for o in rs:
        new[o["~:id"]] = o
    for k in ("~:layout-item-margin", "~:layout-item-h-sizing"):   # its place among its neighbours is the old row's
        if k in like:
            head[k] = copy.deepcopy(like[k])
    # A row main carries the margins of a row in a column. Where the old row had none (a
    # footer indents what it holds itself), the copy has none either - it stood 20 px too
    # far in otherwise, once the editor laid the footer out (user 2026-12-14).
    margins = ("~:m1", "~:m2", "~:m3", "~:m4")
    own_margin = any((head.get("~:layout-item-margin") or {}).values())
    if "~:layout-item-margin" not in like and own_margin:
        head["~:layout-item-margin"] = {k: 0 for k in head["~:layout-item-margin"]}
    tokens = {k: v for k, v in (like.get("~:applied-tokens") or {}).items() if k in margins}
    kept = {k: v for k, v in (head.get("~:applied-tokens") or {}).items() if k not in margins}   # the main's margin tokens go with its margins
    if tokens or kept != (head.get("~:applied-tokens") or {}):
        head["~:applied-tokens"] = {**kept, **tokens}
    margin_differs = "~:layout-item-margin" not in like and own_margin
    fb.fit(new, head, fb.rect_of(like)["~:width"])
    was, now = fb.rect_of(like), fb.rect_of(head)
    fb.move(new, head["~:id"], was["~:x1"] - now["~:x1"], was["~:y1"] - now["~:y1"])
    # What the copy does not have from its main is marked as its own, or the editor takes
    # it back with the next change to the main: a drop row that filled its column stood
    # fixed again after its main was redrawn (2026-12-16).
    own = ["~:layout-item-h-sizing"] if "~:layout-item-h-sizing" in like else []
    head["~:touched"] = fb.touched_with(head, "~:name-group", *own, *(["~:layout-item-margin"] if in_expander or margin_differs else []))
    into["~:shapes"].insert(at, head["~:id"])
    shapes.extend(rs)
    return head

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
    ap = argparse.ArgumentParser(description="Make the command forms (default, done) of vocabularies from their forms.")
    ap.add_argument("file")
    ap.add_argument("--only", default="", help="comma list of vocabularies")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--replace", action="store_true", help="build a command form again that is drawn already")
    args = ap.parse_args()
    wanted = [v for v in COMMANDS.values() if not args.only or v in args.only.split(",")]

    api = fb.Penpot()
    fid = api.resolve_file(args.file)
    page_id, objs = fb.page_objects(api, fid)
    everything = fb.all_objects(api, fid)
    forms = {v: fb.frame_named(objs, f"vocab.default.large ({v})") for v in wanted}
    host = objs[next(iter(forms.values()))["~:parent-id"]]
    drawn = {str(o.get("~:name")): o for o in objs.values() if o.get("~:type") == "~:frame"}
    sources = row_sources(objs, everything)
    ops = {o.name: o for o in fb.vocab.all_ops()}
    fb.calibrate(o for sid, o in everything.items() if sid not in objs)   # the widths of the words that get written
    gone = []   # layers of command forms that are built again, children before their parents
    stood = {}  # name of a command form that is built again -> the rectangle it stood in

    def fell(sid):
        for c in objs[sid].get("~:shapes", []):
            fell(c)
        gone.append(sid)
    top = max(fb.rect_of(objs[c])["~:y2"] for c in host["~:shapes"]
              if not str(objs[c].get("~:name", "")).startswith("command.")) + GAP_BELOW
    there = [fb.rect_of(o)["~:y1"] for o in objs.values() if str(o.get("~:name", "")).startswith("command.default.large (")]
    if there:
        top = min(there)   # the row of commands that is there already
    hr = fb.rect_of(host)
    print(f"host {host.get('~:name')!r}: y {hr['~:y1']:.0f}..{hr['~:y2']:.0f}; commands stand at y {top:.0f}")

    def set_triggers(new, shapes, footer, v, state):
        """The row of triggers of a state in a footer, in the place of the row that is there."""
        drawn_rows = [new[c] for c in footer["~:shapes"] if fb.is_row(new[c])]
        if len(drawn_rows) != 1:
            print(f"{v:<18} {state:<8} NOT BUILT: the footer holds {len(drawn_rows)} rows, one is expected")
            return None
        like = drawn_rows[0]
        at = take_out(new, shapes, like)
        main_word, others = TRIGGERS[v][state]
        head = put(new, shapes, sources, TRIGGER_ROW, footer, at, like, False)
        for cell in fb.kids(new, head, "cell-label"):
            fb.hide(cell)
        field = fb.kids(new, head, "cell-field")[0]
        triggers = fb.kids(new, field, "trigger")
        lit = [t for t in triggers if str(t.get("~:name", "")).endswith(".blue")]
        compact = [t for t in triggers if t not in lit]
        if len(compact) < len(others) or (main_word and not lit):
            sys.exit(f"{TRIGGER_ROW} is drawn with {len(compact)} compact triggers and {len(lit)} lit; "
                     f"{v} {state} asks for {len(others)} and {1 if main_word else 0}")
        wanted = list(zip(compact, others)) + ([(lit[0], main_word)] if main_word else [])
        for extra in [t for t in triggers if all(t is not w for w, _ in wanted)]:
            fb.hide(extra)
        for trigger, word in wanted:
            for text in fb.kids(new, trigger, "", "text"):
                fb.grow_hug(new, trigger, fb.set_text(text, word))
        if fb.flow_row(new, field):
            print(f"{v:<18} {state:<8} note: the triggers do not fit one line, the row wraps")
        fb.stack(new, head["~:id"], {head["~:id"]}, set())
        return others + ([main_word] if main_word else [])

    all_shapes, built, components = [], [], []
    names = {str(o.get("~:name")) for o in everything.values() if o.get("~:main-instance")}
    like = next(f for v, f in forms.items() if v in TRIGGERS)
    shelf = rows_board(everything)
    left, high = place_for_headers(everything, shelf)
    for i, (face, name) in enumerate(HEADERS.items()):
        if name in names:
            continue
        rs = make_header(everything, like, face, fid, shelf, left, high + i * HEADER_STEP)
        everything.update({o["~:id"]: o for o in rs})
        all_shapes.extend(rs)
        components.append({"~:type": "~:add-component", "~:id": rs[0]["~:component-id"], "~:name": name, "~:path": "",
                           "~:main-instance-id": rs[0]["~:id"], "~:main-instance-page": f"~u{page_id}"})
        print(f"{name}: a new main component at x {fb.rect_of(rs[0])['~:x1']:.0f} y {fb.rect_of(rs[0])['~:y1']:.0f}")
    footers = {}   # vocabulary -> (shapes by id, panel, footer, the line above it) of a form built now
    for v, src, state in [(v, src, state) for v, src in forms.items() for state in STATES]:
        name = f"command.{state}.large ({ALL_COMMANDS if state in RESULT_MAINS else v})"
        if state in RESULT_MAINS and any(form["~:name"] == name for _, form, *_ in built):
            continue   # drawn once for all, in this run already
        if v not in TRIGGERS:
            if state == STATES[0]:
                print(f"{v:<18} NOT BUILT: no triggers written down for it (TRIGGERS)" + ("; its header only" if name in drawn and args.replace else ""))
            if name in drawn and args.replace:   # the face that is there keeps everything but its header; no result, no switch
                shapes, _ = fb.clone(objs, drawn[name]["~:id"], src["~:parent-id"], src["~:frame-id"])
                new = {o["~:id"]: o for o in shapes}
                form, panel = shapes[0], fb.child_named(new, shapes[0], "panel")
                set_header(new, shapes, everything, panel, state, title_of(new, panel), switch=False)
                fb.stack(new, form["~:id"], {form["~:id"], panel["~:id"]}, set())
                stood[name] = fb.rect_of(drawn[name])
                fell(drawn[name]["~:id"])
                all_shapes.extend(shapes)
                built.append((f"{v} {state}", form, shapes, state, fb.rect_of(src)["~:x1"]))
            continue
        if name in drawn:
            if state in RESULT_MAINS and (not args.replace or v not in footers):
                continue
            if not args.replace:
                print(f"{v:<18} {state:<8} is drawn already, left alone")
                continue
            stood[name] = fb.rect_of(drawn[name])
            fell(drawn[name]["~:id"])

        if state in RESULT_MAINS:
            # The result: the frame of a step that runs or is done, as a frame of its own.
            if v not in footers:
                print(f"{v:<18} {state:<8} NOT BUILT: it takes its footer from a form built in the same run")
                continue
            made_from = result_main(everything, state)
            shapes, _ = fb.clone(everything, made_from["~:id"], src["~:parent-id"], src["~:frame-id"])
            new = {o["~:id"]: o for o in shapes}
            form = shapes[0]
            form["~:name"] = name
            for k in fb.LINKS:
                form.pop(k, None)
            panel = fb.child_named(new, form, "panel")
            trial = copy.deepcopy(new)
            fb.stack(trial, form["~:id"], {form["~:id"], panel["~:id"]}, set())
            was, now = rects(new, list(new)), rects(trial, list(new))
            off = [new[x].get("~:name") for x in new if any(abs(a - b) > 0.5 for a, b in zip(was[x], now[x]))]
            if off:
                print(f"{v:<18} {state:<8} NOT BUILT: stacking {made_from['~:name']} as it stands moves {len(off)} layers, e.g. {off[:4]}")
                continue
            for port in [new[c] for c in form["~:shapes"] if str(new[c].get("~:name", "")).startswith("static-port-")]:
                take_out(new, shapes, port)
            take_out(new, shapes, fb.child_named(new, panel, "meta"))   # the settings: the switch leads to them
            from_new, from_panel, from_footer, from_line = footers[v]
            frame_like(panel, from_panel)
            set_header(new, shapes, everything, panel, state, ops[v].label or v)
            line = fb.child_named(from_new, from_panel, "static / static-divider")   # under the header, as the forms have it
            rs, _ = fb.clone(from_new, line["~:id"], panel["~:id"], panel["~:id"])
            for o in rs:
                new[o["~:id"]] = o
            shapes.extend(rs)
            panel["~:shapes"].insert(len(panel["~:shapes"]) - 1, rs[0]["~:id"])   # listed bottom-up, the header is the last
            fb.move(new, rs[0]["~:id"], fb.rect_of(panel)["~:x1"] - fb.rect_of(from_panel)["~:x1"], 0)
            footer = None
            if state == "busy":   # it runs: what it offers meanwhile stands in its output, as drawn
                around = small_triggers(new, shapes, everything, panel)
                fb.stack(new, form["~:id"], {form["~:id"], panel["~:id"]} | around, set())
                fr = fb.rect_of(form)
                print(f"{v:<18} {state:<8} {len(shapes)} layers, {fr['~:width']:.0f} x {fr['~:height']:.0f}; "
                      f"switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}")
                all_shapes.extend(shapes)
                built.append((f"{v} {state}", form, shapes, state, fb.rect_of(src)["~:x1"]))
                continue
            for part in [x for x in (from_line, from_footer) if x]:   # the line, then the footer under it
                rs, _ = fb.clone(from_new, part["~:id"], panel["~:id"], panel["~:id"])
                for o in rs:
                    new[o["~:id"]] = o
                shapes.extend(rs)
                panel["~:shapes"].insert(0, rs[0]["~:id"])
                fb.move(new, rs[0]["~:id"], fb.rect_of(panel)["~:x1"] - fb.rect_of(from_panel)["~:x1"], 0)
                footer = rs[0]
            words = set_triggers(new, shapes, footer, v, state)
            if words is None:
                continue
            fb.stack(new, form["~:id"], {form["~:id"], panel["~:id"], footer["~:id"]}, set())
            fr = fb.rect_of(form)
            print(f"{v:<18} {state:<8} {len(shapes)} layers, {fr['~:width']:.0f} x {fr['~:height']:.0f}; "
                  f"switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}; triggers {' | '.join(words)}")
            all_shapes.extend(shapes)
            built.append((f"{v} {state}", form, shapes, state, fb.rect_of(src)["~:x1"]))
            continue

        shapes, ids = fb.clone(objs, src["~:id"], src["~:parent-id"], src["~:frame-id"])
        new = {o["~:id"]: o for o in shapes}
        form = new[ids[src["~:id"]]]
        form["~:name"] = name
        for k in fb.LINKS:
            form.pop(k, None)
        panel = fb.child_named(new, form, "panel")
        cols = fb.child_named(new, panel, "cols")
        advanced = fb.child_named(new, panel, "advanced")
        footer = fb.child_named(new, panel, "footer")
        expander = fb.child_named(new, advanced, "form-expander")
        if expander.get("~:shape-ref"):
            fb.detach(new, everything, expander)
        ecols = fb.child_named(new, expander, "cols")
        frames = [form, panel, cols, advanced, expander, ecols, footer]
        columns = [new[c] for holder in (cols, ecols) for c in holder["~:shapes"] if str(new[c].get("~:name")) == "col"]
        stacks = {o["~:id"] for o in frames + columns}
        row_ids = {c for col in columns for c in col["~:shapes"] if fb.is_row(new[c])}
        # columns that stand side by side: more than one, and not on the same left edge
        beside = {h["~:id"] for h in (cols, ecols)
                  if len({round(fb.rect_of(new[c])["~:x1"]) for c in h["~:shapes"] if not new[c].get("~:hidden")}) > 1}

        # The stacking must give the form back as it stands - else it would not be this
        # form with a footer but another arrangement, and nothing is built from it.
        trial = copy.deepcopy(new)
        fb.stack(trial, form["~:id"], stacks, row_ids, beside)
        was, now = rects(new, list(new)), rects(trial, list(new))
        off = [new[x].get("~:name") for x in new if any(abs(a - b) > 0.5 for a, b in zip(was[x], now[x]))]
        if off:
            print(f"{v:<18} NOT BUILT: stacking the form as it stands moves {len(off)} layers, e.g. {off[:4]}")
            continue

        # the ports go, with what they hold
        for port in [new[c] for c in form["~:shapes"] if str(new[c].get("~:name", "")).startswith("static-port-")]:
            take_out(new, shapes, port)

        # What a step before would hand over is typed or dropped by hand here.
        params = {p.name: p for p in ops[v].params}
        op = ops[v]
        port_row = fb.vocab.Param(PORT_INPUT, takes=op.input_type) if op.consumes in ("one", "many") else None
        # the step's input row of a form (`(in)`, vocab-lab.js: where its picture comes from)
        # is the port's row of the command as well
        port_drawn = any(str(new[rid].get("~:name", "")).endswith((f"({PORT_INPUT})", f"({STEP_INPUT})")) for rid in row_ids)
        ecol_ids = set(ecols["~:shapes"])
        typed = []
        for rid in sorted(row_ids):
            row = new[rid]
            row_name = str(row.get("~:name", ""))
            bracket = row_name.partition(" (")[2].rstrip(")")
            p = params.get(bracket.partition("=")[0])
            if bracket in (PORT_INPUT, STEP_INPUT) and p is None and port_row is not None:
                p = port_row   # the form gives the port a row of its own: it stays where the designer put it
                if bracket == STEP_INPUT:
                    # ... and its words are the designer's: what the form's row says (Image) is
                    # what the drop zone says, not the parameter's name (Input)
                    said = [fb.text_of(t).strip() for c in fb.kids(new, row, "cell-label") for t in fb.kids(new, c, "label", "text")]
                    if said and said[0]:
                        p = fb.vocab.Param(PORT_INPUT, takes=op.input_type, label=said[0])
                bracket = PORT_INPUT
            if not row_name.startswith("row-source-") or p is None:
                continue
            # a source row may stand for a parameter that takes nothing (the designer's
            # choice of row): it holds a text all the same
            key = DROP_ROW if p.takes and str(p.takes) != "text" else TEXT_ROW
            into = new[row["~:parent-id"]]
            head = put(new, shapes, sources, key, into, take_out(new, shapes, row), row, into["~:id"] in ecol_ids)
            head["~:name"] = f"{key}.default ({bracket})"
            fb.label_row(new, head, p)
            row_ids.discard(rid)
            row_ids.add(head["~:id"])
            typed.append(f"{bracket}: {key}")

        # What a step must be handed through its port (the files of a clip, the image to
        # upscale) has no parameter and so no row; a command has no port either. It is
        # dropped by hand in a row of its own: where the form has one (`(input)`), else on
        # top of the first column. A port that may stay empty feeds a parameter that has
        # its row already (the prompt).
        if port_row is not None and not op.consumes_optional and not port_drawn:
            first = min((new[c] for c in cols["~:shapes"] if str(new[c].get("~:name")) == "col" and not new[c].get("~:hidden")),
                        key=lambda o: (fb.rect_of(o)["~:y1"], fb.rect_of(o)["~:x1"]))
            rows_there = [new[c] for c in reversed(first["~:shapes"]) if c in row_ids and not new[c].get("~:hidden")]
            if not rows_there:
                print(f"{v:<18} {state:<8} NOT BUILT: its first column holds no row to set the input row over")
                continue
            # It is set in as the rows of a form are. The row it goes over may be one that
            # runs from edge to edge (a list): its margins are not this row's.
            def set_in(o):
                return (o.get("~:layout-item-margin") or {}).get("~:m4", 0) > 0
            like = next((o for o in rows_there if set_in(o)), None) or next(
                (new[c] for c in sorted(row_ids) if set_in(new[c]) and not new[c].get("~:hidden")), rows_there[0])
            head = put(new, shapes, sources, DROP_ROW, first, first["~:shapes"].index(rows_there[0]["~:id"]) + 1, like, False)
            head["~:name"] = f"{DROP_ROW}.default ({PORT_INPUT})"
            fb.label_row(new, head, fb.vocab.Param(PORT_INPUT, takes=op.input_type))
            row_ids.add(head["~:id"])
            typed.insert(0, f"{PORT_INPUT} (the port): {DROP_ROW}")

        # the header, its switch on the settings; the result is disabled until the command has run
        set_header(new, shapes, everything, panel, state, title_of(new, panel))

        # The footer: shown, with the triggers of this state in one row, no label.
        parts = list(reversed(panel["~:shapes"]))
        above = new[parts[parts.index(footer["~:id"]) - 1]]
        line = above if "static-divider" in str(above.get("~:name", "")) else None
        for o in [footer] + ([line] if line else []):
            o.pop("~:hidden", None)
        words = set_triggers(new, shapes, footer, v, state)
        if words is None:
            continue
        footers[v] = (new, panel, footer, line)

        fb.stack(new, form["~:id"], stacks, row_ids, beside)
        fr = fb.rect_of(form)
        print(f"{v:<18} {state:<8} {len(shapes)} layers, {fr['~:width']:.0f} x {fr['~:height']:.0f} "
              f"(form {fb.rect_of(src)['~:height']:.0f} high); triggers {' | '.join(words)}"
              + f"; switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}"
              + (f"; typed by hand: {', '.join(typed)}" if typed else ""))
        all_shapes.extend(shapes)
        built.append((f"{v} {state}", form, shapes, state, fb.rect_of(src)["~:x1"]))

    # Each state stands on one height: the default forms where they stand, the next state
    # under the lowest of the one before - those built now and those that are there and stay.
    stay = [o for o in drawn.values() if o["~:id"] not in gone]
    row_top, lowest_before = top, top
    below = {}   # vocabulary -> the lower edge of its face placed last
    for state in STATES:
        there = [o for o in stay if str(o.get("~:name", "")).startswith(f"command.{state}.large (")]
        if state != STATES[0]:
            row_top = min(fb.rect_of(o)["~:y1"] for o in there) if there else lowest_before + GAP_STATES
        for label, form, shapes, st, x in built:
            if st == state:
                fr = fb.rect_of(form)
                v = label.split()[0]
                was = stood.get(str(form.get("~:name")))   # built again: where the designer left it
                column = [r for n, r in stood.items() if n.endswith(f"({v})")]
                to_x, to_y, how = x, row_top, ""
                if was and st in RESULT_MAINS:   # drawn once for all: it belongs to no vocabulary's column
                    to_x, to_y, how = was["~:x1"], was["~:y1"], " (where it stood)"
                elif column:   # this vocabulary's faces stood somewhere: one under the other, in that column
                    under = below.get(v)
                    if was and (under is None or was["~:y1"] >= under + GAP_MIN):
                        to_x, to_y, how = was["~:x1"], was["~:y1"], " (where it stood)"
                    else:
                        to_x, to_y, how = column[0]["~:x1"], under + GAP_STATES, " (under the face before it)"
                    below[v] = to_y + fr["~:height"]
                fb.move({o["~:id"]: o for o in shapes}, form["~:id"], to_x - fr["~:x1"], to_y - fr["~:y1"])
                print(f"{label:<27} at x {to_x:.0f} y {to_y:.0f}{how}")
        lowest_before = max([fb.rect_of(o)["~:y2"] for o in there] + [fb.rect_of(f)["~:y2"] for _, f, _, st, _ in built if st == state],
                            default=row_top)
    built = [(label, form, shapes) for label, form, shapes, _, _ in built]

    lowest = max((fb.rect_of(f)["~:y2"] for _, f, _ in built), default=0)
    if lowest > hr["~:y2"]:
        print(f"note: the commands reach y {lowest:.0f}, the host ends at {hr['~:y2']:.0f} - make the board taller by hand")
    if not args.write or not built:
        print("\n[shown only] --write builds them" if built else "\nnothing to build")
        return
    api.snapshot(fid, "before command-build")
    changes = [{"~:type": "~:del-obj", "~:id": sid, "~:page-id": f"~u{page_id}"} for sid in gone]
    revn = api.update_transit(fid, changes + t_add(all_shapes, page_id) + components)
    after = fb.page_objects(api, fid)[1]
    for v, form, shapes in built:
        missing = [o["~:name"] for o in shapes if o["~:id"] not in after]
        order_off = [o["~:name"] for o in shapes if o["~:id"] in after and "~:shapes" in o and after[o["~:id"]].get("~:shapes") != o["~:shapes"]]
        listed = form["~:id"] in after[form["~:parent-id"]].get("~:shapes", [])
        ok = not missing and not order_off and listed and not [sid for sid in gone if sid in after]
        print(f"{v:<27} {'as planned' if ok else f'NOT AS EXPECTED: missing {missing[:4]} order {order_off[:4]} listed {listed}'}")
    print(f"written, revision {revn} (read back in transit)")
    settle_overrides(api, fid)


if __name__ == "__main__":
    main()
