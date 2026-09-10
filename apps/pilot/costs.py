"""The cost ledger: the monthly bot_costs row, the one function that
writes it, the two bookers (LLM tokens, generated images) and the route
the dashboard reads.

Split out of app.py in September 2026 (ADR-031). ADR-031 planned the
ledger writer for runtime.py; it sits here instead so the ledger has one
owner and the read-modify-write lock lives next to the only callers.
"""

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter

from config import MODELS
from mora02_core.db import api as db_api
from runtime import log

router = APIRouter()


# One process, so a lock is enough: two answers finishing together both read
# old_total and the second PATCH silently dropped the first (review 5, B2).
_cost_lock = asyncio.Lock()
LEDGER_FIELDS = ("cost_qwen", "cost_haiku", "cost_sonnet", "cost_opus", "cost_nanban")


async def _ledger_bump(increments: dict[str, float], tokens_in: int = 0, tokens_out: int = 0) -> None:
    """Add to this month's row of bot_costs, creating the row if the month is new.

    The one place that writes the ledger. Four raw-httpx copies of this
    read-modify-write lived in app.py before (review 5, breadth); the CRUD
    facade in mora02_core.db.api is what they were meant to use.
    """
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    rows = await db_api.query("bot_costs", filter={"month": month}, size=1)
    row = rows[0] if rows else {}
    data: dict[str, str] = {}
    added = 0.0
    for field, inc in increments.items():
        data[field] = str(round(float(row.get(field) or 0) + inc, 4))
        added += inc
    data["cost_total"] = str(round(float(row.get("cost_total") or 0) + added, 4))
    if tokens_in or tokens_out:
        # Baserow returns number fields as text with decimals ("953.0000")
        data["tokens_in"] = str(int(float(row.get("tokens_in") or 0)) + tokens_in)
        data["tokens_out"] = str(int(float(row.get("tokens_out") or 0)) + tokens_out)
    if row:
        await db_api.update("bot_costs", row["id"], data)
    else:
        data["month"] = month
        data["sessions_total"] = "0"
        for field in LEDGER_FIELDS:
            data.setdefault(field, "0")
        await db_api.insert("bot_costs", data)


async def persist_cost_to_baserow(model_key: str, tokens_in: int, tokens_out: int):
    """Increment monthly costs in bot_costs after every paid API call."""
    m = MODELS.get(model_key)
    if not m or m.get("type") == "openai_compatible" or (tokens_in == 0 and tokens_out == 0):
        return
    cost = (tokens_in / 1_000_000) * m["cost_input_per_1m"] + (tokens_out / 1_000_000) * m["cost_output_per_1m"]
    if cost == 0:
        return
    async with _cost_lock:
        try:
            await _ledger_bump({f"cost_{model_key}": cost}, tokens_in, tokens_out)
        except Exception as e:
            log.warning(f"[persist_cost] {model_key}: {e}")


async def persist_image_cost_to_baserow(flow_key: str, image_count: int):
    """Increment monthly image generation costs in bot_costs."""
    from comfyui_client import load_registry
    flow_config = load_registry()["flows"].get(flow_key, {})
    cost_per_image = flow_config.get("cost_per_image", 0)
    if cost_per_image == 0 or image_count == 0:
        return
    cost = cost_per_image * image_count
    async with _cost_lock:
        try:
            await _ledger_bump({"cost_nanban": cost})
            log.info(f"[persist_image_cost] {flow_key}: {image_count} images, ${cost:.4f}")
        except Exception as e:
            log.warning(f"[persist_image_cost] {flow_key}: {e}")


@router.get("/costs/monthly")
async def monthly_costs():
    """Return current month costs per model from the bot_costs ledger."""
    current_month = datetime.now(timezone.utc).strftime("%Y-%m")
    costs = {k[5:]: 0.0 for k in LEDGER_FIELDS}
    try:
        for row in await db_api.query("bot_costs", filter={"month": current_month}, size=1):
            for k in costs:
                costs[k] += float(row.get(f"cost_{k}") or 0)
    except Exception as e:
        log.warning(f"[costs] ledger unreadable: {e}")
    total = round(sum(costs.values()), 4)
    return {
        "month": current_month,
        "qwen": round(costs["qwen"], 4),
        "haiku": round(costs["haiku"], 4),
        "sonnet": round(costs["sonnet"], 4),
        "opus": round(costs["opus"], 4),
        "nanban": round(costs["nanban"], 4),
        "total": total,
    }
