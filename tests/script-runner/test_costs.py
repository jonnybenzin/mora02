#!/usr/bin/env python3
"""Does every paid call become one right row? (ADR-034)

Offline and free: the database is a list, the price pages are small copies.

Usage:
    PYTHONPATH=lib/mora02_core/src python3 tests/script-runner/test_costs.py
"""

import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="costs-"))
os.environ.update(MORA02_COSTS_DIR=str(HOME), MORA02_COSTS_SEND="0")
os.environ.pop("MORA02_USD_EUR", None)

from mora02_core import costs, price_feed as feed, pricing  # noqa: E402

passed = failed = 0


def check(name: str, ok: bool, detail="") -> None:
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(f"[{'  ok  ' if ok else ' FAIL '}] {name}{'' if ok else f': {detail}'}")


def raises(fn, *a) -> str:
    try:
        fn(*a)
    except ValueError as e:
        return str(e) or "raised"
    return ""


ANTHROPIC = """
| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |
| :---- | :---- | :---- | :---- | :---- | :---- |
| Claude Sonnet 5.6 | $2 / MTok | $2.50 / MTok | $4 / MTok | $0.10 / MTok<sup>2</sup> | $10 / MTok |
| Claude Opus 4.1 ([retired, except](https://x)) | $15 / MTok | $18.75 / MTok | $30 / MTok | $1.50 / MTok | $75 / MTok |
| Claude Haiku 5.5 (for prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.20 / MTok | $0.01 / MTok | $0.50 / MTok |
| Claude Haiku 5.5 (for prompts over 100,000 tokens) | $0.50 / MTok | $0.625 / MTok | $1 / MTok | $0.05 / MTok | $2.50 / MTok |

| Model | Batch |
| Claude Sonnet 5.6 | $1 / MTok |
"""
GOOGLE = """
## Pro {#pro}

*[`gemini-3-pro-image`](/x)*

<tr><td>

Output price

</td><td>
$120.00 (images)
Equivalent to $0.134 per 1K/2K image
and $0.24 per 4K image
</td></tr>
<tr><td>Output price</td><td>$0.067 per 1K/2K image</td></tr>

## Old {#old}

*[`gemini-2.5-flash-image`](/x)*

<tr><td>Output price</td><td>$0.039 per image*</td></tr>
"""


def sources() -> list[dict]:
    rows = feed.parse_anthropic(ANTHROPIC)
    price = {(r["model"], r["unit"], r["condition"]): r["price_usd"] for r in rows}
    check("Claude: a price per unit", price["claude-sonnet-5-6", "token_cache_read", ""] == 0.10, price)
    check("Claude: steps by the length of the prompt", price["claude-haiku-5-5", "token_in", "prompt>100000"] == 0.5)
    check("Claude: only the first table counts", price["claude-sonnet-5-6", "token_in", ""] == 2.0)
    check("Claude: retired is said", {r["model"] for r in rows if r["note"]} == {"claude-opus-4-1"})
    check("Claude: a page rebuilt is an error, not a price", raises(feed.parse_anthropic, "# Pricing\nnew look"))
    check("Claude: a cell that is no price is an error",
          raises(feed.parse_anthropic, ANTHROPIC.replace("$10 / MTok |\n| Claude Opus", "ask us |\n| Claude Opus")))
    pics = feed.parse_google(GOOGLE)
    check("Google: a price per size, standard tier",
          {(r["condition"], r["price_usd"]) for r in pics if "pro" in r["model"]} == {("1K", .134), ("2K", .134), ("4K", .24)}, pics)
    check("Google: one price for every size", [(r["condition"], r["price_usd"]) for r in pics if "2.5" in r["model"]] == [("", .039)])
    check("ECB: euros for a dollar", feed.parse_ecb("<Cube time='2026-12-24'><Cube currency='USD' rate='1.25'/>") == (0.8, "2026-12-24"))
    fal = {"endpoint_id": "fal-ai/x", "unit_price": 0.06, "currency": "USD"}
    check("fal: per picture", feed.parse_fal({"prices": [{**fal, "unit": "images"}]})[0]["unit"] == "image")
    check("fal: a unit not known here is an error", raises(feed.parse_fal, {"prices": [{**fal, "unit": "megapixels"}]}))
    return rows + pics


