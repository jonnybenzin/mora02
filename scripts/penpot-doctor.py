#!/usr/bin/env python3
"""One command for the Penpot design file: check it, compile it, repair it, accept it.

Why: keeping the file whole took five scripts in the right order and somebody who knew
the order (2026-12-20, three hours). The order is knowledge that belongs in a command,
not in a session. Nothing here needs more than a terminal.

    penpot-doctor.py check   [FILE]   look, change nothing: is the file whole?
    penpot-doctor.py compile [FILE]   check, then compile into the live UI and say what changed
    penpot-doctor.py repair  [FILE]   set back what Penpot changed on its own (tab closed!)
    penpot-doctor.py accept  [FILE]   the file as it is now is the good one

FILE is the Penpot file's name (default: mora02_UI).

check     four questions, each answered by the script that owns it:
            - does a token say another value than its layer holds?      (override guard)
            - does a copy hold a value that is not on its list?         (override guard)
            - did a copy give up a size or margin for its main's?       (sizing repair, against the good snapshot)
            - did Penpot replace a swapped part by the main's own?      (swap restore, against the good copy)
          Exit code 0: whole. 1: something found; the lines say what and which command sets it right.
compile   runs check first and stops on a finding (--force compiles anyway; a copy's own
          value without a note is only listed, it compiles as drawn): the compiler
          writes straight into apps/pilot/ui, which the running UI serves - a compile is a
          deploy to this machine. Then: gallery snapshot, the whole chain (tokens ->
          token sheet, icons -> sprite, boards -> CSS and HTML), gallery check; the
          components whose CSS or measures changed are printed, and the compiler's
          findings that were not there at the compile before. Committing is yours.
repair    in the order that works: sizes and margins, swapped parts, [--draw: the drawing],
          then tokens and marks. Writes to Penpot: close the file's tab first, the command
          asks. Sizes, swapped parts and the drawing need a good state to go back to
          (accept); tokens and marks are set right without one. --draw also puts every layer
          where the good copy drew it; use it when frames look wrong although check is clean
          (Penpot redraws some copies at their main's size when a token is saved).
accept    marks the state you looked at and found right: the sizing snapshot and a full
          copy of the file that repair goes back to. Run it after a session whose result
          you want to keep - a repair against an older state takes changes made on purpose
          since for damage where it cannot tell them apart.

Routine: after a Penpot session `compile`; when the result is right, `accept`. Before
saving a token: `check` must be clean. After saving one: `check`, and `repair --draw` if
forms look shifted.
"""

import argparse
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCES = os.path.join(HERE, "..", "output", "_default", "gallery", "reference")
SIZING = os.path.join(HERE, "..", "output", "_default", "gallery", "sizing")


ME = f"python3 {os.path.abspath(__file__)}"   # as it can be typed in any folder


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")


