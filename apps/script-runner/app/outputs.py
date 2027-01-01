"""What an agent has made, ready to be opened like any other asset.

The record of the tool calls knows who made what (mora02_core.agents.calls, "made"); it points,
and what it points at is read here when somebody asks. What is gone is left out.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException

import mcp_tools
import pipelines
from mora02_core import poetry
from mora02_core.agents import calls

router = APIRouter()


def _poem(call: dict) -> list[dict]:
    try:
        poem = json.loads((mcp_tools._POEMS / f"{call['made']['id']}.json").read_text(encoding="utf-8"))
        return [{"title": poem["title"] or poem["stanzas"][0][0], "text": poetry.plain(poem)}]
    except (OSError, ValueError, LookupError, TypeError):
        return []


async def _run(call: dict) -> list[dict]:
    """The files of a run's steps, and the texts, as the run stands now: it may go on after the call."""
    try:
        run = await pipelines.pipeline_run_detail(call["made"]["id"])
    except HTTPException:
        return []
    out = []
    for step in run.get("steps") or []:
        said = step.get("out")
        for url in step.get("urls") or [step.get("url")]:
            if url:
                out.append({"title": "", "url": url})
        if not step.get("url") and isinstance(said, str) and said.strip() and not said.startswith("asset://"):
            out.append({"title": f"{call.get('asked') or 'Flow'} · {step.get('step_id') or ''}", "text": said})
    return out


@router.get("/agents/{agent_id}/outputs")
async def get_outputs(agent_id: str, limit: int = 12, skip: int = 0):
    """The newest first. `skip` counts calls, and `next` is where to go on, None at the end."""
    made = await asyncio.to_thread(calls.outputs, agent_id)
    out: list[dict] = []
    at = max(skip, 0)
    while at < len(made) and len(out) < min(max(limit, 1), 100):
        call = made[at]
        at += 1
        found = await asyncio.to_thread(_poem, call) if call["made"].get("kind") == "poem" else await _run(call)
        out += [{**f, "at": call["ts"], "tool": call["tool"]} for f in found]
    return {"outputs": out, "next": at if at < len(made) else None}
