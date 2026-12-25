"""What the paid APIs cost: the daily fetch and how it stands (ADR-034).

    POST /costs/refresh   fetch the prices and the euro rate, send waiting bookings;
                          ?notify_user=1 tells the user over Signal, if there is news
    GET  /costs/state     when that last worked, and what waits

A timer on the host calls the first once a day (scripts/system/mora02-prices.timer).
"""

import asyncio
import os

from fastapi import APIRouter, HTTPException

from mora02_core import costs, price_feed, pricing
from mora02_core._common import get_logger
from mora02_core.notify import NotifyError, notify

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