def history() -> None:
    row = feed._row("fal", "m", "image", "image", 1, 0.06, "s")
    old = {**row, "id": 7, "valid_from": "2026-01-01"}
    have = feed.current([old, {**row, "id": 6, "price_usd": 0.05, "valid_from": "2025-01-01"}])
    check("of two rows the later one is in force", have[feed.key_of(row)]["id"] == 7)
    write, changed = feed.compare(have, [row], "now")
    check("the same price is only marked as checked", write[0].get("id") == 7 and "price_usd" not in write[0] and not changed, write)
    write, changed = feed.compare(have, [{**row, "price_usd": 0.07}], "now")
    check("a changed price is a new row", "id" not in write[0] and write[0]["valid_from"] == "now" and len(changed) == 1, write)


def booking(prices: list[dict]) -> None:
    row = costs.book("anthropic", "claude-sonnet-4-6", {"token_in": 1000}, kind="text")
    check("without prices.json the written-down price counts", row["cost_usd"] == 0.003, row)
    pricing.snapshot_path().write_text(json.dumps({"usd_eur": 0.9, "rate_date": "d", "prices": prices}))

    with costs.context(origin="flow", run_id="r1", step_id="pic", op="image.generate"):
        row = costs.book("google", "gemini-3-pro-image-preview", {"image": 2}, kind="image", condition="2K")
    check("a preview name finds its price, per size", row["cost_usd"] == 0.268, row)
    check("euros at the rate of the moment", (row["usd_eur"], row["cost_eur"]) == (0.9, 0.2412), row)
    check("run, step and vocabulary are on it", (row["origin"], row["run_id"], row["step_id"], row["op"]) == ("flow", "r1", "pic", "image.generate"))
    row = costs.book("google", "gemini-2.5-flash-image", {"image": 1}, kind="image", condition="2K")
    check("a model with one price has it for every size", row["cost_usd"] == 0.039, row)
    check("outside the block nothing of it is left", row["run_id"] == "" and row["origin"] == "other", row)

    row = costs.book("anthropic", "claude-sonnet-5-6", {"token_in": 100, "token_cache_read": 1_000_000, "token_out": 10}, kind="text")
    check("cache reads at the model's own price", row["cost_usd"] == 0.1003, row)
    check("one call is one row, its parts inside", [i["unit"] for i in row["items"]] == ["token_in", "token_cache_read", "token_out"])
    row = costs.book("anthropic", "claude-haiku-5-5", {"token_in": 200_000}, kind="text")
    check("a long prompt pays the higher step", row["cost_usd"] == 0.1, row)
    row = costs.book("anthropic", "claude-new-9", {"token_in": 5}, kind="text")
    check("no price: a row without an amount, not zero", row["cost_usd"] is None and row["status"] == "unknown", row)
    check("nothing used, nothing booked", costs.book("fal", "x", {"image": 0}, kind="image") is None)
    check("a booking that cannot be made raises nothing", costs.book("x", "y", {"image": object()}, kind="image") is None)
    row = costs.book("anthropic", "claude-sonnet-5-6", {"token_in": 5}, kind="text", failed=True, partial=True)
    check("failed and partial are said", row["failed"] and row["status"] == "partial")

    lines = [json.loads(ln) for f in HOME.glob("bookings-*.jsonl") for ln in f.read_text().splitlines()]
    check("every booking is in the file and in the outbox", len(lines) == costs.waiting() == 7, (len(lines), costs.waiting()))


