#!/usr/bin/env python3
"""Does each Claude model get a request it accepts?

Sonnet 5.6 refuses a temperature and thinks before every answer, out of the same
max_tokens. A renamed model with the old request around it fails in the chat and
cuts small answers off, so what is sent is pinned here per model.

Offline and free: the SDK is a stub that records the request.

Usage:
    PYTHONPATH=lib/mora02_core/src python3 tests/script-runner/test_claude_request.py
"""

import asyncio
import os
import sys
import tempfile
import types
from types import SimpleNamespace as NS

os.environ["ANTHROPIC_API_KEY"] = "test"
# the calls book themselves: into a folder of their own, never into the real ledger
os.environ.update(MORA02_COSTS_DIR=tempfile.mkdtemp(prefix="costs-"), MORA02_COSTS_SEND="0")
sent: dict = {}
answer = {"text": "ok", "stop": "end_turn"}


class _Stream:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def __aiter__(self):
        yield NS(type="message_start", message=NS(usage=NS(input_tokens=20)))
        if answer["text"]:
            yield NS(type="content_block_delta", delta=NS(text=answer["text"]))
        yield NS(type="message_delta", delta=NS(stop_reason=answer["stop"]), usage=NS(output_tokens=9))


class _Messages:
    def stream(self, **kw):
        sent.clear()
        sent.update(kw)
        return _Stream()

    async def create(self, **kw):
        sent.clear()
        sent.update(kw)
        return NS(content=[NS(type="thinking"), NS(type="text", text="ok")], stop_reason="end_turn",
                  usage=NS(input_tokens=20, output_tokens=9, cache_read_input_tokens=0))


stub = types.ModuleType("anthropic")
stub.AsyncAnthropic = lambda **kw: NS(messages=_Messages())
sys.modules["anthropic"] = stub

from mora02_core import pricing  # noqa: E402
from mora02_core.llm.claude_api import complete_claude_usage, stream_claude  # noqa: E402
from mora02_core.llm.models import MODELS  # noqa: E402

ASK = [{"role": "user", "content": "hi"}]
passed = failed = 0


def check(name: str, ok: bool, detail="") -> None:
    global passed, failed
    passed, failed = passed + ok, failed + (not ok)
    print(f"[{'  ok  ' if ok else ' FAIL '}] {name}{'' if ok else f': {detail}'}")


async def chat(model: str, **kw) -> list:
    return [c async for c in stream_claude(ASK, "s", model, **kw)]


async def main() -> None:
    for key, model in MODELS.items():
        if model["type"] == "anthropic":
            check(f"{key} has a price", pricing.rate_for(model["name"]) is not None, model["name"])

    await chat("sonnet", temperature=0.7, max_tokens=4096)
    check("sonnet in the chat: no temperature", "temperature" not in sent, sent)
    check("sonnet in the chat: lowest effort", sent.get("output_config") == {"effort": "low"}, sent)
    check("sonnet in the chat: room to think on top", sent["max_tokens"] == 8192, sent["max_tokens"])

    await chat("haiku", temperature=0.3, max_tokens=4096)
    check("haiku keeps temperature and limit", (sent.get("temperature"), sent["max_tokens"]) == (0.3, 4096), sent)
    check("haiku gets no effort, it has none", "output_config" not in sent, sent)

    text, usage = await complete_claude_usage(ASK, "s", model_key="sonnet", max_tokens=1024)
    check("a step with a small limit gets room too", sent["max_tokens"] == 5120, sent["max_tokens"])
    check("the thinking block is not part of the answer", text == "ok", text)
    check("a sonnet call is priced", usage["cost_usd"] == 0.00013, usage)
    await complete_claude_usage(ASK, "s", model_key="sonnet", max_tokens=20000)
    check("a step stays under what the SDK allows without streaming", sent["max_tokens"] == 21000, sent["max_tokens"])

    answer.update(text="", stop="refusal")
    said = await chat("sonnet")
    check("an answer without a word is an error, with its reason",
          said[0]["type"] == "error" and "refusal" in said[0]["error"], said)
    check("and its tokens are still reported", said[-1].get("usage", {}).get("output_tokens") == 9, said)


asyncio.run(main())
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