def run(script: str, *args: str, isolated: bool = True) -> tuple[int, str]:
    """A sibling script, its output as text. `isolated` is python -I, as the scripts are
    run by hand; gallery-check needs the user's packages (Playwright) and runs without."""
    cmd = [sys.executable] + (["-I"] if isolated else []) + [os.path.join(HERE, script), *args]
    done = subprocess.run(cmd, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def count(text: str, pattern: str) -> int | None:
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def places(text: str, start: str, most: int = 6) -> list[str]:
    """The places a script names under its heading `start`: a path line and the line that
    says what is wrong there, as the scripts print them (three spaces, then nine)."""
    out, lines, on = [], text.splitlines(), False
    for i, line in enumerate(lines):
        if line.startswith(start):
            on = True
            continue
        if on and re.match(r"^[A-Z]{3,}", line):
            break   # the next heading
        if on and re.match(r"^   \S", line) and i + 1 < len(lines) and lines[i + 1].startswith("         "):
            where = re.sub(r"^(copy|plain|UNCLEAR)\s+", "", line.strip())
            out.append(f"{where}\n            {lines[i + 1].strip()}")
    more = len(out) - most
    return out[:most] + ([f"... and {more} more: run the script named above to see them all"] if more > 0 else [])


def good_reference(file: str) -> str | None:
    try:
        with open(os.path.join(REFERENCES, f"{slug(file)}.good"), encoding="utf-8") as fh:
            name = fh.read().strip()
    except FileNotFoundError:
        return None
    return name if os.path.exists(os.path.join(REFERENCES, name)) else None


def good_snapshot(file: str) -> bool:
    try:
        with open(os.path.join(SIZING, f"{slug(file)}.good"), encoding="utf-8") as fh:
            return os.path.exists(os.path.join(SIZING, fh.read().strip()))
    except FileNotFoundError:
        return False


def check(file: str, quiet: bool = False, against_good: bool = True, notes_stop: bool = True) -> int:
    """0 if the file is whole, 1 if something was found, 2 if a check could not run.

    against_good=False leaves out the two questions that compare with the accepted state
    (sizes and margins, swapped parts) and asks only what the file answers by itself.
    notes_stop=False lists own values without a note but does not count them: such a value is
    drawn and compiles as drawn, it is only at risk when Penpot syncs the copy next."""
    lines, found, failed = [], 0, 0

    def say(ok, text, fix="", where=(), counts=True):
        nonlocal found
        if ok is None:
            lines.append(f"  ?   {text}")
        elif ok:
            lines.append(f"  ok  {text}")
        else:
            found += counts
            lines.append(f"  {'!!' if counts else '! '}  {text}")
            lines.extend(f"        {place}" for place in where)
            if fix:
                lines.append(f"        -> {fix}")

    code, out = run("penpot-override-guard.py", file)
    stale, notes = count(out, r"STALE TOKENS: (\d+) on"), count(out, r"UNNOTED OVERRIDES: (\d+) cop")
    if stale is None or notes is None:
        failed += 1
        say(None, f"tokens and overrides: the check did not run\n{out.strip()[-400:]}")
    else:
        say(stale == 0, f"tokens fit their layers ({stale} that do not)",
            f"{ME} repair {file}   (all of them: python3 {HERE}/penpot-override-guard.py {file})", places(out, "STALE TOKENS"))
        say(notes == 0, f"copies have their own values noted ({notes} that are not)",
            f"{ME} repair {file}   (all of them: python3 {HERE}/penpot-override-guard.py {file})", places(out, "UNNOTED OVERRIDES"), counts=notes_stop)
        unclear = count(out, r"UNCLEAR SWAPS: (\d+)") or 0
        if unclear:
            say(False, f"every swapped part can be told from the main's ({unclear} cannot: the next sync may replace them)",
                f"python3 {HERE}/penpot-override-guard.py {file}   lists them; swap them again in the editor")

    if not against_good:
        pass
    elif good_snapshot(file):
        code, out = run("penpot-sizing-repair.py", file)
        damage = 0 if "no damage" in out else count(out, r"DAMAGE: (\d+) layer")
        if damage is None:
            failed += 1
            say(None, f"sizes and margins: the check did not run\n{out.strip()[-400:]}")
        else:
            say(damage == 0, f"copies kept their sizes and margins ({damage} gave them up for their main's, since the state you accepted)",
                f"{ME} repair {file}   - or, if you changed them on purpose: {ME} accept {file}", places(out, "DAMAGE"))
    else:
        say(None, "sizes and margins: no good snapshot to compare with - on a state you looked at, run: " + f"{ME} accept {file}")

    ref = good_reference(file) if against_good else None
    if not against_good:
        pass
    elif ref:
        code, out = run("penpot-swap-restore.py", file, "--from", ref)
        swaps = count(out, r"SWAPS UNDONE: (\d+) part")
        if swaps is None:
            failed += 1
            say(None, f"swapped parts: the check did not run\n{out.strip()[-400:]}")
        else:
            say(swaps == 0, f"swapped parts are in place ({swaps} replaced by the main's own, since the state you accepted)",
                f"{ME} repair {file}   puts back what stood there (right of the arrow) - or, if you changed them on purpose: {ME} accept {file}",
                places(out, "SWAPS UNDONE"))
    else:
        say(None, "swapped parts: no good copy to compare with - on a state you looked at, run: " + f"{ME} accept {file}")

    warned = any(line.startswith("  !   ") for line in lines)
    if not quiet or found or failed:
        print(f"{file}:")
        print("\n".join(lines))
        print(("nothing that stops a compile (see the ! above)" if warned else "WHOLE: nothing found") if not found and not failed else
              f"{found} FINDING(S)" + (f", {failed} check(s) did not run" if failed else ""))
    return 2 if failed else (1 if found else 0)


def compile_(file: str, force: bool) -> int:
    state = check(file, notes_stop=False)
    if state and not force:
        print("\nnot compiled: the compiler writes into the live UI, and this file is not whole. "
              "Repair it first, or compile anyway with --force.")
        return state
    code, out = run("gallery-check.py", "snapshot", isolated=False)
    if code:
        print(f"gallery snapshot failed, compiling without a before/after:\n{out.strip()[-300:]}")
    # The whole chain, as gallery-sync.py runs it: the tokens of the file become the token
    # sheet the UI reads, the icons their sprite, then the boards their CSS and HTML. With
    # the compiler alone a token value changed in Penpot stayed at its old value in the UI
    # until somebody ran the other chain by hand.
    root = os.path.abspath(os.path.join(HERE, ".."))
    sheet = os.path.join(root, "apps", "pilot", "ui", "css", "tokens.css")
    sprite = os.path.join(root, "apps", "pilot", "ui", "icons", "icons.svg")

    def read(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""
    sheet_before, sprite_before = read(sheet), read(sprite)
    for title, script, args in (("tokens", "penpot-inspect.py", ["tokens", file, "--out", os.path.join(root, "assets", "tokens")]),
                                ("token sheet", "tokens-to-css.py", []),
                                ("icons", "penpot-to-icons.py", [file])):
        code, out = run(script, *args)
        if code:
            print(f"\nCOMPILE FAILED at {title} ({script}):\n{out.strip()[-1200:]}")
            return 2
    was, now = set(sheet_before.splitlines()), set(read(sheet).splitlines())
    changed = sorted(line.strip() for line in now - was if line.strip().startswith(("--", ".")))   # a value, or a class a typography token makes
    gone = sorted(line.strip().split(":")[0] for line in was - now if line.strip().startswith(("--", ".")))
    gone = [name for name in gone if not any(c.startswith(name + ":") for c in changed)]
    if changed or gone:
        print(f"\ntoken sheet (css/tokens.css): {len(changed)} value(s) new or changed, {len(gone)} gone")
        for line in changed[:12]:
            print(f"  {line[:140]}")
        for name in gone[:6]:
            print(f"  gone: {name}")
        if len(changed) > 12:
            print(f"  ... and {len(changed) - 12} more")
    if read(sprite) != sprite_before:
        print("icons (icons/icons.svg): the sprite changed")
    code, out = run("penpot-to-gallery.py", file)
    findings = [line.strip() for line in out.splitlines() if line.strip().startswith("finding:")]
    if code:
        print(f"\nCOMPILE FAILED:\n{out.strip()[-1500:]}")
        return 2
    # What the compiler says that it did not say last time is what this session in the
    # editor brought: a text layer that took the name of its text (and so lost its role,
    # the compiled label comes out empty), a value without a token. The standing findings
    # are known; the new ones are the news.
    seen_path = os.path.join(HERE, "..", "output", "_default", "gallery", f"{slug(file)}.findings.json")
    try:
        with open(seen_path, encoding="utf-8") as fh:
            before = set(json.load(fh))
    except (FileNotFoundError, ValueError):
        before = None
    with open(seen_path, "w", encoding="utf-8") as fh:
        json.dump(sorted(set(findings)), fh)
    print(f"\ncompiled into apps/pilot/ui (live on this machine): {len(findings)} finding(s)")
    watch = [line for line in findings if line.startswith(("finding: guard:", "finding: sizing:", "finding: components:"))]
    fresh = [line for line in findings if before is not None and line not in before and line not in watch]
    for line in watch:
        print(f"  {line[:300]}")
    if fresh:
        print(f"\nNEW since the compile before ({len(fresh)}):")
        for line in fresh[:15]:
            print(f"  {line[len('finding: '):][:300]}")
        if len(fresh) > 15:
            print(f"  ... and {len(fresh) - 15} more")
    elif before is None:
        print("  (the findings are remembered from now on: the next compile says which are new)")
    code, out = run("gallery-check.py", isolated=False)
    changed = [line for line in out.splitlines() if re.match(r"^  \S+\s+css ", line) or line.startswith("  NEW rule")]
    print(f"\nchanged since the compile before: {len(changed)} component(s) or rule(s)" + ("" if changed else " - nothing"))
    for line in changed:
        print(line[:220])
    print("\nlook at the UI; `git status` shows the files; when the drawing is right: " + f"{ME} accept {file}")
    return 0


def accept(file: str) -> int:
    # Only what the file answers by itself may stop this: a stale token or an unnoted value
    # is damage whatever came before. A difference to the state accepted last is the very
    # thing accept settles - check itself says "if you changed them on purpose: accept", and
    # refusing on it left a rebuild made on purpose with no way to become the good state
    # short of a repair that would have undone it (2026-12-21).
    state = check(file, quiet=True, against_good=False)
    if state:
        print("\nnot accepted: a state with findings must not become what a repair goes back to. Repair first.")
        return state
    spec = importlib.util.spec_from_file_location("guard", os.path.join(HERE, "penpot-override-guard.py"))
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    api = guard.P.Penpot()
    path = guard.save_reference(api.file_transit(api.resolve_file(file)), file)
    with open(os.path.join(REFERENCES, f"{slug(file)}.good"), "w", encoding="utf-8") as fh:
        fh.write(os.path.basename(path) + "\n")
    code, out = run("penpot-sizing-repair.py", file, "--accept")
    print(out.strip())
    print(f"good: {os.path.basename(path)} - the full copy a repair takes swapped parts and the drawing from")
    return code


def boards(file: str) -> list[str]:
    spec = importlib.util.spec_from_file_location("api", os.path.join(HERE, "penpot_api.py"))
    api_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_mod)
    api = api_mod.Penpot()
    data = api.file(api.resolve_file(file))["data"]
    root = "00000000-0000-0000-0000-000000000000"
    return sorted({o["name"] for page in data["pagesIndex"].values() for o in page["objects"].values()
                   if o.get("parentId") == root and o.get("type") == "frame" and str(o.get("name", "")).startswith(("comp / ", "prim / "))})


def repair(file: str, draw: bool, yes: bool) -> int:
    ref = good_reference(file) if good_snapshot(file) else None
    if not ref:
        # tokens and marks need no good state: they are judged by what the file holds now
        print("no good state to go back to yet: only tokens and marks are set right. "
              f"For the rest, mark a state you looked at and found right: {ME} accept {file}")
    if not yes:
        answer = input(f"This writes to {file} in Penpot. Is the file's tab closed? [y/N] ")
        if answer.strip().lower() not in ("y", "yes", "j", "ja"):
            print("nothing written")
            return 2
    steps = [("sizes and margins", "penpot-sizing-repair.py", [file, "--write"]),
             ("swapped parts", "penpot-swap-restore.py", [file, "--from", ref, "--write"])] if ref else []
    if draw and ref:
        under = [arg for board in boards(file) for arg in ("--under", board)]
        steps.append(("the drawing", "penpot-draw-restore.py", [file, "--from", ref, *under, "--write"]))
    steps.append(("tokens and marks", "penpot-override-guard.py", [file, "--write"]))   # last: a token is judged by the size the layer ends up with
    worst = 0
    for title, script, args in steps:
        code, out = run(script, *args)
        last = [line for line in out.splitlines() if re.search(r"written|WRITTEN|nothing to|no damage|NOT AS EXPECTED|STOP|Traceback|Error", line)]
        print(f"{title}: {(last[-1].strip() if last else out.strip()[-200:])[:240]}")
        if "NOT AS EXPECTED" in out or "Traceback" in out or "STOP" in out:
            worst = 1
            print(out.strip()[-1200:])
            break
    print()
    return max(worst, check(file))


def main() -> int:
    ap = argparse.ArgumentParser(description="Check, compile, repair or accept the Penpot design file.",
                                 epilog="See the top of this file for what each command does and when to run it.")
    ap.add_argument("cmd", choices=("check", "compile", "repair", "accept"))
    ap.add_argument("file", nargs="?", default="mora02_UI")
    ap.add_argument("--force", action="store_true", help="compile: also when check finds something")
    ap.add_argument("--draw", action="store_true", help="repair: also put every layer where the good copy drew it")
    ap.add_argument("--yes", action="store_true", help="repair: do not ask whether the tab is closed")
    args = ap.parse_args()
    if not glob.glob(os.path.join(HERE, "penpot_api.py")):
        raise SystemExit("penpot_api.py is not next to this script")
    if args.cmd == "check":
        return check(args.file)
    if args.cmd == "compile":
        return compile_(args.file, args.force)
    if args.cmd == "accept":
        return accept(args.file)
    return repair(args.file, args.draw, args.yes)


if __name__ == "__main__":
    raise SystemExit(main())
