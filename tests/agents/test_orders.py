#!/usr/bin/env python3
"""Standing orders: when one is due, what is written down, what the clock does with it.

Offline: agents in a temp folder, the turn is played by a stand-in.

    PYTHONPATH=lib/mora02_core/src:apps/script-runner/app python3 tests/agents/test_orders.py

The second half (the clock) needs fastapi and is skipped without it.
"""
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "lib/mora02_core/src"), str(REPO / "apps/script-runner/app")]
tmp = Path(tempfile.mkdtemp(prefix="orders-"))
for a in ("poet", "asleep", "broken"):
    (tmp / "instances" / a).mkdir(parents=True)
    (tmp / "instances" / a / "agent.json").write_text(json.dumps({"label": a, "active": a != "asleep", "model": "llama-local/current"}))
os.environ["MORA02_AGENTS_LOCAL_DIR"] = str(tmp)
os.environ["MORA02_AGENTS_DIR"] = str(REPO / "agents")
from mora02_core.agents import orders, store  # noqa: E402

RT, results = store.roots(), []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


def refused(**fields):
    try:
        orders.save("poet", {"what": "x", "repeats": "daily", **fields}, rt=RT)
    except store.Invalid:
        return True
    return False


def t(s):
    return datetime.fromisoformat(s)


def o(repeats, time="08:00", since="2026-12-01T00:00:00", **more):
    return {"id": "a", "what": "x", "repeats": repeats, "time": time, "active": True, "make_up": False, "since": since, **more}


# 2026-12-31 is a Thursday
now = t("2026-12-31T10:05:00")
record(orders.due(o("hourly"), now) == t("2026-12-31T10:00"), "every hour, on the hour")
record(orders.due(o("hourly"), t("2026-12-31T10:20:00")) is None, "twenty minutes late is missed")
record(orders.due(o("hourly", last={"for": "2026-12-31T10:00:00"}), now) is None, "not twice for the same hour")
record(orders.due(o("hourly", last={"for": "2026-12-31T10:00:00"}), t("2026-12-31T11:00:00")) == t("2026-12-31T11:00"), "the next hour again")
record(orders.due(o("hourly", since="2026-12-31T10:02:00"), now) is None, "a new order does not run for the time before it")
record(orders.due(o("daily", "10:00"), now) and orders.due(o("daily", "10:10"), now) is None, "every day at its time")
record(orders.due(o("thursday", "10:00"), now) and orders.due(o("friday", "10:00"), now) is None, "a day of the week")
record(orders.due(o("weekdays", "10:00"), now) and orders.due(o("weekdays", "10:00"), t("2027-01-02T10:01:00")) is None, "not on a Saturday")
record(orders.next_at(o("monthly", "07:00"), now) == t("2027-01-01T07:00") and orders.next_at(o("thursday", "10:00"), now) == t("2027-01-07T10:00"), "the next time, over the year's end")
late = t("2026-12-31T20:00:00")
record(orders.due(o("daily"), late) is None and orders.due(o("daily", make_up=True), late) == t("2026-12-31T08:00"), "missed: only with make_up")
record(orders.due(o("monday", make_up=True), t("2027-01-03T09:00:00")) is None, "but not after more than three days")
record(orders.due({**o("hourly"), "active": False}, now) is None and orders.next_at({**o("hourly"), "active": False}, now) is None, "paused is paused")

eve = o("hourly", starts="2027-01-01T00:00:00")
record(orders.due(eve, t("2026-12-31T23:00:05")) is None and orders.next_at(eve, now) == t("2027-01-01T00:00"), "not before: the hours until then are left out, and it says so")
record(orders.due(eve, t("2027-01-01T00:00:05")) == t("2027-01-01T00:00") and orders.next_at(eve, t("2027-01-01T00:00:05")) == t("2027-01-01T01:00"), "it begins on the stroke")
record(all([refused(starts="tomorrow"), refused(starts="32/01/2027 00:00")]) and orders._start("01/01/2027 00:00") == "2027-01-01T00:00:00", "the start as the form writes it"),
record(all([refused(what=" "), refused(repeats="often"), refused(time="25:00"), refused(time="8"), refused(what="x" * 3000)]), "nonsense is refused")
made = orders.save("poet", {"what": " Write. ", "repeats": "daily", "time": "8:05"}, rt=RT, now=t("2026-12-31T09:00:00"))
record((made["what"], made["time"]) == ("Write.", "08:05"), "saved, the time written out")
again = orders.save("poet", {"what": "Write more."}, made["id"], RT, t("2026-12-31T12:00:00"))
record(again["since"] == made["since"] and again["repeats"] == "daily", "another text does not move the clock")
orders.save("poet", {"active": False}, made["id"], RT, t("2026-12-31T12:00:00"))
back = orders.save("poet", {"active": True, "make_up": True}, made["id"], RT, t("2027-01-02T09:00:00"))
record(orders.due(back, t("2027-01-02T09:01:00")) is None, "resumed: what fell into the pause is not made up")
orders.delete("poet", made["id"], RT)
record(orders.load("poet", RT) == [], "deleted")

try:
    import agents
    import orders as clock
    from fastapi import HTTPException
except ImportError as e:
    print(f"the clock: SKIPPED ({e})")
else:
    turns = []

    async def turn(agent_id, req):
        turns.append((agent_id, req.message, req.conversation))
        await asyncio.sleep(0.05)
        if "fail" in req.message:
            raise HTTPException(status_code=502, detail="the gateway is away")
        if "crash" in req.message:
            raise RuntimeError("boom")
        return {"text": "Published."}

    agents.post_agent_message = turn
    past = datetime.now() - timedelta(minutes=1)

    def put(agent, *orders_):
        (tmp / "instances" / agent / "orders.json").write_text(json.dumps({"orders": list(orders_)}))

    def job(i, what):
        return o("daily", f"{past:%H:%M}", since=(datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")) | {"id": i, "what": what}

    async def go():
        put("poet", job("one", "write"), job("two", "fail"), job("three", "crash"))
        put("asleep", job("four", "write"))
        (tmp / "instances/broken/orders.json").write_text("{")
        await agents._TURN_LOCK.acquire()
        await clock.tick()
        record(not turns, "while somebody chats the order waits")
        agents._TURN_LOCK.release()
        for _ in range(5):
            await clock.tick()
        record([x[1] for x in turns] == ["write", "fail", "crash"], "each once; an agent switched off and a broken file do not matter", str([x[:2] for x in turns]))
        last = {x["id"]: (x["last"]["state"], x["last"]["said"]) for x in orders.load("poet", RT)}
        record(last == {"one": ("ran", "Published."), "two": ("failed", "the gateway is away"), "three": ("failed", "RuntimeError: boom")}, "what became of it is written down", str(last))
        first = turns[0][2]
        turns.clear()
        await clock.run_order("poet", "one")
        await asyncio.sleep(0.02)
        shown = clock.get_orders("poet")["orders"][0]
        record(shown["last"]["state"] == "running" and shown["next"], "run by hand: it shows that it runs")
        try:
            await clock.run_order("poet", "one")
            record(False, "not twice at a time")
        except HTTPException as e:
            record(e.status_code == 409, "not twice at a time")
        await asyncio.sleep(0.2)
        record(len(turns) == 1 and turns[0][2].startswith("order-one-") and first.startswith("order-one-"), "a conversation of its own")
        orders.begin("poet", "one", datetime.now(), RT)
        record("restarted" in clock.get_orders("poet")["orders"][0]["last"]["said"], "a run cut off by a restart is no run")

    asyncio.run(go())

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
