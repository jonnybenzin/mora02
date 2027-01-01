"""The clock for the agents' standing orders, and the routes the builder edits them with.

One clock for all agents, in this process: it runs after a fresh clone without anything set up
on the host. What an order is and when it is due is mora02_core.agents.orders.

An order runs as one turn of the agent, like a message in the chat, in a conversation of its
own each time: what it wrote an hour ago would only be copied. It says that the turn went
through or not; whether the work is good is in what the agent said, which is shown beside it.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import agents
from mora02_core._common import get_logger
from mora02_core.agents import orders
from mora02_core.agents.store import StoreError, iter_instances, load_manifest

log = get_logger("orders")
router = APIRouter(tags=["agents"])
TICK_S = 15
_RUNNING: set[tuple[str, str]] = set()
_BY_HAND: set[asyncio.Task] = set()   # held, or the garbage collector may take a running task
_COMPLAINED: dict[str, str] = {}


async def run(agent_id: str, order: dict, at: datetime) -> None:
    key = (agent_id, order["id"])
    if key in _RUNNING:
        return
    _RUNNING.add(key)
    try:
        await asyncio.to_thread(orders.begin, agent_id, order["id"], at, agents.ROOTS)
        ok, said = True, ""
        try:
            req = agents.AgentMessage(message=order["what"], conversation=f"order-{order['id']}-{datetime.now():%Y%m%d%H%M%S}")
            said = (await agents.post_agent_message(agent_id, req)).get("text") or ""
        except HTTPException as e:
            ok, said = False, str(e.detail)
        except Exception as e:   # the clock goes on whatever one order runs into
            log.exception("order %s of %s", order["id"], agent_id)
            ok, said = False, f"{type(e).__name__}: {e}"
        await asyncio.to_thread(orders.finish, agent_id, order["id"], ok, said, agents.ROOTS)
        log.info("order %s of %s for %s: %s", order["id"], agent_id, at, "ran" if ok else "failed")
    except StoreError as e:   # deleted while it ran
        log.info("order %s of %s: %s", order["id"], agent_id, e)
    finally:
        _RUNNING.discard(key)


def _due(now: datetime) -> list[tuple[str, dict, datetime]]:
    out = []
    for folder in iter_instances(agents.ROOTS):
        if not load_manifest(folder.name, agents.ROOTS).get("active", True):
            continue
        try:
            for o in orders.load(folder.name, agents.ROOTS):
                at = orders.due(o, now)
                if at:
                    out.append((folder.name, o, at))
        except (StoreError, KeyError, TypeError, ValueError) as e:   # one broken file, not all agents
            if _COMPLAINED.get(folder.name) != str(e):   # once, not four times a minute
                _COMPLAINED[folder.name] = str(e)
                log.warning("orders of %s: %s", folder.name, e)
    return sorted(out, key=lambda x: x[2])


async def tick() -> None:
    """Run one order that is due. One, and only while nobody is talking to an agent: whoever
    sits at the keyboard goes first, and the next look is a moment away."""
    if agents._TURN_LOCK.locked():
        return
    found = await asyncio.to_thread(_due, datetime.now())
    if found and not agents._TURN_LOCK.locked():
        await run(*found[0])


@contextlib.asynccontextmanager
async def clock(app):
    async def on():
        while True:
            try:
                await tick()
            except Exception:
                log.exception("the clock stumbled")
            await asyncio.sleep(TICK_S)
    task = asyncio.create_task(on())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


# ---------------------------------------------------------------- the builder's side

def _shown(agent_id: str, order: dict) -> dict:
    out, last = dict(order), order.get("last")
    if last and last["state"] == "running" and (agent_id, order["id"]) not in _RUNNING:
        out["last"] = {**last, "state": "failed", "said": "The service was restarted while it ran."}
    nxt = orders.next_at(order, datetime.now())
    out["next"] = nxt.isoformat(timespec="seconds") if nxt else None
    out["words"] = orders.REPEATS[order["repeats"]] + ("" if order["repeats"] == "hourly" else f", {order['time']}")
    return out


@contextlib.contextmanager
def _refusals():
    try:
        yield
    except StoreError as e:
        raise agents._store_error(e)


class Order(BaseModel):
    what: Optional[str] = None
    repeats: Optional[str] = None
    time: Optional[str] = None
    active: Optional[bool] = None
    make_up: Optional[bool] = None
    starts: Optional[str] = None


@router.get("/agents/{agent_id}/orders")
def get_orders(agent_id: str):
    with _refusals():
        return {"orders": [_shown(agent_id, o) for o in orders.load(agent_id, agents.ROOTS)],
                "repeats": [{"key": k, "words": w} for k, w in orders.REPEATS.items()]}


@router.post("/agents/{agent_id}/orders")
def post_order(agent_id: str, req: Order):
    with _refusals():
        return _shown(agent_id, orders.save(agent_id, req.model_dump(), rt=agents.ROOTS))


@router.put("/agents/{agent_id}/orders/{order_id}")
def put_order(agent_id: str, order_id: str, req: Order):
    with _refusals():
        return _shown(agent_id, orders.save(agent_id, req.model_dump(), order_id, rt=agents.ROOTS))


@router.delete("/agents/{agent_id}/orders/{order_id}")
def delete_order(agent_id: str, order_id: str):
    with _refusals():
        orders.delete(agent_id, order_id, agents.ROOTS)
    return {"deleted": order_id}


@router.post("/agents/{agent_id}/orders/{order_id}/run", status_code=202)
async def run_order(agent_id: str, order_id: str):
    """Once, now, beside its times; the answer does not wait for the turn."""
    with _refusals():
        found = [o for o in orders.load(agent_id, agents.ROOTS) if o["id"] == order_id]
    if not found:
        raise HTTPException(status_code=404, detail=f"no order {order_id!r}")
    if (agent_id, order_id) in _RUNNING:
        raise HTTPException(status_code=409, detail="it is running already")
    task = asyncio.create_task(run(agent_id, found[0], datetime.now()))
    _BY_HAND.add(task)
    task.add_done_callback(_BY_HAND.discard)
    return {"started": order_id}
