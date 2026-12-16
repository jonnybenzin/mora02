#!/usr/bin/env python3
"""Check the names in the drawn vocabulary forms against the vocabulary. Reads only.

Why: a form's rows are named by hand after the parameters they set
(`row-text-fourth.default (seed)`, `cell-left (steps=8)`), and the compiler takes the
bracket literally. A slipped key, a missing bracket or a name on the wrong layer makes a
field that looks right and does nothing - and it only showed at the next compile. This
looks at the names alone, in a few seconds, and says for every form what to rename.

What it reports, per form `vocab.<state>.<variant> (<op>)`:
  - a bracket that cannot be read (not closed, stray characters)
  - a bracket that names no parameter of the vocabulary, with the nearest one that exists
  - a start that is no value of its parameter (`(format=wide)`, `(steps=abc)`)
  - a parameter named twice
  - a bracket on a layer inside a cell (it belongs on the cell or on the row)
  - the parameters no part stands for yet (a to-do list, not a fault)

Usage:
  penpot-form-check.py                    every form in the file
  penpot-form-check.py music.generate     one vocabulary's forms

Exit code 1 when something has to be renamed, 0 when only to-dos are left.
Setup and auth: see penpot_api.py.
"""

import argparse
import difflib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
from penpot_api import Penpot, pages  # noqa: E402
from mora02_core.pipeline import vocab  # noqa: E402

PORT_INPUT = "input"   # the row of what a step takes through its port (penpot-command-build.py)
PATTERN = "pattern"   # `vocab.default.large (pattern)`: one row per KIND of parameter, no vocabulary's form
FORM = re.compile(r"^vocab\.[\w-]+(?:\.[\w-]+)*\s*\(([\w.-]+)\)\s*$")          # vocab.default.large (music.generate)
PARAM = re.compile(r"^(.*?)\s*\(([\w.-]+)(?:\s*=\s*([^()]*?))?\s*\)\s*$")     # as the compiler reads a part's name
INSIDE = ("cell-label", "cell-field", "label", "field", "value")               # layers a bracket never belongs on


def typename(name: str) -> str:
    """A layer's name without its library folder (`row / row-text-fourth.default`)."""
    return re.sub(r"\s*/\s*", "/", name.strip()).rsplit("/", 1)[-1]


def start_problem(param, text: str) -> str | None:
    """Why `text` is no start for this parameter, or None."""
    if param.choices:
        if text not in param.choices:
            near = difflib.get_close_matches(text, param.choices, n=1)
            return f"is none of its values{' - did you mean ' + repr(near[0]) + '?' if near else ''} (it takes: {', '.join(param.choices)})"
        return None
    if param.type == "bool":
        return None if text.lower() in ("true", "false") else "takes true or false"
    if param.type == "int" or param.min is not None or param.max is not None:
        try:
            number = float(text.replace(",", "."))
        except ValueError:
            return "takes a number"
        if param.type == "int" and number != int(number):
            return "takes a whole number"
        if (param.min is not None and number < param.min) or (param.max is not None and number > param.max):
            return f"lies outside {param.min}..{param.max}"
    return None if text else "has nothing behind the `=`"


class _Kinds:
    """The pattern form told like a vocabulary: its "parameters" are the kinds, free of starts."""
    name = "the pattern"

    def __init__(self):
        self.params = [vocab.Param(kind) for kind in vocab.PARAM_KINDS]


