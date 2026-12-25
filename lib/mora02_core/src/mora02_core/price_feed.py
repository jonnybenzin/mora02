"""The daily fetch of what the paid APIs cost (ADR-034).

``refresh()`` reads the providers' own price pages, writes what changed as new rows
into the table api_prices and leaves the prices of the day in ``prices.json``, where
mora02_core.pricing finds them.

    Anthropic   the price page as Markdown, checked against OpenRouter's model list
    Google      the price page as Markdown, picture models only
    fal.ai      its price API, where a FAL_KEY is set
    euro        the daily reference rate of the European Central Bank

A changed price is a new row, the old one stays. What cannot be read, or what two
sources disagree about, keeps the last price that was confirmed, and is reported:
a page rebuilt by its owner must not turn into a wrong price. Rows typed in by hand
(source "manual") count like any other until a source knows the same price better.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

import httpx

from mora02_core import costs, pricing
from mora02_core._common import get_logger

log = get_logger("mora02_core.price_feed")

TABLE = "api_prices"
ANTHROPIC = "https://platform.claude.com/docs/en/about-claude/pricing.md"
OPENROUTER = "https://openrouter.ai/api/v1/models"
GOOGLE = "https://ai.google.dev/gemini-api/docs/pricing.md.txt"
FAL = "https://api.fal.ai/v1/models/pricing"
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
MILLION = 1_000_000

# What no source here knows as long as there is no FAL_KEY. From fal's model page.
BY_HAND = [
    {"provider": "fal", "model": "fal-ai/flux-pro/v1.1-ultra", "kind": "image", "unit": "image",
     "per": 1, "condition": "", "price_usd": 0.06, "source": "manual", "note": ""},
]


def _row(provider, model, kind, unit, per, price, source, condition="", note="") -> dict:
    return {"provider": provider, "model": model, "kind": kind, "unit": unit, "per": per,
            "condition": condition, "price_usd": float(price), "source": source, "note": note}


def key_of(row: dict) -> tuple:
    return row["provider"], row["model"], row["unit"], row.get("condition") or ""


# ── reading the sources ──────────────────────────────────────────────────────

def parse_anthropic(page: str) -> list[dict]:
    """The rows of the table "Model pricing". Raises ValueError if it looks different."""
    units = {"Base input tokens": "token_in", "5m cache writes": "token_cache_write",
             "Cache hits and refreshes": "token_cache_read", "Output tokens": "token_out"}
    lines = iter(page.splitlines())
    head = next((ln for ln in lines if ln.startswith("| Model |") and "Base input tokens" in ln), None)
    if head is None:
        raise ValueError("no table of model prices")
    names = [c.strip() for c in head.strip("|").split("|")]
    if missing := set(units) - set(names):
        raise ValueError(f"columns gone: {', '.join(sorted(missing))}")
    out = []
    for line in lines:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        m = re.match(r"Claude ([A-Z][a-z]+) (\d+(?:\.\d+)?)", cells[0])
        if not m:
            continue
        model = f"claude-{m[1].lower()}-{m[2].replace('.', '-')}"
        condition = ""
        if step := re.search(r"for prompts (up to|over) ([\d,]+) tokens", cells[0]):
            condition = f"prompt{'<=' if step[1] == 'up to' else '>'}{step[2].replace(',', '')}"
        for name, cell in zip(names, cells):
            if name in units:
                price = re.match(r"\$([\d.]+) / MTok", cell)
                if not price:
                    raise ValueError(f"{model}, {name}: {cell!r} is not a price")
                out.append(_row("anthropic", model, "text", units[name], MILLION, price[1], ANTHROPIC, condition,
                                "retired" if "retired" in cells[0] else ""))
    if not out:
        raise ValueError("the table of model prices is empty")
    return out


def parse_openrouter(models: list[dict]) -> dict[tuple[str, str], float]:
    """{(model, unit): dollars per million} for Anthropic's models."""
    fields = {"prompt": "token_in", "completion": "token_out", "input_cache_read": "token_cache_read",
              "input_cache_write": "token_cache_write"}
    out = {}
    for m in models:
        name = m["id"]
        if name.startswith("anthropic/claude-") and ":" not in name:
            for field, unit in fields.items():
                if m["pricing"].get(field):
                    out[name.split("/")[1].replace(".", "-"), unit] = round(float(m["pricing"][field]) * MILLION, 6)
    return out


