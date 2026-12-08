#!/usr/bin/env python3
"""Watch the components of a Penpot file: copies without a main, mains that went.

Why: a main component can be lost without a word from the editor. Cut and paste a
frame that holds mains, or duplicate it and delete the old one, and Penpot deletes
the components and leaves copies in their place; they look the same, and every
copy in every form still points at a component that is now in the bin. The mains
of prim / input went that way and it was found two days later, by chance
(2026-12-06). This script keeps which components were alive and tells the
difference on the next run.

Read-only: it never writes to Penpot. The way back is the editor: right-click a
copy, "Restore main component". Penpot keeps the shapes of a deleted component,
so the main comes back with its id and every copy is attached again.

Three things are reported:

  orphans  a copy whose component is deleted (or unknown to the file). Told on
           every run, with one place to click. Copies on the scratch page and in
           `playground ...` frames are sketches and left out.
  no main  a living component whose main is not on its page, or is no longer
           marked as the main.
  lost     compared with the snapshot before: a component that was alive then and
           is deleted now. Told once, at the run that sees it happen, also when
           nothing uses the component any more.

Components of a linked library belong to another file and are not looked at.

The compiler runs the same check on every compile (compile_findings) and shows
the result among its findings.

Usage:
  penpot-component-check.py FILE            snapshot + report against the previous one
  penpot-component-check.py FILE snapshot   snapshot only
  penpot-component-check.py FILE now        orphans and missing mains, no snapshot
Snapshots: output/_default/gallery/components/<file>_<YYMMDD-HHMMSS>.json

Exit code 1 when anything was found, so a caller can stop on it.
"""

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import Penpot  # noqa: E402

OUT = os.path.join(HERE, "..", "output", "_default", "gallery", "components")
ROOT = "00000000-0000-0000-0000-000000000000"
SKETCH_PAGES = ("99 scratch",)


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")


def is_sketch(name: str) -> bool:
    return (name or "").replace(" ", "").lower().startswith("playground")


def state_of(file: dict) -> dict:
    """{component id: {"name", "alive", "main" (True when the main is in place),
    "uses" (shapes that point at it, sketches left out), "place" (one of them)}}
    from a file as Penpot.file() returns it. A component the file does not know
    but a shape points at is kept too, as not alive and named by its id."""
    data = file["data"]
    comps = data.get("components", {})
    out = {}
    for cid, c in comps.items():
        page = data["pagesIndex"].get(c.get("mainInstancePage"), {})
        main = page.get("objects", {}).get(c.get("mainInstanceId"))
        out[cid] = {"name": "/".join(p for p in (c.get("path"), c.get("name")) if p),
                    "alive": not c.get("deleted"),
                    "main": bool(main and main.get("mainInstance") and main.get("componentId") == cid),
                    "uses": 0, "place": None}

    for page in data["pagesIndex"].values():
        if page.get("name") in SKETCH_PAGES:
            continue
        objs = page["objects"]

        def walk(o, path):
            name = o.get("name", "")
            if is_sketch(name):
                return
            here = path + [name]
            cid = o.get("componentId")
            if cid and o.get("componentFile") in (None, file["id"]) and not o.get("mainInstance"):
                rec = out.setdefault(cid, {"name": f"unknown component {cid[-6:]}", "alive": False,
                                           "main": False, "uses": 0, "place": None})
                rec["uses"] += 1
                # the place to click: a copy that stands on its own, not one nested in another
                if rec["place"] is None or (o.get("componentRoot") and not rec.get("_top")):
                    rec["place"] = f"{page['name']}: {' / '.join(here)}"
                    rec["_top"] = bool(o.get("componentRoot"))
            for kid in o.get("shapes", []):
                if kid in objs:
                    walk(objs[kid], here)

        for o in objs.values():
            if o.get("parentId") == ROOT and o.get("id") != ROOT:
                walk(o, [])
    for rec in out.values():
        rec.pop("_top", None)
    return out