def check(objs: dict, form: dict, op) -> tuple[list[str], list[str]]:
    """(what to rename, what is still to do) for one form."""
    known = {p.name: p for p in op.params}
    # What a step is handed through its port has no parameter; a form may still give it
    # a row, named `(input)` - the row a command is dropped its files in.
    if getattr(op, "consumes", None) in ("one", "many") and PORT_INPUT not in known:
        known[PORT_INPUT] = vocab.Param(PORT_INPUT, takes=op.input_type)
    faults, seen, todo = [], {}, [form]
    while todo:
        for cid in todo.pop().get("shapes") or []:
            ch = objs[cid]
            todo.append(ch)
            if ch["type"] != "frame" or ch.get("hidden"):
                continue
            name = typename(ch.get("name", ""))
            if "(" not in name and ")" not in name:
                continue
            if FORM.match(name):
                continue
            m = PARAM.match(name)
            if not m or not m.group(1):
                role = name.split("(")[0].strip()
                guess = re.sub(r"[^\w.=-]", "", name.split("(", 1)[1] if "(" in name else "")
                near = difflib.get_close_matches(guess.split("=")[0], known, n=1)
                hint = f" - probably `{role} ({near[0]}{'=' + guess.split('=', 1)[1] if '=' in guess else ''})`" if near else ""
                faults.append(f"`{name}`: the bracket cannot be read{hint}")
                continue
            role, param, start = m.group(1), m.group(2), m.group(3)
            if param not in known:
                # `duration060`: a start typed without its `=`
                glued = next((k for k in sorted(known, key=len, reverse=True) if param.startswith(k) and param[len(k):len(k) + 1] in "0123456789_-"), None)
                near = difflib.get_close_matches(param, known, n=1) or [k for k in known if k.startswith(param + "_")][:1]
                if glued and param[len(glued):].strip("_-").isdigit():
                    hint = f" - probably `{role} ({glued}={param[len(glued):].lstrip('0_-') or '0'})`"
                elif near:
                    hint = f" - did you mean `{role} ({near[0]}{'=' + start if start is not None else ''})`?"
                else:
                    hint = f" (it has: {', '.join(known)})"
                faults.append(f"`{name}`: {op.name} has no {'kind' if isinstance(op, _Kinds) else 'parameter'} `{param}`{hint}")
                continue
            if role.split(".")[0] in INSIDE:
                faults.append(f"`{name}`: the bracket stands on a layer inside the cell - move it up to the cell "
                              f"(`cell-left ({param})`) or to the row, and name this layer `{role}` again")
                continue
            seen.setdefault(param, []).append(name)
            if start is not None and (problem := start_problem(known[param], start)):
                faults.append(f"`{name}`: the start `{start}` {problem}")
    faults += [f"`{param}` is named {len(names)} times: {', '.join('`' + n + '`' for n in names)} - one part per parameter"
               for param, names in seen.items() if len(names) > 1]
    return faults, [p for p in known if p not in seen and p != PORT_INPUT]   # the port needs no row


def main() -> int:
    ap = argparse.ArgumentParser(description="Check the names in the drawn vocabulary forms.")
    ap.add_argument("op", nargs="?", help="only this vocabulary's forms")
    ap.add_argument("--file", default="mora02_UI")
    args = ap.parse_args()

    file = Penpot().file(args.file)
    found, bad = 0, 0
    for page in pages(file):
        objs = page["objects"]
        for o in objs.values():
            m = FORM.match(typename(o.get("name", ""))) if o.get("type") == "frame" else None
            if not m or (args.op and m.group(1) != args.op):
                continue
            parent = objs.get(o.get("parentId"), {})
            if typename(parent.get("name", "")).lower().startswith("playground"):
                continue
            found += 1
            name = typename(o["name"])
            op = _Kinds() if m.group(1) == PATTERN else vocab.get_op(m.group(1))
            if op is None:
                near = difflib.get_close_matches(m.group(1), [x.name for x in vocab.all_ops()], n=1)
                print(f"\n{name}\n  RENAME  there is no vocabulary `{m.group(1)}`{' - did you mean `' + near[0] + '`?' if near else ''}")
                bad += 1
                continue
            faults, missing = check(objs, o, op)
            bad += len(faults)
            verdict = "all named" if not faults and not missing else "names fine" if not faults else f"{len(faults)} to rename"
            print(f"\n{name}  -  {verdict}")
            for f in faults:
                print(f"  RENAME  {f}")
            if missing:
                print(f"  to do   no part yet for: {', '.join(missing)}")
    if not found:
        print(f"no form found{' for ' + args.op if args.op else ''} (a form is a frame named `vocab.default.large (<vocabulary>)`)")
    else:
        print(f"\n{found} form{'s' if found != 1 else ''} checked, {bad} name{'s' if bad != 1 else ''} to fix")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
