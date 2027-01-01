#!/usr/bin/env python3
"""The poet's two tools, offline: the brief it is steered by, and what reaches the page.

    PYTHONPATH=lib/mora02_core/src:apps/script-runner/app python3 tests/agents/test_poem_tools.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))
sys.path.insert(0, str(REPO / "apps" / "script-runner" / "app"))
TMP = Path(tempfile.mkdtemp(prefix="poem-tools-"))
os.environ["POETRY_DIR"] = str(TMP / "public")
os.environ["POETRY_BRIEF"] = str(TMP / "private" / "brief.json")

import mcp_tools as M  # noqa: E402

FAILED = 0


def check(what: str, ok: bool, more: object = "") -> None:
    global FAILED
    FAILED += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + what + ("" if ok else f"  -> {more}"))


def call(name: str, args: dict) -> dict:
    return asyncio.run(M._call(name, args))


out = call("poem_brief", {})
check("reading changes nothing", out["brief"] == {} and "titles" not in json.dumps(out) and "changed" not in out and not (TMP / "private").exists(), out)
out = call("poem_brief", {"topic": "HTML", "form": "A List", "only_today": True})
check("a wish for today is kept", out["changed"] == ["form", "topic"] and out["brief"] == {"topic": "HTML", "form": "A List", "only_today": ["form", "topic"]}, out)
check("wrong types do not raise", "brief" in call("poem_brief", {"topic": 4, "style": ["a"]}))

poem = "Open, never closed,\na div waits in the dark page\nfor its other half"
out = call("poem_publish", {"title": "Tags", "poem": poem})
check("a poem is published as it is", out.get("published") is True and out["lines"] == 3, out)
kept = json.loads((TMP / "public" / f"{out['name']}.json").read_text())
check("only title and stanzas are public", set(kept) == {"title", "stanzas"} and "HTML" not in json.dumps(kept), kept)
out = call("poem_publish", {"title": "tags", "poem": poem})
check("the same title again, and none at all", out["published"] and call("poem_publish", {"poem": "I"})["published"], out)
import agents  # noqa: E402

agents._manifest = lambda a: {"model": {"poet": "llama-local/current", "cloud": "anthropic/claude-x"}.get(a, "")}


async def loaded():
    return "Qwen3-8B"
agents._loaded_weights = loaded
seen = []
for who in ("poet", "cloud", ""):
    M._AGENT = who
    name = call("poem_publish", {"title": "By", "poem": "I"})["name"]
    seen.append(json.loads((TMP / "public" / f"{name}.json").read_text()).get("by"))
check("a poem knows the model that wrote it", seen == ["Qwen3-8B", "claude-x", None], seen)
out = call("poem_publish", {"title": "Go", "poem": "one\nsee evil.com now\nthree"})
check("an address never reaches a code", out["published"] is False and len(list((TMP / "public").glob("2*.json"))) == 6, out)
check("missing fields are an error, not a crash", "error" in call("poem_publish", {"title": 3}))
print("\nall poem tool checks passed" if not FAILED else f"\n{FAILED} failed")
sys.exit(1 if FAILED else 0)
