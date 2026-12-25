"""Money, in one place and in euros.

Upstream prices are quoted in US dollars - Anthropic per million tokens, the
image services per call - and the run log records ``cost_usd`` because that is
what the APIs report. Everything a human reads should be in euros, so the
conversion happens here rather than in every renderer, and it carries the date
of the rate it used.

A converted number that hides its rate pretends to a precision it does not have.
So the rate is named, dated, and overridable::

    MORA02_USD_EUR=0.87   # e.g. from your accountant's monthly rate

Prices and the rate are fetched daily (mora02_core.price_feed) and lie in one file,
``prices.json``, that every service reads: the table api_prices as it stood then
(ADR-034). The figures written down below are only the net under it, for a service
that finds no such file.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

DEFAULT_DIR = "/data/costs"

# ECB reference rate, fetched 2026-08-29 for the quote of the previous banking day.
_DEFAULT_USD_EUR = 0.85889
RATE_DATE = "2026-08-28"


# What a model costs is asked in two places -- the Pilot's own cost tracking
# and the agent envelope -- and each used to carry its own table. They
# disagreed: the same model was priced at 5.00/25.00 in one and 15.00/75.00 in
# the other, a factor of three, so the answer depended on which file the reader
# opened (review 2, section E). The registry in llm.models is the table; this
# reads it by the API model name, which is what a turn reports back.
#
# Cache reads bill at a share of the input rate. Measured on a research turn:
# the last call reported ONE input token and 3031 output, everything else read
# from cache -- pricing input alone reports a cost about an order of magnitude
# too low, which is the kind of wrong number that gets believed because it is
# pleasant.
CACHE_READ_SHARE = 0.10


# (input, output) US dollars per million tokens, by the API model name -- the
# name a turn reports back, not the short key the dropdown uses. This is the net
# under prices.json. A model in neither reports no cost rather than a guessed one:
# a plausible number nobody checked is worse than none.
#
# Checked against platform.claude.com/docs/en/about-claude/pricing on 2026-12-25.
# Until then Opus 4.6 stood here at 15/75 and Haiku 4.5 at 0.80/4, so amounts
# booked before that date are three times too high for Opus and a fifth too low
# for Haiku.
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-sonnet-4-5-20250929": (3.00, 15.00),   # retired 2026-11-30, kept to price old sessions
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-opus-4-6": (5.00, 25.00),
}


def snapshot_path() -> Path:
    return Path(os.environ.get("MORA02_COSTS_DIR", DEFAULT_DIR)) / "prices.json"


_snapshot: dict = {"stamp": None, "data": {}}


def snapshot() -> dict:
    """The prices of the last fetch: {fetched_at, usd_eur, rate_date, prices: [...]}. {} if none."""
    path = snapshot_path()
    try:
        stamp = (str(path), path.stat().st_mtime_ns)
        if stamp != _snapshot["stamp"]:
            _snapshot.update(stamp=stamp, data=json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        _snapshot.update(stamp=None, data={})
    return _snapshot["data"]


def canonical(model: str | None) -> str:
    """One name per model: no provider in front, no date and no "preview" behind."""
    name = str(model or "").strip().lower()
    if name.startswith("anthropic/"):
        name = name.split("/", 1)[1]
    return re.sub(r"(-\d{8}|-preview)$", "", name)


def _applies(condition: str, prompt_tokens: int | None) -> bool:
    """Whether a price step that goes by the length of the prompt covers this one."""
    m = re.fullmatch(r"prompt(<=|>)(\d+)", condition)
    if not m:
        return False
    return (int(prompt_tokens or 0) <= int(m[2])) == (m[1] == "<=")


def price_of(model: str | None, unit: str, *, condition: str = "",
             prompt_tokens: int | None = None) -> dict | None:
    """{price_usd, per} for one unit of a model right now, or None if nobody knows it.

    A price for the asked condition comes before one that applies always.
    """
    name = canonical(model)
    found = [p for p in snapshot().get("prices", []) if canonical(p["model"]) == name and p["unit"] == unit]
    for fits in (lambda c: bool(condition) and c.lower() == condition.lower(),
                 lambda c: _applies(c, prompt_tokens),
                 lambda c: not c):
        for p in found:
            if fits(p.get("condition") or ""):
                return {"price_usd": float(p["price_usd"]), "per": float(p["per"])}
    written = {canonical(k): v for k, v in PRICES.items()}.get(name)
    if written and unit in ("token_in", "token_out", "token_cache_read", "token_cache_write"):
        share = {"token_in": 1, "token_cache_read": CACHE_READ_SHARE, "token_cache_write": 1.25}
        return {"price_usd": written[1] if unit == "token_out" else written[0] * share[unit], "per": 1e6}
    return None


def rate_for(model_name: str | None) -> tuple[float, float] | None:
    """(input, output) US dollars per million tokens, or None if unknown.

    None rather than a guess: a model nobody priced reports no cost, which is
    honest, where a plausible number is not.
    """
    into, out = price_of(model_name, "token_in"), price_of(model_name, "token_out")
    if into is None or out is None:
        return None
    return into["price_usd"] * 1e6 / into["per"], out["price_usd"] * 1e6 / out["per"]


def usd_last_call(model_name: str | None, *, tokens_in: int | None,
                  tokens_out: int | None = 0, tokens_cache_read: int | None = 0
                  ) -> float | None:
    """What one model call cost in US dollars, or None if it cannot be priced."""
    rate = rate_for(model_name)
    if rate is None or tokens_in is None:
        return None
    cached = price_of(model_name, "token_cache_read")
    return ((tokens_in / 1e6) * rate[0]
            + ((tokens_cache_read or 0) / cached["per"] * cached["price_usd"] if cached else 0)
            + ((tokens_out or 0) / 1e6) * rate[1])


def usd_eur() -> float:
    """The rate in force: the environment's if set, else the fetched one, else the dated default."""
    for raw in (os.environ.get("MORA02_USD_EUR"), snapshot().get("usd_eur")):
        try:
            if raw and float(raw) > 0:
                return float(raw)
        except (TypeError, ValueError):
            pass
    return _DEFAULT_USD_EUR


def rate_date() -> str:
    return snapshot().get("rate_date") or RATE_DATE


def to_eur(usd: float | int | None) -> float | None:
    """Convert a dollar figure to euros. None stays None - no money is not zero money."""
    if usd is None:
        return None
    return round(float(usd) * usd_eur(), 6)


def eur_str(usd: float | int | None, *, places: int = 2) -> str:
    """A euro figure for display, or an em dash when there is nothing to show."""
    value = to_eur(usd)
    if value is None:
        return "—"
    # Small amounts would round to 0,00 € and read as free, which they are not.
    if 0 < value < 0.01:
        return "<0,01 €"
    return f"{value:.{places}f} €".replace(".", ",")


def rate_note() -> str:
    """One line naming the rate behind every converted figure."""
    return f"USD→EUR {usd_eur():.5f} (as of {rate_date()})"