async def sending() -> None:
    table: list[dict] = []
    down = True

    class DbError(RuntimeError):
        pass

    async def query(_, filter=None, **kw):
        if down:
            raise OSError("no database")
        return [r for r in table if r["booking_id"] == filter["booking_id"]]

    async def insert(_, row):
        if row["model"] == "claude-new-9":
            raise DbError("refused")
        table.append(row)

    real = sys.modules.get("mora02_core.db")
    fake = types.ModuleType("mora02_core.db")
    fake.api = types.SimpleNamespace(DbError=DbError, query=query, insert=insert)
    sys.modules["mora02_core.db"] = fake
    try:
        await costs._send_quietly()
        check("Baserow down: everything waits", costs.waiting() == 7)
        down = False
        first = json.loads(sorted((HOME / "outbox").glob("*.json"), key=lambda p: p.stat().st_mtime)[0].read_text())
        table.append(first)   # it got through last time, only the answer was lost
        await costs.send()
        check("back again: all go, none twice", len(table) == 6 == len({r["booking_id"] for r in table}), len(table))
        check("what is refused stays and stops nobody", costs.waiting() == 1, costs.waiting())
        check("an amount goes as plain decimals", all("e" not in str(r["cost_usd"]) for r in table[1:]), table)
    finally:
        sys.modules.pop("mora02_core.db")
        if real:
            sys.modules["mora02_core.db"] = real


async def reading_while_booking() -> None:
    """Baserow counts first and fetches that many then: a row may arrive in between."""
    table = [{"booking_id": str(i), "time": f"2026-12-25T1{i}:00:00Z", "cost_usd": "0.10000000"} for i in range(4)]

    async def query(_, filter=None, order_by="", **kw):
        counted = len(table) - 1   # the newest came after the count
        return sorted(table, key=lambda r: r["time"], reverse=order_by.startswith("-"))[:counted]

    real = sys.modules.get("mora02_core.db")
    fake = types.ModuleType("mora02_core.db")
    fake.api = types.SimpleNamespace(query=query)
    sys.modules["mora02_core.db"] = fake
    try:
        got = [r["booking_id"] for r in await costs.rows()]
        check("a booking arriving meanwhile hides no older one, newest first", got == ["2", "1", "0"], got)
    finally:
        sys.modules.pop("mora02_core.db")
        if real:
            sys.modules["mora02_core.db"] = real


def sums() -> None:
    rows = [{"provider": "google", "kind": "image", "cost_usd": 0.3, "cost_eur": 0.27, "status": "calculated"},
            {"provider": "fal", "kind": "image", "cost_usd": 0.5, "cost_eur": 0.45, "status": "partial"},
            {"provider": "fal", "kind": "video", "cost_usd": None, "cost_eur": None, "status": "unknown"}]
    check("a sum says how much of it is open", costs.total(rows) == {"calls": 3, "usd": 0.8, "eur": 0.72, "open": 2}, costs.total(rows))
    check("grouped by any field", [(g["kind"], g["calls"]) for g in costs.grouped(rows, "kind")] == [("image", 2), ("video", 1)])


async def broken_off() -> None:
    """STOP in the chat: what was used until then is booked, on the chat it was."""
    from types import SimpleNamespace as NS

    class Stream:
        request_id = "req_1"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def __aiter__(self):
            yield NS(type="message_start", message=NS(usage=NS(input_tokens=1000, output_tokens=1)))
            yield NS(type="content_block_delta", delta=NS(text="one"))
            yield NS(type="content_block_delta", delta=NS(text="two"))

    stub = types.ModuleType("anthropic")
    stub.AsyncAnthropic = lambda **kw: NS(messages=NS(stream=lambda **kw: Stream()))
    sys.modules["anthropic"] = stub
    os.environ["ANTHROPIC_API_KEY"] = "test"
    from mora02_core.llm.claude_api import stream_claude

    with costs.context(origin="chat", session_id="abcd1234"):
        answer = stream_claude([{"role": "user", "content": "hi"}], "s", "sonnet")
        await answer.__anext__()
    await answer.aclose()
    row = json.loads(sorted(HOME.glob("bookings-*.jsonl"))[-1].read_text().splitlines()[-1])
    check("STOP: booked as the least it cost", (row["status"], row["cost_usd"], row["failed"]) == ("partial", 0.002, False), row)
    check("STOP: on the right chat", (row["session_id"], row["origin"], row["request_id"]) == ("abcd1234", "chat", "req_1"), row)


prices = sources()
history()
booking(prices)
asyncio.run(sending())
asyncio.run(reading_while_booking())
sums()
asyncio.run(broken_off())
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
