#!/usr/bin/env python3
"""
Create the two Baserow tables of the cost ledger (ADR-034): api_prices, api_costs.

    scripts/costs-setup.py            create what is missing, change nothing that is there
    scripts/costs-setup.py --check    only say what is missing

A table goes into the database that already holds bot_feedback, unless
MORA02_BASEROW_DB names a database id. The ids are printed; they belong into
lib/mora02_core/src/mora02_core/db/schema.py (TABLE_IDS).

Login and lookup are check-log.py's: creating a table needs the Baserow account,
whose credentials that script reads at call time and never prints.

Standard library only: the host Python has no httpx/requests.
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("check_log", os.path.join(HERE, "check-log.py"))
baserow = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baserow)


def text():
    return {"type": "text"}


def number(places: int):
    return {"type": "number", "number_decimal_places": places, "number_negative": False}


def when():
    return {"type": "date", "date_format": "ISO", "date_include_time": True, "date_time_format": "24"}


def choice(**colors):
    return {"type": "single_select",
            "select_options": [{"value": v, "color": c} for v, c in colors.items()]}


KIND = dict(text="blue", image="green", video="yellow", audio="orange", other="gray")

# {table: (primary field, [(field, definition)])}
TABLES = {
    "api_prices": ("price_id", [
        ("provider", text()),
        ("model", text()),
        ("kind", choice(**KIND)),
        ("unit", text()),
        ("per", number(0)),
        ("condition", text()),
        ("price_usd", number(8)),
        ("valid_from", when()),
        ("checked_at", when()),
        ("source", text()),
        ("note", {"type": "long_text"}),
    ]),
    "api_costs": ("booking_id", [
        ("time", when()),
        ("provider", text()),
        ("model", text()),
        ("kind", choice(**KIND)),
        ("op", text()),
        ("origin", choice(chat="blue", flow="green", command="yellow", agent="orange", other="gray")),
        ("run_id", text()),
        ("step_id", text()),
        ("session_id", text()),
        ("agent_id", text()),
        ("project", text()),
        ("items", {"type": "long_text"}),
        ("cost_usd", number(8)),
        ("usd_eur", number(6)),
        ("cost_eur", number(8)),
        ("status", choice(calculated="blue", confirmed="green", partial="yellow", unknown="red")),
        ("failed", {"type": "boolean"}),
        ("request_id", text()),
    ]),
}


def main() -> None:
    check_only = "--check" in sys.argv[1:]
    for name, (primary, fields) in TABLES.items():
        hit = baserow.find_table(name)
        if not hit:
            if check_only:
                print(f"{name}: missing")
                continue
            db = os.environ.get("MORA02_BASEROW_DB")
            if not db:
                sibling = baserow.find_table(baserow.SIBLING_TABLE)
                if not sibling:
                    sys.exit(f"no table {baserow.SIBLING_TABLE!r} to sit beside; set MORA02_BASEROW_DB")
                db = sibling[0]
            made = baserow.call("POST", f"/api/database/tables/database/{db}/",
                                {"name": name, "data": [[primary]], "first_row_header": True})
            hit = (int(db), made["id"])
            print(f"{name}: created")
        tid = hit[1]
        there = {f["name"] for f in baserow.call("GET", f"/api/database/fields/table/{tid}/")}
        missing = [(n, d) for n, d in fields if n not in there]
        for field, definition in missing:
            if check_only:
                print(f"{name}.{field}: missing")
            else:
                baserow.call("POST", f"/api/database/fields/table/{tid}/", {"name": field, **definition})
        done = "" if check_only else f", {len(missing)} added"
        print(f"{name}: table {tid}, {len(fields) + 1} fields{done}")


if __name__ == "__main__":
    main()
