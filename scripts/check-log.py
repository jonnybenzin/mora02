#!/usr/bin/env python3
"""
check_log from the shell: the record of what the user has to check and approve.

Every change that needs a human look becomes one row: what is checked, why,
where to look. The agent hands the open rows to the user as a numbered list,
the user answers per number with "passt" or with feedback, and the answer is
written back here. A row leaves the list only through `pass`; feedback keeps
it alive until it was reworked and checked again. Nothing counts as approved
because nobody objected.

    scripts/check-log.py setup                          create the table (once, idempotent)
    scripts/check-log.py add -a frontend -r 1 --why "…" --where "…" "what to check"
    scripts/check-log.py open [-a AREA]                 everything not approved yet
    scripts/check-log.py list                           every row
    scripts/check-log.py show 12                        one row in full
    scripts/check-log.py pass 12 13                     user said "passt"
    scripts/check-log.py feedback 14 "user's words"     user gave feedback -> rework
    scripts/check-log.py reworked 14 -r 2 "what changed"  reworked -> back on the next list

Status: waiting (first check pending), approved, rework (feedback given, not
worked on yet), recheck (reworked, waiting for the user again).

The table is found by its name, not by an id, so the script works on any
machine after `setup`. It logs in with the Baserow account from docker/.env
(BASEROW_ACCOUNT_EMAIL / BASEROW_ACCOUNT_PASSWORD) because creating a table is
not possible with a database token; the credentials are read at call time and
never printed, so an agent can use the script without seeing them.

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
TABLE_NAME = "check_log"
# `setup` puts the table into the database that already holds this one,
# unless MORA02_BASEROW_DB names a database id.
SIBLING_TABLE = "bot_feedback"
# Baserow checks the Host header against its public URL, so both must say
# mora02.local:8085 even when the request goes to the loopback address.
BASE_URL = os.environ.get("MORA02_BASEROW_URL", "http://mora02.local:8085")
HOST_HEADER = BASE_URL.split("://", 1)[1]

RESULTS = ("passt", "feedback")
STATUSES = ("waiting", "recheck", "rework", "approved")
RANK = {s: i for i, s in enumerate(STATUSES)}
# The primary field `What` comes with the table; these follow in this order.
FIELDS = [
    ("Why", {"type": "long_text"}),
    ("Where", {"type": "long_text"}),
    ("Area", {"type": "text"}),
    ("Round", {"type": "number", "number_decimal_places": 0}),
    ("Result", {"type": "single_select", "select_options": [
        {"value": "passt", "color": "green"}, {"value": "feedback", "color": "red"}]}),
    ("Feedback", {"type": "long_text"}),
    ("Status", {"type": "single_select", "select_options": [
        {"value": "waiting", "color": "blue"}, {"value": "approved", "color": "green"},
        {"value": "rework", "color": "red"}, {"value": "recheck", "color": "yellow"}]}),
    ("Created", {"type": "created_on", "date_format": "ISO", "date_include_time": True}),
    ("Updated", {"type": "last_modified", "date_format": "ISO", "date_include_time": True}),
]

_jwt = None


def env(key: str) -> str:
    try:
        with open(ENV_FILE) as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip().strip("'\"")
    except OSError as e:
        sys.exit(f"cannot read {ENV_FILE}: {e.strerror}")
    sys.exit(f"{key} not found in {ENV_FILE}")


def request(method: str, path: str, body=None, auth: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Host": HOST_HEADER, "Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = auth
    req = urllib.request.Request(BASE_URL + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        # Baserow's error body names the field; the credentials are not in it.
        sys.exit(f"baserow {e.code} on {method} {path}: {e.read().decode(errors='replace')[:400]}")
    except urllib.error.URLError as e:
        sys.exit(f"baserow unreachable at {BASE_URL}: {e.reason}")


def call(method: str, path: str, body=None):
    """A request as the Baserow account; one login per script run."""
    global _jwt
    if _jwt is None:
        res = request("POST", "/api/user/token-auth/", {
            "email": env("BASEROW_ACCOUNT_EMAIL"), "password": env("BASEROW_ACCOUNT_PASSWORD")})
        # Older Baserow versions call the field `token`.
        _jwt = res.get("access_token") or res["token"]
    return request(method, path, body, auth="JWT " + _jwt)


def databases() -> list[dict]:
    return [a for a in call("GET", "/api/applications/") if a.get("type") == "database"]


def find_table(name: str) -> tuple[int, int] | None:
    """(database id, table id) of the first table with this name."""
    for db in databases():
        for t in db.get("tables", []):
            if t["name"] == name:
                return db["id"], t["id"]
    return None


def table_id() -> int:
    hit = find_table(TABLE_NAME)
    if not hit:
        sys.exit(f"no table {TABLE_NAME!r} in Baserow yet - run: scripts/check-log.py setup")
    return hit[1]


def rows_path(tid: int, suffix: str = "") -> str:
    return f"/api/database/rows/table/{tid}/{suffix}?user_field_names=true"


def options(tid: int) -> dict[str, dict[str, int]]:
    """{field name: {option text: option id}} - a single select is written by id."""
    return {f["name"]: {o["value"]: o["id"] for o in f["select_options"]}
            for f in call("GET", f"/api/database/fields/table/{tid}/") if f["type"] == "single_select"}


def opt(v):
    """A single-select cell comes back as {id, value, color}; we want the text."""
    return v.get("value") if isinstance(v, dict) else v


def all_rows(tid: int) -> list[dict]:
    out, page = [], 1
    while True:
        res = call("GET", rows_path(tid) + f"&size=200&page={page}")
        out += res["results"]
        if not res.get("next"):
            return out
        page += 1


def chronicle(old: str | None, label: str, text: str) -> str:
    """Feedback is a dated history, never overwritten: a second round of
    feedback must not erase the first one."""
    entry = f"--- {datetime.now():%Y-%m-%d %H:%M} {label} ---\n{text}"
    return ((old or "").rstrip() + "\n\n" + entry).lstrip()


def line(r: dict) -> str:
    what = (r.get("What") or "").replace("\n", " ")
    return (f"#{r['id']:<4} {opt(r.get('Status')) or '-':<9} r{r.get('Round') or '-':<3} "
            f"{r.get('Area') or '-':<10} {what}")


def cmd_setup(_):
    hit = find_table(TABLE_NAME)
    if hit:
        tid = hit[1]
        print(f"table {TABLE_NAME} exists (id {tid})")
    else:
        db = os.environ.get("MORA02_BASEROW_DB")
        if not db:
            sibling = find_table(SIBLING_TABLE)
            if not sibling:
                sys.exit(f"no table {SIBLING_TABLE!r} to sit next to - set MORA02_BASEROW_DB=<database id>")
            db = sibling[0]
        # A table created from one header row has exactly that primary field
        # and no rows; without it Baserow adds its own default columns and rows.
        t = call("POST", f"/api/database/tables/database/{db}/",
                 {"name": TABLE_NAME, "data": [["What"]], "first_row_header": True})
        tid = t["id"]
        print(f"table {TABLE_NAME} created (id {tid}, database {db})")
    have = {f["name"] for f in call("GET", f"/api/database/fields/table/{tid}/")}
    for name, spec in FIELDS:
        if name not in have:
            call("POST", f"/api/database/fields/table/{tid}/", {"name": name, **spec})
            print(f"  + {name} ({spec['type']})")
    print("fields complete")


def cmd_add(a):
    tid = table_id()
    r = call("POST", rows_path(tid), {
        "What": a.what, "Why": a.why, "Where": a.where, "Area": a.area, "Round": a.round,
        "Status": options(tid)["Status"]["waiting"]})
    print(f"#{r['id']} added (round {a.round}, {a.area}, waiting)")


def cmd_open(a):
    rows = [r for r in all_rows(table_id()) if opt(r.get("Status")) != "approved"
            and (not a.area or r.get("Area") == a.area)]
    rows.sort(key=lambda r: (RANK.get(opt(r.get("Status")), 9), r["id"]))
    if not rows:
        print("nothing open")
        return
    for r in rows:
        print(line(r))
        print(f"      where: {(r.get('Where') or '-').replace(chr(10), ' ')}")
        if r.get("Feedback"):
            print(f"      feedback: {r['Feedback'].replace(chr(10), ' ')[:300]}")


def cmd_list(_):
    rows = all_rows(table_id())
    for r in sorted(rows, key=lambda r: r["id"]):
        print(line(r))
    rounds = [int(r["Round"]) for r in rows if r.get("Round")]
    print(f"{len(rows)} rows, latest round: {max(rounds) if rounds else '-'}")


def cmd_show(a):
    r = call("GET", rows_path(table_id(), f"{a.id}/"))
    for k in ("What", "Why", "Where", "Area", "Round", "Result", "Status", "Created", "Updated", "Feedback"):
        print(f"{k + ':':<10} {opt(r.get(k)) or '-'}")


def cmd_pass(a):
    tid = table_id()
    o = options(tid)
    for i in a.ids:
        r = call("PATCH", rows_path(tid, f"{i}/"), {
            "Result": o["Result"]["passt"], "Status": o["Status"]["approved"]})
        print(f"#{r['id']} -> approved")


def cmd_feedback(a):
    tid = table_id()
    o = options(tid)
    old = call("GET", rows_path(tid, f"{a.id}/"))
    r = call("PATCH", rows_path(tid, f"{a.id}/"), {
        "Result": o["Result"]["feedback"], "Status": o["Status"]["rework"],
        "Feedback": chronicle(old.get("Feedback"), "feedback", a.text)})
    print(f"#{r['id']} -> rework")


def cmd_reworked(a):
    tid = table_id()
    old = call("GET", rows_path(tid, f"{a.id}/"))
    # The verdict is cleared: the row is unanswered again until the user
    # has looked at the reworked state.
    r = call("PATCH", rows_path(tid, f"{a.id}/"), {
        "Result": None, "Status": options(tid)["Status"]["recheck"], "Round": a.round,
        "Feedback": chronicle(old.get("Feedback"), "reworked", a.text)})
    print(f"#{r['id']} -> recheck (round {a.round})")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").set_defaults(fn=cmd_setup)
    s = sub.add_parser("add")
    s.add_argument("-a", "--area", required=True, help="topic, e.g. frontend, pipelines, host")
    s.add_argument("-r", "--round", type=int, required=True, help="check round the row is listed in")
    s.add_argument("--why", required=True, help="the change behind the check")
    s.add_argument("--where", required=True, help="where the user looks")
    s.add_argument("what")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("open")
    s.add_argument("-a", "--area")
    s.set_defaults(fn=cmd_open)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("show")
    s.add_argument("id", type=int)
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("pass")
    s.add_argument("ids", type=int, nargs="+")
    s.set_defaults(fn=cmd_pass)
    s = sub.add_parser("feedback")
    s.add_argument("id", type=int)
    s.add_argument("text")
    s.set_defaults(fn=cmd_feedback)
    s = sub.add_parser("reworked")
    s.add_argument("id", type=int)
    s.add_argument("-r", "--round", type=int, required=True)
    s.add_argument("text", help="what was changed")
    s.set_defaults(fn=cmd_reworked)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