def orphans(state: dict) -> list[tuple[str, str]]:
    """Deleted (or unknown) components that copies still point at."""
    return sorted((rec["name"], f"{rec['uses']} cop{'y' if rec['uses'] == 1 else 'ies'} without a main, e.g. {rec['place']}")
                  for rec in state.values() if not rec["alive"] and rec["uses"])


def no_main(state: dict) -> list[tuple[str, str]]:
    """Living components whose main is not where the component says it is."""
    return sorted((rec["name"], "the component is alive, but its main is gone or no longer marked as the main")
                  for rec in state.values() if rec["alive"] and not rec["main"])


def lost(before: dict, after: dict) -> list[tuple[str, str]]:
    """Alive in the snapshot before, deleted (or gone from the file) now."""
    out = []
    for cid, was in before.items():
        now = after.get(cid)
        if was.get("alive") and (now is None or not now["alive"]):
            uses = now["uses"] if now else 0
            out.append((was["name"], "deleted since the last run; " +
                        (f"{uses} cop{'y' if uses == 1 else 'ies'} still point at it" if uses else "nothing uses it any more")))
    return sorted(out)


def shown(pairs: list[tuple[str, str]]) -> str:
    return "\n".join(f"  {name}\n      {what}" for name, what in pairs)


def snapshots(file_slug: str) -> list[str]:
    if not os.path.isdir(OUT):
        return []
    return sorted(os.path.join(OUT, n) for n in os.listdir(OUT) if n.startswith(file_slug + "_") and n.endswith(".json"))


def save(file_slug: str, state: dict) -> str:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{file_slug}_{time.strftime('%y%m%d-%H%M%S')}.json")
    with open(path, "w") as fh:
        json.dump(state, fh, indent=0, sort_keys=True)
    return path


def compile_findings(file: dict, ref: str, most: int = 12) -> list[str]:
    """For the compiler (penpot-to-gallery.py), on the file it has just read: take a
    snapshot and word orphans, missing mains and what was lost since the snapshot
    before as findings. A compile is the moment the drawing is read anyway, so a
    lost main is seen the same day."""
    file_slug = slug(ref)
    state = state_of(file)
    earlier = snapshots(file_slug)
    save(file_slug, state)
    found = []
    if earlier:
        with open(earlier[-1]) as fh:
            found += [f"components: {name}: {what} - yours, or a cut and paste?" for name, what in lost(json.load(fh), state)]
    found += [f"components: {name}: {what}; in Penpot: right-click the copy, Restore main component" for name, what in orphans(state)]
    found += [f"components: {name}: {what}" for name, what in no_main(state)]
    if len(found) > most:
        found = found[:most] + [f"components: {len(found) - most} more; scripts/penpot-component-check.py {ref} now lists them"]
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="the Penpot file, by name or id")
    ap.add_argument("cmd", nargs="?", default="check", choices=("check", "snapshot", "now"))
    args = ap.parse_args()
    file_slug = slug(args.file)
    state = state_of(Penpot().file(args.file))
    alive = sum(1 for rec in state.values() if rec["alive"])

    gone = []
    if args.cmd != "now":
        earlier = snapshots(file_slug)
        path = save(file_slug, state)
        print(f"snapshot: {os.path.relpath(path, os.path.join(HERE, '..'))} ({alive} living components, {len(state) - alive} deleted)")
        if args.cmd == "snapshot":
            return 0
        if earlier:
            with open(earlier[-1]) as fh:
                gone = lost(json.load(fh), state)
            print(f"components: {os.path.basename(earlier[-1])} -> {os.path.basename(path)}")
        else:
            print("components: first snapshot, nothing to compare yet")
    else:
        print(f"components: {alive} living, {len(state) - alive} deleted")

    for title, pairs in (("LOST", gone), ("ORPHANS", orphans(state)), ("NO MAIN", no_main(state))):
        if pairs:
            print(f"{title}: {len(pairs)}")
            print(shown(pairs))
    if not (gone or orphans(state) or no_main(state)):
        print("all well: every copy has its main, no component was lost")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
