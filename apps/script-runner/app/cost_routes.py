"""What the paid APIs cost: the daily fetch and how it stands (ADR-034).

    POST /costs/refresh   fetch the prices and the euro rate, send waiting bookings;
                          ?notify_user=1 tells the user over Signal, if there is news
    GET  /costs/state     when that last worked, and what waits
    GET  /costs/overview  what was paid since a moment: the sum, per API, per run or chat

A timer on the host calls the first once a day (scripts/system/mora02-prices.timer).
"""

import asyncio
import os
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException

from mora02_core import costs, price_feed, pricing
from mora02_core._common import get_logger
from mora02_core.notify import NotifyError, notify
from mora02_core.pipeline import runlog

log = get_logger("script_runner.costs")
router = APIRouter()
_one_at_a_time = asyncio.Lock()   # two fetches together would write a new price twice


@router.post("/costs/refresh")
async def costs_refresh(notify_user: bool = False):
    async with _one_at_a_time:
        try:
            result = await price_feed.refresh()
        except Exception as e:  # noqa: BLE001 - Baserow away, disk full: said, not a bare 500
            log.exception("price refresh failed")
            raise HTTPException(status_code=502, detail=f"price refresh failed: {type(e).__name__}: {e}")
    target = os.environ.get("MORA02_SIGNAL_TARGET")
    result["notified"] = False
    if notify_user and result["news"] and target:
        try:
            await notify("signal", target, "mora02 prices\n" + "\n".join(f"- {n}" for n in result["news"]))
            result["notified"] = True
        except NotifyError as e:
            log.warning("prices: Signal not reached: %s", e)
    return result


@router.get("/costs/state")
async def costs_state():
    snap = pricing.snapshot()
    return {"fetched_at": snap.get("fetched_at"), "prices": len(snap.get("prices", [])),
            "usd_eur": pricing.usd_eur(), "rate_date": pricing.rate_date(),
            "problems": snap.get("problems", []), "bookings_waiting": costs.waiting()}


# ── the ledger, as the dashboard asks for it ─────────────────────────────────

LEDGER_MAX_AGE = 60.0   # seconds; a row corrected by hand in Baserow shows after that
_ledger: dict = {"stamp": None, "at": 0.0, "rows": []}
_ledger_lock = asyncio.Lock()
_run_names: dict[str, str] = {}


def _ledger_stamp() -> tuple:
    """Changes with every booking: once when it is written, once when it reaches Baserow."""
    d = costs.costs_dir()
    try:
        return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in d.glob("bookings-*.jsonl"))) + (costs.waiting(),)
    except OSError:
        return ()


async def _bookings() -> list[dict]:
    """All bookings, newest first. The page asks every few seconds, Baserow only when
    something was booked."""
    async with _ledger_lock:
        stamp = _ledger_stamp()
        if stamp != _ledger["stamp"] or time.monotonic() - _ledger["at"] > LEDGER_MAX_AGE:
            _ledger.update(rows=await costs.rows(), stamp=stamp, at=time.monotonic())
        return _ledger["rows"]


def _run_name(run_id: str) -> str:
    """What the flow of a run is called, from the run's log; it never changes."""
    if run_id not in _run_names:
        try:
            _run_names[run_id] = (runlog.start_of(runlog.read_events(run_id)) or {}).get("pipeline") or ""
        except (OSError, ValueError):   # the log is gone or the id is none
            _run_names[run_id] = ""
    return _run_names[run_id]


def _entries(rows: list[dict]) -> list[dict]:
    """One entry per run, chat or conversation with an agent, the one last paid for first.
    A picture made from a chat is a run of its own; a single call that belongs to nothing
    stands for itself."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (("run", r["run_id"]) if r.get("run_id") else (r["origin"], r["session_id"]) if r.get("session_id")
               else ("call", r["booking_id"]))
        groups.setdefault(key, []).append(r)
    out = []
    for (kind, ident), rs in groups.items():
        out.append({
            "kind": kind, "id": ident, "short_id": ident[-8:], "origin": rs[0]["origin"], "time": rs[0]["time"],
            "name": _run_name(ident) if kind == "run" else "", "agent_id": rs[0].get("agent_id") or "",
            "session_id": rs[0].get("session_id") or "",
            "ops": list(dict.fromkeys(r["op"] for r in reversed(rs) if r.get("op"))),
            "models": list(dict.fromkeys(r["model"] for r in reversed(rs))),
            "failed": sum(bool(r.get("failed")) for r in rs), **costs.total(rs),
        })
    return out


@router.get("/costs/overview")
async def costs_overview(since: str = "", latest: int = 0):
    """``since`` an ISO time with its zone (the page knows what "today" is where it is
    read), empty for all. ``latest`` adds the newest entries whatever ``since`` says."""
    start = None
    if since:
        try:
            start = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            start = None
        if start is None or start.tzinfo is None:
            raise HTTPException(status_code=422, detail="since: an ISO time with its zone, like 2026-12-25T00:00:00+01:00")
    try:
        rows = await _bookings()
    except Exception as e:  # noqa: BLE001 - Baserow away: said, so nobody reads a zero
        log.warning("ledger not read: %s", e)
        raise HTTPException(status_code=502, detail=f"ledger not read: {type(e).__name__}: {e}")
    chosen = [r for r in rows if start is None or datetime.fromisoformat(r["time"].replace("Z", "+00:00")) >= start]

    def shape() -> dict:   # reads run logs: not on the event loop
        return {"total": costs.total(chosen), "providers": costs.grouped(chosen, "provider"), "entries": _entries(chosen),
                "latest": _entries(rows)[:max(0, latest)], "prices_at": pricing.snapshot().get("fetched_at")}
    return await asyncio.to_thread(shape)
