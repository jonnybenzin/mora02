#!/usr/bin/env python3
"""Pull tokens from Penpot, regenerate tokens.css and the primitives gallery.

One command for the whole chain, with absolute paths so it works from any
directory:
  penpot-inspect.py tokens  ->  tokens-to-css.py  ->  penpot-to-gallery.py

With --watch it polls Penpot for the file's revision (one cheap call, ~20 ms)
and re-runs the chain whenever the designer saves. Together with the
gallery page's own auto-reload this makes the browser follow Penpot live:
draw a state, look at the tablet, no button, no plugin, no server.

Usage: gallery-sync.py [FILE] [--watch] [--interval SECONDS]
"""

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from penpot_api import Penpot  # noqa: E402

PY = [sys.executable, "-I"]

# Two users run this chain (the designer and Claude's user); both must be able
# to overwrite what the other generated. New files are group-writable, and the
# directories carry the setgid bit (see gallery-perms.sh) so the group sticks.
os.umask(0o002)


def run_chain(file_name: str) -> bool:
    steps = [
        PY + [os.path.join(HERE, "penpot-inspect.py"), "tokens", file_name, "--out", os.path.join(ROOT, "assets", "tokens")],
        PY + [os.path.join(HERE, "tokens-to-css.py")],
        PY + [os.path.join(HERE, "penpot-to-icons.py"), file_name],
        PY + [os.path.join(HERE, "penpot-to-gallery.py"), file_name],
        PY + [os.path.join(HERE, "motion-to-css.py")],   # last: reads the CSS made above
    ]
    for cmd in steps:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"FAILED: {os.path.basename(cmd[2])}\n{res.stderr.strip()}", file=sys.stderr)
            return False
        # keep only the compiler's findings visible, and a default it changed (that one changes
        # how flows run); the rest is file noise
        for line in res.stdout.splitlines():
            if line.strip().startswith(("finding:", "defaults:")):
                print("  " + line.strip())
    return True


def revision(api: Penpot, file_id: str) -> tuple:
    for f in api.files():
        if f["id"] == file_id:
            return f.get("revn"), f.get("modifiedAt")
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", default="mora02_UI")
    ap.add_argument("--watch", action="store_true", help="re-run whenever the Penpot file changes")
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args()

    ok = run_chain(args.file)
    print(time.strftime("%H:%M:%S"), "gallery", "updated" if ok else "NOT updated")
    if not args.watch:
        sys.exit(0 if ok else 1)

    api = Penpot()
    file_id = api.resolve_file(args.file)
    seen = revision(api, file_id)
    print(f"watching {args.file} (revn {seen[0]}), Ctrl-C to stop")
    while True:
        time.sleep(args.interval)
        try:
            now = revision(api, file_id)
        except SystemExit:  # Penpot unreachable for a moment: keep watching
            continue
        if now != seen:
            seen = now
            ok = run_chain(args.file)
            print(time.strftime("%H:%M:%S"), f"revn {now[0]}:", "gallery updated" if ok else "NOT updated")


if __name__ == "__main__":
    main()