def parse_google(page: str) -> list[dict]:
    """The price of one picture, per size, of every Gemini picture model."""
    out = []
    for section in re.split(r"^## ", page, flags=re.M)[1:]:
        model = re.search(r"^\*\[`([a-z0-9.-]+)`\]", section, flags=re.M)
        # the first table is the standard tier; batch and the others follow
        cell = re.search(r"Output price\s*</t[dh]>(.*?)</tr>", section, flags=re.S)
        if not model or not cell:
            continue
        for price, sizes in re.findall(r"\$([\d.]+) per ((?:\d+K/?)+) image", cell[1]):
            for size in sizes.split("/"):
                out.append(_row("google", model[1], "image", "image", 1, price, GOOGLE, size))
        if one := re.search(r"\$([\d.]+) per image", cell[1]):
            out.append(_row("google", model[1], "image", "image", 1, one[1], GOOGLE))
    if not out:
        raise ValueError("no picture prices")
    return out


def parse_fal(answer: dict) -> list[dict]:
    units = {"image": "image", "images": "image", "second": "second", "seconds": "second"}
    out = []
    for p in answer["prices"]:
        if p.get("currency", "USD") != "USD" or p["unit"].lower() not in units:
            raise ValueError(f"{p['endpoint_id']}: charged per {p['unit']} in {p.get('currency')}, not known here")
        unit = units[p["unit"].lower()]
        out.append(_row("fal", p["endpoint_id"], "video" if unit == "second" else "image", unit, 1, p["unit_price"], FAL))
    return out


def parse_ecb(xml: str) -> tuple[float, str]:
    """(euros for one dollar, day of the rate)."""
    day = re.search(r"time=['\"](\d{4}-\d\d-\d\d)['\"]", xml)
    rate = re.search(r"currency=['\"]USD['\"] rate=['\"]([\d.]+)['\"]", xml)
    if not day or not rate:
        raise ValueError("no dollar rate")
    return round(1 / float(rate[1]), 6), day[1]


# ── what this house uses ─────────────────────────────────────────────────────

def models_in_use() -> set[tuple[str, str]]:
    """(provider, canonical name) of every paid model something here can call."""
    from mora02_core.agents import store
    from mora02_core.comfyui.registry import load_registry
    from mora02_core.llm.models import MODELS

    used = {("anthropic", pricing.canonical(m["name"])) for m in MODELS.values() if m["type"] == "anthropic"}
    for flow in load_registry()["flows"].values():
        if api := flow.get("api"):
            used.add((api["provider"], pricing.canonical(api["model"])))
    try:
        for folder in store.iter_instances():
            model = str(store.load_manifest(folder.name).get("model") or "")
            if model.startswith("anthropic/"):
                used.add(("anthropic", pricing.canonical(model)))
    except Exception as e:  # noqa: BLE001 - agents live only where their folder is mounted
        log.info("agents not looked at: %s", e)
    return used


# ── the refresh ──────────────────────────────────────────────────────────────

