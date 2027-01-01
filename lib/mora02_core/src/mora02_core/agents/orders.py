"""Standing orders: what an agent does by the clock, without being asked.

They lie beside the agent as ``instances/<id>/orders.json`` and not in its manifest, because
they hold from the moment they are saved: the gateway knows nothing of them, so there is
nothing to roll out, and a pause that waited for a rollout would be no pause.

This module knows files and times. Who looks at the clock and runs the turn is script-runner
(apps/script-runner/app/orders.py); it is the only process that writes here.

Times are the local ones of the machine, without a zone: "every day at eight" means eight on
the clock on the wall, in summer and in winter.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .store import Invalid, NotFound, Roots, _inherit_owner, _r, find_instance

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# what the form offers -> the words for it; the form has no list of its own
REPEATS: dict[str, str] = {
    "hourly": "Every hour", "daily": "Every day", "weekdays": "Monday to Friday",
    **{d: f"Every {d.capitalize()}" for d in DAYS}, "monthly": "1st of the month",
}
WHAT_MAX, SAID_MAX, MOST = 2000, 600, 12
LATE = timedelta(minutes=15)      # a restart or a long chat makes nobody miss an order
MAKE_UP = timedelta(days=3)       # how old a missed one may be and still be made up, once
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
_LOCK = threading.Lock()


def _file(agent_id: str, rt: Roots | None) -> Path:
    folder = find_instance(agent_id, _r(rt))
    if folder is None:
        raise NotFound(f"no agent {agent_id!r}")
    return folder / "orders.json"


def load(agent_id: str, rt: Roots | None = None) -> list[dict]:
    path = _file(agent_id, rt)
    try:
        return json.loads(path.read_text(encoding="utf-8"))["orders"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Invalid(f"orders.json of {agent_id} cannot be read: {e}") from e


def _write(agent_id: str, orders: list[dict], rt: Roots | None) -> None:
    path = _file(agent_id, rt)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"orders": orders}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _inherit_owner(tmp)
    os.replace(tmp, path)


def _find(orders: list[dict], order_id: str) -> dict:
    for o in orders:
        if o["id"] == order_id:
            return o
    raise NotFound(f"no order {order_id!r}")


def _stamp(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _start(text: str) -> str:
    """Not before this time, or empty: from now on. As the form shows it, or as it is kept."""
    for shape in ("%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            return _stamp(datetime.strptime(text.strip(), shape))
        except ValueError:
            continue
    if text.strip():
        raise Invalid("not before: day/month/year and time, like 01/01/2027 00:00")
    return ""


def save(agent_id: str, fields: dict, order_id: str = "", rt: Roots | None = None, now: datetime | None = None) -> dict:
    """Make an order, or change the fields given of one that is there."""
    now = now or datetime.now()
    with _LOCK:
        orders = load(agent_id, rt)
        if order_id:
            order = _find(orders, order_id)
        elif len(orders) >= MOST:
            raise Invalid(f"an agent has at most {MOST} standing orders")
        else:
            order = {"id": secrets.token_hex(4), "what": "", "repeats": "", "time": "08:00", "active": True, "make_up": False, "starts": ""}
        new = {**order, **{k: v for k, v in fields.items() if k in ("what", "repeats", "time", "active", "make_up", "starts") and v is not None}}
        new["what"] = str(new["what"]).strip()
        if not new["what"] or len(new["what"]) > WHAT_MAX:
            raise Invalid(f"what is to be done: a text of at most {WHAT_MAX} characters")
        if new["repeats"] not in REPEATS:
            raise Invalid(f"repeats: one of {', '.join(REPEATS)}")
        m = _TIME.fullmatch(str(new["time"]).strip())
        if not m:
            raise Invalid("time: hours and minutes, like 08:00")
        new["time"] = f"{int(m[1]):02d}:{m[2]}"
        new["starts"] = _start(str(new.get("starts") or ""))
        if any(new[k] != order.get(k) for k in ("repeats", "time", "active")) or "since" not in new:
            new["since"] = _stamp(now)   # what was due before is not made up: it was another order then
        if order_id:
            orders[orders.index(order)] = new
        else:
            orders.append(new)
        _write(agent_id, orders, rt)
        return new


def delete(agent_id: str, order_id: str, rt: Roots | None = None) -> None:
    with _LOCK:
        orders = load(agent_id, rt)
        orders.remove(_find(orders, order_id))
        _write(agent_id, orders, rt)


def _is_day(order: dict, day: datetime) -> bool:
    r = order["repeats"]
    return r == "daily" or (r == "weekdays" and day.weekday() < 5) or (r == "monthly" and day.day == 1) or (r in DAYS and day.weekday() == DAYS.index(r))


def _turn(order: dict, now: datetime, step: int) -> datetime:
    """The last time it was due (step -1, now included) or the next one (step 1)."""
    if order["repeats"] == "hourly":
        full = now.replace(minute=0, second=0, microsecond=0)
        return full if step < 0 else full + timedelta(hours=1)
    h, m = map(int, order["time"].split(":"))
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    while not _is_day(order, at) or (at > now if step < 0 else at <= now):
        at += timedelta(days=step)
    return at


def next_at(order: dict, now: datetime) -> datetime | None:
    if not order["active"]:
        return None
    if order.get("starts"):   # a moment before it, for the start itself may be the time
        now = max(now, datetime.fromisoformat(order["starts"]) - timedelta(seconds=1))
    return _turn(order, now, 1)


def due(order: dict, now: datetime) -> datetime | None:
    """The time it should have run and has not, or None."""
    if not order["active"]:
        return None
    at = _turn(order, now, -1)
    if at <= datetime.fromisoformat(order["since"]):
        return None
    if order.get("starts") and at < datetime.fromisoformat(order["starts"]):
        return None
    last = order.get("last")
    if last and at <= datetime.fromisoformat(last["for"]):
        return None
    return at if now - at <= (MAKE_UP if order["make_up"] else LATE) else None


def begin(agent_id: str, order_id: str, at: datetime, rt: Roots | None = None, now: datetime | None = None) -> dict:
    """Written down before the turn, not after: an order that takes the service down with it
    is not tried again and again."""
    return _note(agent_id, order_id, {"for": _stamp(at), "at": _stamp(now or datetime.now()), "state": "running", "said": ""}, rt)


def finish(agent_id: str, order_id: str, ok: bool, said: str, rt: Roots | None = None) -> dict:
    said = said.strip()
    return _note(agent_id, order_id, {"state": "ran" if ok else "failed", "said": said if len(said) <= SAID_MAX else said[:SAID_MAX - 1] + "…"}, rt)


def _note(agent_id: str, order_id: str, what: dict, rt: Roots | None) -> dict:
    with _LOCK:
        orders = load(agent_id, rt)
        order = _find(orders, order_id)
        order["last"] = {**(order.get("last") or {}), **what}
        _write(agent_id, orders, rt)
        return order
