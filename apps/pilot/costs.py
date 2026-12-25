"""What the APIs cost, for the pages that show it.

Read from the ledger (mora02_core.costs, ADR-034), where every paid call is a row
of its own. Nothing is booked here: a call books itself where it is made. The old
monthly sums in bot_costs stay as they are and are not counted in.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter

from config import MODELS
from mora02_core import costs, pricing
from runtime import log

router = APIRouter()


def _month_start() -> datetime:
    return datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@router.get("/costs/monthly")
async def monthly_costs():
    """This month's dollars per model of the switch, and what pictures cost."""
    start = _month_start()
    try:
        rows = await costs.rows(start)
    except Exception as e:  # noqa: BLE001 - the page says 0 and the log says why
        log.warning(f"[costs] ledger unreadable: {e}")
        rows = []
    key_of = {pricing.canonical(m["name"]): key for key, m in MODELS.items()}
    out = {key: 0.0 for key in MODELS} | {"nanban": 0.0}
    for row in rows:
        key = "nanban" if row["provider"] == "google" else key_of.get(pricing.canonical(row["model"]))
        if key:
            out[key] = round(out[key] + (row["cost_usd"] or 0), 4)
    return {"month": start.strftime("%Y-%m"), **out, "total": round(costs.total(rows)["usd"], 4)}


async def cost_summary() -> str:
    """The text behind /ctx costs."""
    now = datetime.now(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = await costs.rows()

    def table(title: str, some: list[dict]) -> str:
        said = costs.total(some)
        text = f"### {title}\n{said['calls']} paid calls \u00b7 **{said['eur']:.4f} \u20ac** (${said['usd']:.4f})\n"
        for g in costs.grouped(some, "provider", "model"):
            text += f"  - {g['provider']} {g['model']}: {g['eur']:.4f} \u20ac in {g['calls']} calls\n"
        if said["open"]:
            text += f"  - {said['open']} calls cost more than is known here\n"
        return text + "\n"

    def since(start: datetime) -> list[dict]:
        return [r for r in rows if datetime.fromisoformat(r["time"].replace("Z", "+00:00")) >= start]

    return ("## API Costs\n\n" + table(f"This week (since {monday:%Y-%m-%d})", since(monday))
            + table(f"This month ({now:%Y-%m})", since(_month_start())) + table("Since the ledger began", rows))
