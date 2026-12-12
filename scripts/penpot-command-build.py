#!/usr/bin/env python3
"""Make the command form of a vocabulary: a copy of its drawn form, with the footer on.

A vocabulary's form (`vocab.default.large (<vocabulary>)`) is a step of a flow: the run
starts it, so its footer with the trigger is switched off. The same vocabulary called by
hand - a slash command in the chat - needs that trigger. Its form is the step's form
with the footer shown:

    command.default.large (<vocabulary>)

The copy is taken from the form as it stands now, hand-arranged or built, and stands on
its own: no link to the frame's main, the expander loosed as well; the rows stay copies
of their components. The ports go: a command is not wired to other steps. It is placed
under its form, all commands on one height.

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
    "/img": "image.generate", "/expand": "image.expand", "/upscale": "image.upscale", "/vid": "video.generate",
    "/pix": "pixeltext.render", "/gif": "gif.create", "/clip": "clip.generate", "/typ": "text.overlay",
    "/stock": "stock.search", "/search": "web.search", "/music": "music.generate", "/voice": "tts.speak",
}
GAP_BELOW = 200   # between the lowest form and the row of commands


def rects(objs: dict, ids: list) -> dict:
    return {s: tuple(round(fb.rect_of(objs[s])[k], 1) for k in ("~:x1", "~:y1", "~:width", "~:height")) for s in ids}


def main() -> None:
    ap = argparse.ArgumentParser(description="Copy vocabulary forms into command forms with the footer shown.")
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
    gone = []   # layers of command forms that are built again, children before their parents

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

    all_shapes, built = [], []
    for v, src in forms.items():
        name = f"command.default.large ({v})"
        if name in drawn:
            if not args.replace:
                print(f"{v:<18} is drawn already, left alone")
                continue
            fell(drawn[name]["~:id"])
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
        off = [new[s].get("~:name") for s in new if any(abs(a - b) > 0.5 for a, b in zip(was[s], now[s]))]
        if off:
            print(f"{v:<18} NOT BUILT: stacking the form as it stands moves {len(off)} layers, e.g. {off[:4]}")
            continue

        # the ports go, with what they hold
        for port in [new[c] for c in form["~:shapes"] if str(new[c].get("~:name", "")).startswith("static-port-")]:
            inside, todo = set(), [port["~:id"]]
            while todo:
                sid = todo.pop()
                inside.add(sid)
                todo.extend(new[sid].get("~:shapes", []))
            form["~:shapes"] = [c for c in form["~:shapes"] if c != port["~:id"]]
            shapes[:] = [o for o in shapes if o["~:id"] not in inside]
            for sid in inside:
                new.pop(sid)
        parts = list(reversed(panel["~:shapes"]))
        above = new[parts[parts.index(footer["~:id"]) - 1]]
        for o in [footer] + ([above] if "static-divider" in str(above.get("~:name", "")) else []):
            o.pop("~:hidden", None)
        fb.stack(new, form["~:id"], stacks, row_ids, beside)
        fr = fb.rect_of(form)
        fb.move(new, form["~:id"], fb.rect_of(src)["~:x1"] - fr["~:x1"], top - fr["~:y1"])
        fr = fb.rect_of(form)
        print(f"{v:<18} {len(shapes)} layers, x {fr['~:x1']:.0f} y {fr['~:y1']:.0f}, {fr['~:width']:.0f} x {fr['~:height']:.0f} "
              f"(form {fb.rect_of(src)['~:height']:.0f} high)")
        all_shapes.extend(shapes)
        built.append((v, form, shapes))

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
        print(f"{v:<18} {'as planned' if ok else f'NOT AS EXPECTED: missing {missing[:4]} order {order_off[:4]} listed {listed}'}")
    print(f"written, revision {revn} (read back in transit)")


if __name__ == "__main__":
    main()
