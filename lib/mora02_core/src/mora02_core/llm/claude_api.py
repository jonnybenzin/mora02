"""Anthropic Claude streaming via the official SDK."""

from typing import AsyncGenerator, Optional

import anthropic

from mora02_core import auth, costs
from mora02_core._common import get_logger
from mora02_core.llm.models import MODELS

_log = get_logger("mora02_core.llm.claude_api")

# Above 21333 the SDK refuses a request that does not stream.
_NON_STREAMING_CEILING = 21000


def _request_options(model_config: dict, max_tokens: int, temperature: Optional[float],
                     *, streaming: bool) -> dict:
    """What a request may carry, by what the MODELS entry says the model takes.

    A model with ``sampling: False`` answers a temperature with an error, so it is
    dropped there. One with ``thinking_room`` thinks before every answer, out of
    the same max_tokens: the room is added on top, so that a caller's limit still
    means the answer and a small one is not used up before the first word.
    """
    room = model_config.get("thinking_room", 0)
    limit = max_tokens + room
    if room and not streaming:
        limit = max(max_tokens, min(limit, _NON_STREAMING_CEILING))
    options: dict = {"max_tokens": limit}
    # Only when it was asked for: a recent SDK no longer accepts the argument at all.
    if temperature is not None and model_config.get("sampling", True):
        options["temperature"] = temperature
    if model_config.get("effort"):
        options["output_config"] = {"effort": model_config["effort"]}
    return options


def _amounts(usage) -> dict:
    """What an answer's usage says was used, in the units of the price table."""
    return {
        "token_in": getattr(usage, "input_tokens", 0) or 0,
        "token_cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
        "token_cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "token_out": getattr(usage, "output_tokens", 0) or 0,
    }


async def stream_claude(
    messages: list[dict],
    system_prompt: str,
    model_key: str = "sonnet",
    image_data: Optional[dict] = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    *,
    user_id: str = "default",
) -> AsyncGenerator[dict, None]:
    """Stream from Anthropic. Supports base64 image attachment on the last user message."""
    _log.debug(
        "stream_claude user=%s model=%s msgs=%d image=%s max_tokens=%d",
        user_id, model_key, len(messages), bool(image_data), max_tokens,
    )
    model_config = MODELS[model_key]
    client = anthropic.AsyncAnthropic(api_key=auth.require("ANTHROPIC_API_KEY"))

    api_messages = []
    for msg in messages:
        if msg["role"] == "assistant":
            api_messages.append(msg)
        elif msg["role"] == "user":
            if image_data and msg == messages[-1]:
                api_messages.append({
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {
                            "type": "base64",
                            "media_type": image_data["media_type"],
                            "data": image_data["data"]}},
                        {"type": "text", "text": msg["content"]},
                    ],
                })
            else:
                api_messages.append(msg)

    used: dict = {}
    said_something = False
    stop = None
    request_id = ""
    # Remembered now: a stream that is broken off ends in the garbage collector,
    # where nobody knows any more whose chat it was.
    who = costs.current_context()

    try:
        async with client.messages.stream(
            model=model_config["name"], system=system_prompt, messages=api_messages,
            **_request_options(model_config, max_tokens, temperature, streaming=True),
        ) as stream:
            request_id = getattr(stream, "request_id", None) or ""
            async for event in stream:
                if event.type == "content_block_delta" and hasattr(event.delta, "text"):
                    said_something = True
                    yield {"type": "text", "content": event.delta.text}
                elif event.type == "message_start":
                    usage = getattr(event.message, "usage", None)
                    if usage:
                        # its output count is a first guess, the end of the stream has the real one
                        used = {**_amounts(usage), "token_out": 0}
                elif event.type == "message_delta":
                    usage = getattr(event, "usage", None)
                    if usage:
                        used["token_out"] = usage.output_tokens
                    stop = getattr(event.delta, "stop_reason", None) or stop
    finally:
        # Also when STOP or an error ended it: what was used until then is charged.
        # Without a stop reason the answer's tokens were never counted out to us.
        costs.book("anthropic", model_config["name"], used, kind="text", who=who, request_id=request_id,
                   partial=stop is None, failed=stop is not None and not said_something)

    # A refusal, or thinking that used up the limit, ends the stream without a word.
    if not said_something:
        yield {"type": "error", "error": f"{model_config['name']} gave no answer (stop reason: {stop})"}
    yield {"type": "done", "usage": {"input_tokens": used.get("token_in", 0),
                                     "output_tokens": used.get("token_out", 0)}}


async def complete_claude_usage(
    messages: list[dict],
    system_prompt: str,
    *,
    model_key: str = "sonnet",
    image_data: Optional[dict] = None,
    # Unset by default: the pipeline ops that call this want the model's own
    # sampling, and current models no longer accept the parameter at all.
    temperature: Optional[float] = None,
    max_tokens: int = 16000,
    user_id: str = "default",
) -> tuple[str, dict]:
    """Non-streaming Claude completion that returns ``(content, usage)``.

    The cloud counterpart to :func:`mora02_core.llm.qwen.complete_qwen_usage`,
    for the peripheral cloud pipeline ops (NOT control-plane orchestration —
    that stays local). ``usage`` carries token counts, the served model name,
    and ``cost_usd`` as the call was booked (mora02_core.costs). Optional
    ``image_data`` (base64) attaches an image to the last user message (vision).
    """
    model_config = MODELS[model_key]
    _log.debug("complete_claude_usage user=%s model=%s image=%s max_tokens=%d",
               user_id, model_key, bool(image_data), max_tokens)
    client = anthropic.AsyncAnthropic(api_key=auth.require("ANTHROPIC_API_KEY"))

    api_messages = []
    for msg in messages:
        if image_data and msg["role"] == "user" and msg is messages[-1]:
            api_messages.append({
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64",
                        "media_type": image_data["media_type"],
                        "data": image_data["data"]}},
                    {"type": "text", "text": msg["content"]},
                ],
            })
        else:
            api_messages.append(msg)

    resp = await client.messages.create(
        model=model_config["name"], system=system_prompt, messages=api_messages,
        **_request_options(model_config, max_tokens, temperature, streaming=False),
    )
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    tokens_in = resp.usage.input_tokens
    tokens_out = resp.usage.output_tokens
    # The ledger's figure is the one in the run log too. It counts cache reads, which
    # on a turn that reuses a long prompt are nearly all of the input (review 3).
    booked = costs.book("anthropic", model_config["name"], _amounts(resp.usage), kind="text",
                        failed=not text, request_id=getattr(resp, "_request_id", None) or "")
    # Anthropic says "max_tokens" where llama.cpp says "length". Mapped onto the
    # local vocabulary so a caller checks ONE field to learn whether the answer
    # ended or was cut off.
    stop = getattr(resp, "stop_reason", None)
    usage = {
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model": model_config["name"],
        "cost_usd": round(costs.usd_of(booked), 6),
        "tokens_cache_read": getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
        "finish_reason": "length" if stop == "max_tokens" else stop,
    }
    return text, usage
