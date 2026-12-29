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

A switch in a row of its own under the header (FACES, SWITCH, its keys SWITCH_WORDS)
goes from the settings to the result and back; before the first run its result key is
disabled (SWITCH_FACE). The two forms are taken from the vocabulary's form as it stands
now, hand-arranged or built, and stand on their own: no link to the frame's main, the
expander loosed as well; the rows stay copies of their components. A result is the
frame of a step that runs or is done (RESULT_MAINS, the done one with its lamp lit) without
its settings expander and framed as the form is - the
switch takes its place; the one that is done carries the footer of the forms.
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
FACES = "faces"                                # the row under the header that holds the switch
SWITCH = "select-switch.default.compact.blue"  # between the settings and the result of a command
SWITCH_WORDS = ("Settings", "Result")          # its keys
DISABLED_KEY = "select-switch-option.disabled.compact"   # a key that leads nowhere yet
# face -> (the key that is chosen, the keys that are disabled): a command that has not run has no result
SWITCH_FACE = {"default": (0, (1,)), "edit": (0, ()), "busy": (1, ()), "done": (1, ())}
TEXT_ROW = "row-textarea-fourth"   # a text typed by hand, whatever its length
DROP_ROW = "row-drop-fourth"       # an image, a sound or a video dropped by hand
PORT_INPUT = "input"               # the row for what a step takes through its port and a command has no port for
STEP_INPUT = "in"                  # a form's row for where a step's input comes from: the port's row in a command
TRIGGER_ROW = "row-trigger-full"   # drawn with a label, compact triggers and a lit one (`trigger.*.blue`), the last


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


def add_switch(new: dict, shapes: list, everything: dict, panel: dict, face: str, line_from: tuple, line_below: bool) -> list:
    """The switch between settings and result, in a row of its own (FACES) under the
    header, between two lines - as the designer sketched it. Each key is drawn as the
    face asks: chosen, plain or disabled; a key drawn another way is swapped for a copy
    of that kind, as "swap component" does. `line_from`: (shapes by id, a line to copy,
    the panel it stands in). `line_below`: the panel has no line after the header yet.
    Returns notes for the report."""
    notes = []
    chosen, disabled = SWITCH_FACE[face]
    header = fb.child_named(new, panel, "header")
    rs, _ = fb.clone(new, header["~:id"], panel["~:id"], header["~:frame-id"], leave_out=lambda o: True)
    row = rs[0]
    for k in fb.LINKS:
        row.pop(k, None)
    row.update({"~:name": FACES, "~:shapes": [], "~:layout-justify-content": "~:center", "~:layout-align-items": "~:center"})
    new[row["~:id"]] = row
    shapes.append(row)

    def line():
        from_objs, like, from_panel = line_from
        ls, _ = fb.clone(from_objs, like["~:id"], panel["~:id"], panel["~:id"])
        for o in ls:
            new[o["~:id"]] = o
        shapes.extend(ls)
        fb.move(new, ls[0]["~:id"], fb.rect_of(panel)["~:x1"] - fb.rect_of(from_panel)["~:x1"], 0)
        return ls[0]["~:id"]
    lines = [line() for _ in range(2 if line_below else 1)]   # before the row joins the panel: `line_from` may be this panel
    at = panel["~:shapes"].index(header["~:id"])              # listed bottom-up: what follows the header stands before it
    panel["~:shapes"][at:at] = lines[1:] + [row["~:id"], lines[0]]

    rs = copy_of_main(everything, main_named(everything, SWITCH), row)
    head = rs[0]
    head["~:component-root"] = True
    for o in rs:
        new[o["~:id"]] = o
    shapes.extend(rs)
    row["~:shapes"].append(head["~:id"])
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
            notes.append(f"{SWITCH_WORDS[i]} is not drawn {want}: no main component {DISABLED_KEY!r}")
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
    # the switch hugs the keys that show; the row is as high as the switch and holds it in its middle
    shown = [o for o in fb.kids(new, head, "select-switch-option") if not o.get("~:hidden")]
    pad, gap = head.get("~:layout-padding") or {}, (head.get("~:layout-gap") or {}).get("~:column-gap", 0)
    fb.set_width(head, pad.get("~:p4", 0) + sum(fb.rect_of(o)["~:width"] for o in shown) + gap * (len(shown) - 1) + pad.get("~:p2", 0))
    head["~:touched"] = fb.touched_with(head, "~:geometry-group")
    fb.set_height(row, fb.rect_of(head)["~:height"])
    at, now = fb.rect_of(row), fb.rect_of(head)
    fb.move(new, head["~:id"], at["~:x1"] - now["~:x1"], at["~:y1"] - now["~:y1"])
    fb.flow_row(new, head)
    fb.flow_row(new, row)
    return notes


def first_line(objs: dict, panel: dict) -> dict:
    """The line under a panel's header."""
    return fb.child_named(objs, panel, "static / static-divider")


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

    all_shapes, built = [], []
    footers = {}   # vocabulary -> (shapes by id, panel, footer, the line above it) of a form built now
    for v, src, state in [(v, src, state) for v, src in forms.items() for state in STATES]:
        name = f"command.{state}.large ({ALL_COMMANDS if state in RESULT_MAINS else v})"
        if state in RESULT_MAINS and any(form["~:name"] == name for _, form, *_ in built):
            continue   # drawn once for all, in this run already
        if v not in TRIGGERS:
            if state == STATES[0]:
                print(f"{v:<18} NOT BUILT: no triggers written down for it (TRIGGERS)")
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
            header = fb.child_named(new, panel, "header")
            for title in fb.kids(new, header, "input-title"):
                for text in fb.kids(new, title, "", "text"):
                    fb.grow_hug(new, title, fb.set_text(text, ops[v].label or v))
            from_new, from_panel, from_footer, from_line = footers[v]
            frame_like(panel, from_panel)
            notes = add_switch(new, shapes, everything, panel, state, (from_new, first_line(from_new, from_panel), from_panel), True)
            footer = None
            if state == "busy":   # it runs: what it offers meanwhile stands in its output, as drawn
                fb.stack(new, form["~:id"], {form["~:id"], panel["~:id"]}, set())
                fr = fb.rect_of(form)
                print(f"{v:<18} {state:<8} {len(shapes)} layers, {fr['~:width']:.0f} x {fr['~:height']:.0f}; "
                      f"switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}" + "".join(f"; note: {n}" for n in notes))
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
                  f"switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}; triggers {' | '.join(words)}" + "".join(f"; note: {n}" for n in notes))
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

        # the switch: on the settings; the result is disabled until the command has run
        notes = add_switch(new, shapes, everything, panel, state, (new, first_line(new, panel), panel), False)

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
              + f"; switch on {SWITCH_WORDS[SWITCH_FACE[state][0]]}" + "".join(f"; note: {n}" for n in notes)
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
                if column:   # this vocabulary's faces stood somewhere: one under the other, in that column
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
    revn = api.update_transit(fid, changes + t_add(all_shapes, page_id))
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
