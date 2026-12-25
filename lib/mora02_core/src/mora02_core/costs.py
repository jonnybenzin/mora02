"""The cost ledger: one row per paid call, written here and nowhere else (ADR-034).

    from mora02_core import costs
    with costs.context(origin="flow", run_id=run_id, step_id="pic", op="image.generate"):
        ...                                       # whatever pays in here books itself
    costs.book("anthropic", "claude-sonnet-5-6", {"token_in": 812, "token_out": 96}, kind="text")

A booking is worked out at once (amounts from the answer, price of the moment from
mora02_core.pricing) and written to disk before anything else:

    <dir>/bookings-YYYY-MM.jsonl   every booking, for good
    <dir>/outbox/<id>.json         what Baserow does not have yet

Then it goes to the table api_costs. If Baserow is down it stays in the outbox and
goes with the next booking or the daily price refresh; its id keeps it from being
written twice.

Hard rule: booking never breaks or delays the call it books. Nothing here raises.

A price nobody knows is not zero: the row carries the amounts, the status "unknown"
and an empty cost. A sum is always computed from the rows, never stored.

Config (env):
  MORA02_COSTS_DIR    where the files go (default /data/costs)
  MORA02_COSTS_SEND   "0" keeps everything in the outbox (tests)
"""

from __future__ import annotations

import asyncio
import contextvars
import fcntl
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from mora02_core import pricing
from mora02_core._common import get_logger

log = get_logger("mora02_core.costs")

TABLE = "api_costs"
ORIGINS = ("chat", "flow", "command", "agent", "other")
_FIELDS = ("origin", "op", "run_id", "step_id", "session_id", "agent_id", "project")

_context: contextvars.ContextVar[dict] = contextvars.ContextVar("mora02_cost_context", default={})
_sending: "asyncio.Task | None" = None


def set_context(**fields: Any) -> None:
    """Say who pays from here on, for the rest of this task (a request, a step)."""
    _context.set({**_context.get(), **{k: v for k, v in fields.items() if k in _FIELDS and v}})


def current_context() -> dict:
    return dict(_context.get())


@contextmanager
def context(**fields: Any) -> Iterator[None]:
    """The same for a block. Tasks started inside carry it with them."""
    token = _context.set({**_context.get(), **{k: v for k, v in fields.items() if k in _FIELDS and v}})
    try:
        yield
    finally:
        _context.reset(token)


# ── booking ──────────────────────────────────────────────────────────────────

def _priced(model: str, amounts: dict[str, float], condition: str) -> tuple[list[dict], float | None]:
    """The parts of a call with the price of each, and their sum; None if one has no price."""
    prompt = sum(v for k, v in amounts.items() if k in ("token_in", "token_cache_read", "token_cache_write"))
    items, total = [], 0.0
    known = True
    for unit, amount in amounts.items():
        if not amount:
            continue
        price = pricing.price_of(model, unit, condition=condition, prompt_tokens=prompt)
        part: dict[str, Any] = {"unit": unit, "amount": amount}
        if condition:
            part["condition"] = condition
        if price is None:
            known = False
        else:
            part.update(price_usd=price["price_usd"], per=price["per"],
                        cost_usd=round(amount / price["per"] * price["price_usd"], 8))
            total += part["cost_usd"]
        items.append(part)
    return items, round(total, 8) if known else None


def book(provider: str, model: str, amounts: dict[str, float], *, kind: str,
         condition: str = "", failed: bool = False, partial: bool = False,
         request_id: str = "", who: dict | None = None) -> dict | None:
    """Book one paid call. Returns the row, or None when nothing was used.

    ``amounts``  what the provider says was used, by unit: token_in, token_out,
                 token_cache_read, token_cache_write, image, second
    ``condition`` the price step, where a model has several ("2K")
    ``failed``   the call gave nothing usable and was charged all the same
    ``partial``  more was used than is known here; the cost is the least it was
    ``who``      the context to book under, for a caller whose own is gone
    """
    try:
        amounts = {k: v for k, v in amounts.items() if v}
        if not amounts:
            return None
        items, usd = _priced(model, amounts, condition)
        rate = pricing.usd_eur()
        ctx = {**_context.get(), **(who or {})}
        row = {
            "booking_id": uuid.uuid4().hex,
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "provider": provider,
            "model": model,
            "kind": kind,
            **{f: ctx.get(f) or "" for f in _FIELDS},
            "items": items,
            "cost_usd": usd,
            "usd_eur": round(rate, 6),
            "cost_eur": None if usd is None else round(usd * rate, 8),
            "status": "unknown" if usd is None else "partial" if partial else "calculated",
            "failed": failed,
            "request_id": request_id or "",
        }
        if row["origin"] not in ORIGINS:
            row["origin"] = "other"
        if usd is None:
            log.warning("no price for %s %s (%s): booked without an amount", provider, model, ", ".join(amounts))
        if _store(row):
            _send_soon()
        return row
    except Exception:  # noqa: BLE001 - see the hard rule above
        log.exception("booking failed: %s %s %s", provider, model, amounts)
        return None


def usd_of(row: dict | None) -> float:
    """The amount for a log line that wants a number."""
    return (row or {}).get("cost_usd") or 0.0


# ── files ────────────────────────────────────────────────────────────────────

def costs_dir() -> Path:
    return Path(os.environ.get("MORA02_COSTS_DIR", pricing.DEFAULT_DIR))


