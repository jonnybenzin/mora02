#!/usr/bin/env python3
"""
bot_feedback from the shell: list open entries, add one, close one.

The Baserow token is read from docker/.env at call time and never printed,
so an agent can use this script without the secret entering its context
(the repository's permission rules deny it the .env file itself). Table 576
is the stumbling-block record of the usage phase: type `stolperstein` for
something that got in the way while using the system, `bug`/`ui-ux`/
`feature` for the frontend block.

    scripts/feedback-add.py fields                      column names only
    scripts/feedback-add.py list [--all]                status new (or every status)
    scripts/feedback-add.py add -t stolperstein -s high -p pfoertner "what happened" [--status resolved]
    scripts/feedback-add.py done 61                     status -> resolved
    scripts/feedback-add.py note 52 "what was learned"  append a dated note to Description

Standard library only: the host Python has no httpx/requests.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(ROOT, "docker", ".env")
TABLE = 576
# Baserow checks the Host header against its public URL, so both must say
# mora02.local:8085 even when the request goes to the loopback address.
BASE_URL = os.environ.get("MORA02_BASEROW_URL", "http://mora02.local:8085")
HOST_HEADER = BASE_URL.split("://", 1)[1]
TYPES = ("stolperstein", "bug", "ui-ux", "feature")
SEVERITIES = ("high", "medium", "low")
STATUSES = ("new", "parked", "resolved")
RANK = {s: i for i, s in enumerate(SEVERITIES)}


def token() -> str:
    try:
        with open(ENV_FILE) as f:
            for line in f:
                if line.startswith("BASEROW_TOKEN="):
                    return line.split("=", 1)[1].strip()
    except OSError as e:
        sys.exit(f"cannot read {ENV_FILE}: {e.strerror}")
    sys.exit(f"BASEROW_TOKEN not found in {ENV_FILE}")


def call(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method=method, headers={
        "Authorization": "Token " + token(),
        "Host": HOST_HEADER,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # Baserow's error body names the field; the token is not in it.
        sys.exit(f"baserow {e.code}: {e.read().decode(errors='replace')[:400]}")
    except urllib.error.URLError as e:
        sys.exit(f"baserow unreachable at {BASE_URL}: {e.reason}")


def rows_path(suffix: str = "") -> str:
    return f"/api/database/rows/table/{TABLE}/{suffix}?user_field_names=true"


def opt(v):
    """A single-select cell comes back as {id, value, color}; we want the text."""
    return v.get("value") if isinstance(v, dict) else v


def cmd_fields(_):
    for f in call("GET", f"/api/database/fields/table/{TABLE}/"):
        choices = ", ".join(o["value"] for o in f.get("select_options", []))
        print(f"{f['name']:<14} {f['type']:<14} {choices}")


def cmd_list(a):
    res = call("GET", rows_path() + "&size=200")["results"]
    rows = [r for r in res if a.all or opt(r.get("Status")) == "new"]
    rows.sort(key=lambda r: (RANK.get(opt(r.get("Severity")), 9), r["id"]))
    if not rows:
        print("no entries" + ("" if a.all else " with status new"))
        return
    for r in rows:
        text = (r.get("Description") or "").replace("\n", " ")
        shot = " [screenshot]" if r.get("Screenshot") else ""
        print(f"#{r['id']:<4} {opt(r.get('Type')) or '-':<12} {opt(r.get('Severity')) or '-':<7} "
              f"{opt(r.get('Status')) or '-':<9} {r.get('Page') or '-':<22} {text[:90]}{shot}")


def cmd_add(a):
    # Name follows the rows the UI and earlier sessions wrote:
    # "[STOLPERSTEIN] synology-kopplung — 2026-10-15T21:40".
    now = datetime.now()
    row = {"Name": f"[{a.type.upper()}] {a.page or '-'} — {now:%Y-%m-%dT%H:%M}",
           "Type": a.type, "Severity": a.severity, "Page": a.page,
           "Description": a.text, "Status": a.status,
           "Session_ID": f"claude-{now:%Y-%m-%d}"}
    r = call("POST", rows_path(), row)
    print(f"#{r['id']} created ({a.type}, {a.severity}, {a.status})")


def cmd_done(a):
    r = call("PATCH", rows_path(f"{a.id}/"), {"Status": "resolved"})
    print(f"#{r['id']} -> resolved")


def cmd_note(a):
    # An entry grows over time (a roadmap idea gets its sketch weeks later);
    # the note is appended, never replaces what is there, and carries its date
    # so the Description stays a readable chronicle.
    row = call("GET", rows_path(f"{a.id}/"))
    stamp = f"--- {datetime.now():%Y-%m-%d %H:%M} ---"
    text = ((row.get("Description") or "").rstrip() + f"\n\n{stamp}\n{a.text}").lstrip()
    r = call("PATCH", rows_path(f"{a.id}/"), {"Description": text})
    print(f"#{r['id']} note appended ({len(a.text)} chars)")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fields").set_defaults(fn=cmd_fields)
    s = sub.add_parser("list")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("add")
    s.add_argument("-t", "--type", choices=TYPES, required=True)
    s.add_argument("-s", "--severity", choices=SEVERITIES, required=True)
    s.add_argument("-p", "--page", default="", help="flow or page name, if there is one")
    s.add_argument("--status", choices=STATUSES, default="new")
    s.add_argument("text")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("done")
    s.add_argument("id", type=int)
    s.set_defaults(fn=cmd_done)
    s = sub.add_parser("note")
    s.add_argument("id", type=int)
    s.add_argument("text")
    s.set_defaults(fn=cmd_note)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
