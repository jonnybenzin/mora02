#!/usr/bin/env python3
"""Write what is set in the motion studio into the Penpot file, as tokens of the set `studio`.

What the tokens are called and what they mean: scripts/motion_tokens.py. Only this set is
written (it is made when it is missing, and switched on in every theme), and the base
durations in the set `motion` where the studio changed them. What the studio no longer has
is taken out of the set. No shape is touched. A snapshot is taken first (Penpot history).

Usage:
  penpot-motion.py FILE [--sheet PATH]              show what would change
  penpot-motion.py FILE [--sheet PATH] --write      write it, read it back and compare
  penpot-motion.py FILE [--sheet PATH] --probe      write into a copy named "FILE motion-probe"
"""

import argparse
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motion_tokens as M  # noqa: E402
import penpot_api as P  # noqa: E402

SHEET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "pilot", "data", "chathistory", "motion-studio.json")


def library(api, fid):
    """The token library as Penpot stores it: ({set name: {id, tokens: {name: token}}}, [theme])."""
    data = P.transit_body(P.transit_body(api.file_transit(fid))["~:data"])
    lib = P.transit_body(data["~:tokens-lib"])
    sets, themes = {}, []

    def walk(pairs):
        for _, node in pairs:
            if node[1] == "penpot/token-set":
                body = node[2]
                sets[body["~:name"]] = {"id": body["~:id"], "tokens": {n: P.transit_body(t) for n, t in P.transit_body(body["~:tokens"])}}
            else:   # a group of sets ("theme/dark")
                walk(node[2])
    walk(P.transit_body(lib["~:sets"]))
    for _, group in P.transit_body(lib["~:themes"]):
        themes += [P.transit_body(t) for _, t in P.transit_body(group)]
    return sets, [t for t in themes if t.get("~:group")]   # the one without a group is Penpot's own, hidden


def changes_for(sets: dict, themes: list, want: dict, base: dict) -> tuple[list, list[str]]:
    """The changes that bring the library there, and a line for each."""
    out, says = [], []
    have = sets.get(M.SET)
    set_id = have["id"] if have else f"~u{uuid.uuid4()}"
    if not have:
        out.append({"~:type": "~:set-token-set", "~:id": set_id, "~:attrs": {"~:id": set_id, "~:name": M.SET, "~:description": M.SET_SAYS}})
        says.append(f"+ set {M.SET}")
    tokens = have["tokens"] if have else {}

    def put(sid, name, value, description, old=None):
        tid = old["~:id"] if old else f"~u{uuid.uuid4()}"
        out.append({"~:type": "~:set-token", "~:set-id": sid, "~:token-id": tid,
                    "~:attrs": {"~:id": tid, "~:name": name, "~:type": "~:number", "~:value": value, "~:description": description}})
    for name, (value, description) in want.items():
        old = tokens.get(name)
        if old and old["~:value"] == value and (old.get("~:description") or "") == description:
            continue
        put(set_id, name, value, description, old)
        says.append(f"{'~' if old else '+'} {name} = {(old['~:value'] + ' -> ') if old else ''}{value}")
    for name, old in tokens.items():
        if name not in want:
            out.append({"~:type": "~:set-token", "~:set-id": set_id, "~:token-id": old["~:id"], "~:attrs": None})
            says.append(f"- {name}")
    for name, ms in base.items():   # "motion-base" in the studio is motion.base here
        name = name.replace("-", ".", 1)
        old = sets["motion"]["tokens"].get(name)
        if not old:
            raise SystemExit(f"{name}: the library has no such base duration")
        if old["~:value"] != M.number(ms):
            put(sets["motion"]["id"], name, M.number(ms), old.get("~:description") or "", old)
            says.append(f"~ {name} = {old['~:value']} -> {M.number(ms)}")
    for theme in themes:
        on = P.transit_body(theme["~:sets"])
        if M.SET not in on:
            attrs = {k: theme[k] for k in ("~:id", "~:name", "~:group", "~:description", "~:is-source", "~:external-id") if k in theme}
            out.append({"~:type": "~:set-token-theme", "~:id": theme["~:id"], "~:attrs": {**attrs, "~:sets": ("SET", [*on, M.SET])}})
            says.append(f"+ set {M.SET} counts in {theme['~:group']}/{theme['~:name']}")
    return out, says


def main() -> int:
    ap = argparse.ArgumentParser(description="Write the motion studio's settings into Penpot as tokens.")
    ap.add_argument("file")
    ap.add_argument("--sheet", default=SHEET, help="the studio's file (default: what Save keeps)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--probe", action="store_true", help="write into a copy of the file")
    args = ap.parse_args()
    with open(args.sheet, encoding="utf-8") as fh:
        sheet = json.load(fh)

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    if args.probe:
        name = f"{args.file} motion-probe"
        copy = next((f for f in api.files() if f["name"] == name), None) or api.rpc("duplicate-file", {"file-id": fid, "name": name})
        fid = copy["id"]
        print(f"probe: {name!r}")
    sets, themes = library(api, fid)
    want = M.to_tokens(sheet, {n for s, body in sets.items() if s != M.SET for n in body["tokens"]})
    changes, says = changes_for(sets, themes, want, sheet.get("base") or {})
    print("\n".join(says) if says else "Penpot has all of it already")
    if not changes or not (args.write or args.probe):
        return 0
    api.snapshot(fid, "before motion studio export")
    api.update_transit(fid, changes)

    # the truth is what Penpot stored, read again in transit
    sets, themes = library(api, fid)
    left, _ = changes_for(sets, themes, want, sheet.get("base") or {})
    if left:
        print(f"NOT AS EXPECTED: {len(left)} of {len(changes)} change(s) are not in the file")
        return 1
    print(f"WRITTEN: {len(changes)} change(s), read back and as expected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