def _store(row: dict) -> bool:
    line = json.dumps(row, ensure_ascii=False)
    try:
        outbox = costs_dir() / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        with open(costs_dir() / f"bookings-{row['time'][:7]}.jsonl", "a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)   # several services write here
            fh.write(line + "\n")
        # written beside and renamed: a sender never reads half a booking
        waiting = outbox / f"{row['booking_id']}.tmp"
        waiting.write_text(line, encoding="utf-8")
        waiting.rename(waiting.with_suffix(".json"))
        return True
    except OSError as e:
        # The last trace of it: the container log.
        log.error("booking not written (%s): %s", e, line)
        return False


def waiting() -> int:
    """How many bookings Baserow does not have yet."""
    try:
        return len(list((costs_dir() / "outbox").glob("*.json")))
    except OSError:
        return 0


# ── Baserow ──────────────────────────────────────────────────────────────────

def _send_soon() -> None:
    global _sending
    if os.environ.get("MORA02_COSTS_SEND") == "0":
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return   # no loop here (a script): the next booking of a service takes it along
    if _sending is None or _sending.done() or _sending.get_loop() is not loop:
        # an empty context: the sender is nobody's step and nobody's chat
        _sending = loop.create_task(_send_quietly(), context=contextvars.Context())


async def _send_quietly() -> None:
    try:
        await send()
    except Exception as e:  # noqa: BLE001 - what was not sent is still in the outbox
        log.warning("bookings not sent, they wait in the outbox: %s", e)


def _as_cells(row: dict) -> dict:
    return {**row, "items": json.dumps(row["items"], ensure_ascii=False),
            "cost_usd": _decimal(row["cost_usd"]), "cost_eur": _decimal(row["cost_eur"])}


def _decimal(value: float | None) -> str | None:
    return None if value is None else f"{value:.8f}"   # never 9.8e-05


async def send() -> int:
    """Bring what waits in the outbox into Baserow. Returns how many rows went.

    One sender at a time, across the services: it holds the lock file. Whoever finds
    it taken waits a moment, for its own booking may have come after the other's look.
    """
    from mora02_core.db import api as db   # needs httpx, which a booking does not

    outbox = costs_dir() / "outbox"
    if not outbox.is_dir():
        return 0
    sent = 0
    with open(outbox / ".lock", "w") as lock:
        for _ in range(30):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(1)
        else:
            return 0
        refused: set[Path] = set()
        while todo := sorted(set(outbox.glob("*.json")) - refused, key=lambda p: p.stat().st_mtime):
            for path in todo:
                try:
                    row = json.loads(path.read_text(encoding="utf-8"))
                    # an insert whose answer was lost has happened all the same
                    if not await db.query(TABLE, filter={"booking_id": row["booking_id"]}, size=1):
                        await db.insert(TABLE, _as_cells(row))
                except (db.DbError, ValueError, KeyError) as e:
                    log.warning("booking %s refused, it stays in the outbox: %s", path.stem, e)
                    refused.add(path)
                    continue
                path.unlink(missing_ok=True)
                sent += 1
    return sent


# ── reading ──────────────────────────────────────────────────────────────────

def _cell(value: Any) -> Any:
    return value.get("value") if isinstance(value, dict) else value


async def rows(since: datetime | None = None, *, user_id: str = "default") -> list[dict]:
    """The bookings, newest first, with numbers as numbers."""
    from mora02_core.db import api as db

    where = {}
    if since is not None:
        stamp = since.astimezone(timezone.utc)
        where["time__date_is_on_or_after"] = f"UTC?{stamp.date().isoformat()}?exact_date"
    out = []
    # Asked for oldest first. Baserow counts the rows and then fetches that many: a booking
    # that arrives between the two pushes the last row out. This way that is the new
    # booking itself, which the next look has, and not an old one missing from a sum.
    found = await db.query(TABLE, filter=where, order_by="time", size=200, all_pages=True, user_id=user_id)
    for raw in reversed(found):
        row = {k: _cell(v) for k, v in raw.items()}
        for field in ("cost_usd", "cost_eur", "usd_eur"):
            row[field] = float(row[field]) if row.get(field) not in (None, "") else None
        try:
            row["items"] = json.loads(row.get("items") or "[]")
        except ValueError:
            row["items"] = []
        # Baserow filters by the day, the caller may mean an hour
        if since is not None and datetime.fromisoformat(row["time"].replace("Z", "+00:00")) < since:
            continue
        out.append(row)
    return out


def total(bookings: list[dict]) -> dict:
    """calls, usd, eur - and ``open``: how many of the calls cost more than is known."""
    return {
        "calls": len(bookings),
        "usd": round(sum(r["cost_usd"] or 0 for r in bookings), 8),
        "eur": round(sum(r["cost_eur"] or 0 for r in bookings), 8),
        "open": sum(r["status"] in ("unknown", "partial") for r in bookings),
    }


def grouped(bookings: list[dict], *by: str) -> list[dict]:
    """Totals per value of one or more fields, dearest first."""
    groups: dict[tuple, list[dict]] = {}
    for row in bookings:
        groups.setdefault(tuple(row.get(f) or "" for f in by), []).append(row)
    out = [{**dict(zip(by, key)), **total(rs)} for key, rs in groups.items()]
    return sorted(out, key=lambda g: -g["usd"])
