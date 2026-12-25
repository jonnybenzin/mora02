#!/usr/bin/env python3
"""What the dashboard reads from the ledger: sums, per API, per run or chat. Offline."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(tempfile.mkdtemp(prefix="overview-"))
os.environ.update(MORA02_COSTS_DIR=str(HOME), MORA02_COSTS_SEND="0", MORA02_PIPELINE_LOG_DIR=str(HOME / "logs"))
sys.path.insert(0, str(ROOT / "apps/script-runner/app"))
sys.path.insert(0, str(ROOT / "lib/mora02_core/src"))

import cost_routes as cr  # noqa: E402
from mora02_core.pipeline import runlog  # noqa: E402

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  {detail}"))


def row(n, time, origin="flow", eur=0.1, **more):
    return {"booking_id": f"b{n}", "time": time, "provider": "google", "model": "pic", "origin": origin, "op": "", "run_id": "", "session_id": "",
            "agent_id": "", "cost_usd": eur, "cost_eur": eur, "status": "calculated", "failed": False, **more}


RUN = "20261225_101010_aabbccdd"
runlog.log_event(RUN, "run_start", pipeline="poster", trigger="manual")
ROWS = [
    row(6, "2026-12-25T10:00:00Z", "command", run_id="20261225_110000_11112222", session_id="chat0001", op="image.generate"),
    row(5, "2026-12-25T09:00:00Z", "chat", 0.02, session_id="chat0001", provider="anthropic", model="sonnet"),
    row(4, "2026-12-25T08:00:00Z", run_id=RUN, op="image.edit", failed=True),
    row(3, "2026-12-25T07:00:00Z", run_id=RUN, op="llm.prompt", provider="anthropic", model="sonnet", cost_usd=None, cost_eur=None, status="unknown"),
    row(2, "2026-12-24T22:30:00Z", "chat", 0.01, session_id="chat0001", provider="anthropic", model="haiku"),
    row(1, "2026-12-01T00:00:00Z", "other", op="image.generate"),
]
reads = 0


async def ledger():
    global reads
    reads += 1
    return ROWS


cr.costs.rows = ledger


async def run():
    d = await cr.costs_overview(latest=2)
    by = {e["id"]: e for e in d["entries"]}
    check("one entry per run and chat, the newest first", [e["id"] for e in d["entries"]] == ["20261225_110000_11112222", "chat0001", RUN, "b1"], list(by))
    check("a picture made from a chat is a run, not part of the chat", by["chat0001"]["calls"] == 2 and by["chat0001"]["eur"] == 0.03, by["chat0001"])
    check("a run carries its flow's name and its steps in order", (by[RUN]["name"], by[RUN]["ops"]) == ("poster", ["llm.prompt", "image.edit"]), by[RUN])
    check("what has no price is said, not counted as nothing", (by[RUN]["open"], by[RUN]["failed"], by[RUN]["eur"]) == (1, 1, 0.1), by[RUN])
    check("short id: the last eight", by[RUN]["short_id"] == "aabbccdd")
    check("a run without a log has no name and does no harm", by["20261225_110000_11112222"]["name"] == "")
    check("entries add up to the total", abs(sum(e["eur"] for e in d["entries"]) - d["total"]["eur"]) < 1e-9 and sum(e["calls"] for e in d["entries"]) == 6, d["total"])
    check("per API, dearest first", [p["provider"] for p in d["providers"]] == ["google", "anthropic"], d["providers"])
    # midnight in Berlin is 23:00 UTC the day before
    t = await cr.costs_overview(since="2026-12-25T00:00:00+01:00", latest=3)
    check("since: from the reader's midnight on", t["total"]["calls"] == 4 and all(e["id"] != "b1" for e in t["entries"]), t["total"])
    check("latest does not care about the span", len(t["latest"]) == 3 and t["latest"][1]["eur"] == 0.03, t["latest"])
    check("asked twice, read once", reads == 1, reads)
    (HOME / "bookings-2026-12.jsonl").write_text(json.dumps(ROWS[0]) + "\n")
    await cr.costs_overview()
    check("a new booking is read at once", reads == 2, reads)
    for bad in ("yesterday", "2026-12-25T00:00:00"):
        try:
            await cr.costs_overview(since=bad)
            check(f"refuses since={bad}", False)
        except cr.HTTPException as e:
            check(f"refuses since={bad}", e.status_code == 422)

    async def away():
        raise RuntimeError("down")
    cr.costs.rows = away
    cr._ledger["stamp"] = None
    try:
        await cr.costs_overview()
        check("Baserow away is an error, not a zero", False)
    except cr.HTTPException as e:
        check("Baserow away is an error, not a zero", e.status_code == 502)


asyncio.run(run())
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
