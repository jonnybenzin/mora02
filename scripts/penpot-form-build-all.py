#!/usr/bin/env python3
"""Build the form of every vocabulary anew, each with its own options.

    penpot-form-build-all.py FILE                  show what would be built
    penpot-form-build-all.py FILE --write          build them (the file's tab must be closed)
    penpot-form-build-all.py FILE --only a.b,c.d   these vocabularies only
    penpot-form-build-all.py FILE --hand-drawn-too also the forms that were arranged by hand

For the day the frame of a step changes (`vocab.default.large`): every form is a frame of
its own taken from that main, so each has to be built again. One call of
penpot-form-build.py per vocabulary, with --replace and the options written down in
penpot-form-options.json - the designer's calls the vocabulary does not make. A vocabulary
without parameters has no form and is skipped; a form arranged by hand is left alone unless
asked for. Stops at the first form that does not come out as planned.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))

from mora02_core.pipeline import vocab   # noqa: E402

BUILD = os.path.join(HERE, "penpot-form-build.py")
OPTIONS = os.path.join(HERE, "penpot-form-options.json")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--only", default="", help="comma list of vocabularies")
    ap.add_argument("--hand-drawn-too", action="store_true")
    args = ap.parse_args()
    options = {k: v for k, v in json.load(open(OPTIONS)).items() if k != "_"}
    only = {n.strip() for n in args.only.split(",") if n.strip()}
    done, left_alone = 0, []
    for op in vocab.all_ops():
        if (only and op.name not in only) or not op.params:
            continue
        cmd = [sys.executable, "-I", BUILD, args.file, op.name, "--replace"] + options.get(op.name, [])
        cmd += (["--hand-drawn-too"] if args.hand_drawn_too else []) + (["--write"] if args.write else [])
        out = subprocess.run(cmd, capture_output=True, text=True)
        text = (out.stdout + out.stderr).strip()
        last = [line for line in text.splitlines() if "layers, at x" in line or "written, revision" in line]
        if out.returncode and "arranged by hand" in text:
            left_alone.append(op.name)
            continue
        if out.returncode or "NOT AS EXPECTED" in text:
            sys.exit(f"{op.name}: stopped\n{text[-1500:]}")
        done += 1
        print(f"{op.name:<24} {' | '.join(line.strip() for line in last)}")
    print(f"\n{done} form(s) {'built' if args.write else 'planned'}" + (f"; arranged by hand, left alone: {', '.join(left_alone)}" if left_alone else ""))


if __name__ == "__main__":
    main()