async def _get(client: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    resp = await client.get(url, **kw)
    resp.raise_for_status()
    return resp


async def fetch(used: set[tuple[str, str]]) -> tuple[list[dict], tuple[float, str] | None, list[str]]:
    """(price rows, euro rate, what went wrong). A source that fails leaves the others alone."""
    found: list[dict] = []
    rate, problems = None, []
    async with httpx.AsyncClient(timeout=40.0, follow_redirects=True) as client:
        try:
            rows = parse_anthropic((await _get(client, ANTHROPIC)).text)
            other = parse_openrouter((await _get(client, OPENROUTER)).json()["data"])
            for row in rows:
                second = other.get((row["model"], row["unit"]))
                # OpenRouter gives a stepped price for its first step only
                if second is not None and ">" not in row["condition"] and abs(second - row["price_usd"]) > 1e-6:
                    if ("anthropic", row["model"]) in used:
                        problems.append(f"{row['model']} {row['unit']}: Anthropic says ${row['price_usd']:g}, "
                                        f"OpenRouter ${second:g} per million. Kept the last confirmed price.")
                    continue
                found.append(row)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            problems.append(f"Claude prices not read: {e}")
        try:
            found += parse_google((await _get(client, GOOGLE)).text)
        except (httpx.HTTPError, ValueError) as e:
            problems.append(f"Google prices not read: {e}")
        fal_models = sorted(m for provider, m in used if provider == "fal")
        if os.environ.get("FAL_KEY") and fal_models:
            try:
                found += parse_fal((await _get(client, FAL, params={"endpoint_id": ",".join(fal_models)},
                                               headers={"Authorization": f"Key {os.environ['FAL_KEY']}"})).json())
            except (httpx.HTTPError, ValueError, KeyError) as e:
                problems.append(f"fal.ai prices not read: {e}")
        try:
            rate = parse_ecb((await _get(client, ECB)).text)
        except (httpx.HTTPError, ValueError) as e:
            problems.append(f"Euro rate not read: {e}")
    return found, rate, problems


def current(rows: list[dict]) -> dict[tuple, dict]:
    """The row in force per price: of several, the one valid since last."""
    out: dict[tuple, dict] = {}
    for row in sorted(rows, key=lambda r: str(r.get("valid_from") or "")):
        out[key_of(row)] = row
    return out


def compare(have: dict[tuple, dict], found: list[dict], now: str) -> tuple[list[dict], list[tuple[dict, dict]]]:
    """(rows to write, [(before, after)] of what changed). An unchanged price is only
    marked as checked."""
    write, changed = [], []
    for row in found:
        old = have.get(key_of(row))
        if old and abs(old["price_usd"] - row["price_usd"]) < 1e-9 and old["per"] == row["per"]:
            write.append({"id": old["id"], "checked_at": now, "source": row["source"], "note": row["note"]})
            continue
        new = {**row, "price_id": " ".join(str(p) for p in key_of(row) if p), "valid_from": now, "checked_at": now}
        write.append(new)
        if old:
            changed.append((old, new))
    return write, changed


def _read(raw: dict) -> dict:
    row = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in raw.items()}
    return {**row, "per": float(row["per"] or 1), "price_usd": float(row["price_usd"] or 0),
            "condition": row.get("condition") or "", "note": row.get("note") or ""}


async def refresh() -> dict:
    """Fetch, write down what changed, leave prices.json. Returns what a person should know."""
    from mora02_core.db import api as db

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    used = models_in_use()
    found, rate, problems = await fetch(used)

    def usable(raw: dict) -> bool:   # a row begun by hand in Baserow may still be empty
        return all(raw.get(f) for f in ("provider", "model", "unit", "price_usd"))

    have = current([_read(r) for r in await db.query(TABLE, size=200, all_pages=True) if usable(r)])
    found += [r for r in BY_HAND if key_of(r) not in have and key_of(r) not in {key_of(f) for f in found}]
    write, changed = compare(have, found, now)
    await db.write_many(TABLE, [
        {**r, "price_usd": f"{r['price_usd']:.8f}"} if "price_usd" in r else r for r in write])

    after = {**have, **{key_of(r): r for r in write if "price_usd" in r}}
    priced = {(r["provider"], pricing.canonical(r["model"])) for r in after.values()}
    problems += [f"{model} ({provider}) is in use and has no price." for provider, model in sorted(used - priced)]
    retired = {r["model"] for r in found if r["note"] == "retired"}
    problems += [f"{model} is in use and was retired by Anthropic." for _, model in sorted(used) if model in retired]

    before = pricing.snapshot()
    euro, day = rate or (before.get("usd_eur"), before.get("rate_date"))
    snapshot = {
        "fetched_at": now, "usd_eur": euro, "rate_date": day,
        "prices": [{k: r.get(k) for k in ("provider", "model", "kind", "unit", "per", "condition", "price_usd",
                                          "valid_from", "source")} for r in after.values()],
        "problems": problems,
    }
    path = pricing.snapshot_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    beside = path.with_suffix(".tmp")
    beside.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
    beside.replace(path)   # a reader never finds half a file

    try:
        sent = await costs.send()
    except (httpx.HTTPError, db.DbError, OSError) as e:
        sent = 0
        problems.append(f"Bookings wait in the outbox: {e}")

    said = [f"{old['model']} {old['unit']} {old['condition']}".strip() + f": ${old['price_usd']:g} -> ${new['price_usd']:g}"
            for old, new in changed if (old["provider"], pricing.canonical(old["model"])) in used]
    # the same trouble as yesterday was told yesterday
    news = said + [p for p in problems if p not in before.get("problems", [])]
    return {"fetched_at": now, "prices": len(after), "new": sum("price_usd" in r for r in write), "changed": said,
            "problems": problems, "news": news, "usd_eur": euro, "rate_date": day,
            "bookings_sent": sent, "bookings_waiting": costs.waiting()}
