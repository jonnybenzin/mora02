"""The chat route: one endpoint, a classifier, and a branch per backend
(script-runner, SearXNG, ComfyUI, Blender, context, and the streamed LLM
answer with its cost booking). Also the /ctx handler and the cost summary
it renders.

Split out of app.py in September 2026 (ADR-031). Session state comes from
session_manager.py, settings and the system prompt from sessions.py, the
ledger writes from costs.py.
"""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from bot_bridge import call_comfyui, call_pixeltext, call_script_runner, call_search
from config import MODELS
from costs import persist_cost_to_baserow, persist_image_cost_to_baserow
from mora02_core.db import api as db_api
from mora02_core.db import (
    format_known_issues, format_sessions_context,
    read_all_sessions, read_context, read_known_issues, read_last_sessions,
)
from mora02_core.llm import stream_llm
from classifier import classify_input
import chat_archive
from sessions import get_session_settings, get_system_prompt

router = APIRouter()


async def get_cost_summary() -> str:
    """Read costs from bot_costs table + calculate current week from bot_sessions."""
    from datetime import timedelta

    months = await db_api.query("bot_costs", size=100)

    # Current week from bot_sessions (Monday 00:00)
    now = datetime.now(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    current_month = now.strftime("%Y-%m")

    sessions = await read_all_sessions()
    week_cost = 0.0
    week_sessions = 0
    week_models: dict[str, float] = {}
    for s in sessions:
        ended = s.get("ended_at") or ""
        if not ended:
            continue
        try:
            ts = datetime.fromisoformat(ended.replace("Z", "+00:00"))
            if ts >= monday:
                cost = float(s.get("cost_usd") or 0)
                model = s.get("model_used") or "qwen"
                week_cost += cost
                week_sessions += 1
                week_models[model] = week_models.get(model, 0) + cost
        except (ValueError, TypeError):
            pass

    # Build output
    out = "## API Costs\n\n"

    # This week
    out += f"### This Week (since Monday {monday.strftime('%Y-%m-%d')})\n"
    out += f"Sessions: {week_sessions} · Cost: **${week_cost:.4f}**\n"
    if week_models:
        for m, c in sorted(week_models.items(), key=lambda x: -x[1]):
            out += f"  - {m}: ${c:.4f}\n"
    out += "\n"

    # Monthly breakdown
    out += "### Monthly\n| Month | Sessions | Qwen | Haiku | Sonnet | Opus | NanBan | Total |\n"
    out += "|-------|----------|------|-------|--------|------|--------|-------|\n"
    for row in sorted([r for r in months if r.get("month")], key=lambda r: r.get("month", ""), reverse=True)[:6]:
        m = row.get("month", "?")
        s = int(float(row.get("sessions_total") or 0))
        q = float(row.get("cost_qwen") or 0)
        h = float(row.get("cost_haiku") or 0)
        sn = float(row.get("cost_sonnet") or 0)
        o = float(row.get("cost_opus") or 0)
        nb = float(row.get("cost_nanban") or 0)
        t = float(row.get("cost_total") or 0)
        bold = "**" if m == current_month else ""
        out += f"| {bold}{m}{bold} | {s} | ${q:.2f} | ${h:.2f} | ${sn:.2f} | ${o:.2f} | ${nb:.2f} | {bold}${t:.2f}{bold} |\n"

    total_all = sum(float(r.get("cost_total") or 0) for r in months if r.get("month"))
    out += f"\n**All time total: ${total_all:.2f}**"
    return out


async def handle_ctx(session, subcommand: str) -> str:
    """Handle /ctx commands. Returns context text to inject into conversation."""
    sub = subcommand.strip().lower()

    if sub in ("", "help"):
        return """Available context commands:
- `/ctx system` — Full system status (GPU, VRAM, ports, containers, backup, LLM)
- `/ctx issues` — Known issues & solutions from Baserow
- `/ctx sessions` — Last 3 session summaries
- `/ctx costs` — API costs this week/month
- `/ctx all` — Load everything (except costs)

Run `pilot-sync.sh` on host to refresh system data."""

    parts = []

    if sub in ("system", "ports", "all"):
        sys_info = await read_context("system_info")
        if sys_info:
            parts.append(sys_info)
        else:
            parts.append("⚠ No system data. Run `bash /opt/mora02/scripts/pilot-sync.sh` on host first.")

    if sub in ("issues", "all"):
        issues = await read_known_issues()
        parts.append(format_known_issues(issues))

    if sub in ("sessions", "all"):
        sessions = await read_last_sessions(3)
        parts.append(format_sessions_context(sessions))

    if sub in ("costs", ):
        costs = await get_cost_summary()
        parts.append(costs)

    if not parts:
        return f"Unknown context: '{sub}'. Try /ctx help"

    context_text = "\n\n---\n\n".join(parts)

    # Inject into session history as system knowledge
    session.add_assistant_message(f"[Context loaded: {sub}]\n\n{context_text}", model="context")

    return f"✅ Context loaded: **{sub}** ({len(context_text)} chars)\n\n{context_text}"


@router.post("/chat/{sid}")
async def chat(sid: str, request: Request):
    """One turn. Whatever it was, the session is saved once it is answered: an
    answer that is streamed saves itself when the stream ends, every other one here."""
    response = await answer(sid, request)
    if not isinstance(response, EventSourceResponse):
        chat_archive.save_soon(sid)
    return response


async def answer(sid: str, request: Request):
    body = await request.json()
    user_message = body.get("message", "").strip()
    image_data = body.get("image", None)
    if not user_message and not image_data:
        return JSONResponse(status_code=400, content={"error": "Empty message"})
    if not user_message and image_data:
        # an empty text block is rejected by the Messages API (review 5, B4)
        user_message = "Describe this image."

    # a session this process no longer holds is read back from its file
    session = chat_archive.open_session(sid)
    classification = classify_input(user_message)

    if classification["type"] == "script":
        session.add_user_message(user_message)
        result_data = await call_script_runner(classification["raw"])
        if result_data.get("subtype") == "stock_results":
            session.add_assistant_message(json.dumps(result_data["data"]), model="script-runner")
            return JSONResponse(content={
                "type": "stock_results",
                "results": result_data["data"].get("results", []),
                "query": result_data["data"].get("query", ""),
                "model": "script-runner"
            })
        else:
            text = result_data.get("data", str(result_data))
            session.add_assistant_message(text, model="script-runner")
            return JSONResponse(content={"type": "command_result", "result": text, "model": "script-runner"})

    if classification["type"] == "search":
        session.add_user_message(user_message)
        query = user_message[7:].strip()
        if not query:
            return JSONResponse(content={"type": "command_result", "result": "Usage: /search <query>", "model": "searxng"})
        result_data = await call_search(query)
        if result_data.get("subtype") == "search_results":
            readable = f"Web search results for '{query}':\n\n"
            for i, r in enumerate(result_data["results"], 1):
                readable += f"{i}. {r['title']}\n   {r['url']}\n   {r['content']}\n\n"
            session.add_assistant_message(readable, model="searxng")
            return JSONResponse(content={
                "type": "search_results",
                "results": result_data["results"],
                "query": result_data["query"],
                "model": "searxng"
            })
        else:
            text = result_data.get("data", str(result_data))
            session.add_assistant_message(text, model="searxng")
            return JSONResponse(content={"type": "command_result", "result": text, "model": "searxng"})

    if classification["type"] == "post":
        session.add_user_message(user_message)
        return JSONResponse(content={"type": "post_widget"})

    if classification["type"] == "ctx":
        session.add_user_message(user_message)
        subcommand = user_message[4:].strip()  # strip "/ctx"
        result = await handle_ctx(session, subcommand)
        return JSONResponse(content={"type": "command_result", "result": result, "model": "context"})

    if classification["type"] == "pixeltext":
        session.add_user_message(user_message)
        result_data = await call_pixeltext(classification["raw"])
        if result_data.get("subtype") == "pixeltext_result":
            urls = result_data.get("urls", [])
            files = result_data.get("files", [])
            rt = result_data.get("render_time_sec")
            lines = [f"PixelText render done in {rt}s — {len(files)} file(s):"]
            for u in urls:
                lines.append(u)
            text = "\n".join(lines)
            session.add_assistant_message(text, model="blender-worker")
            return JSONResponse(content={
                "type": "command_result",
                "result": text,
                "model": "blender-worker",
            })
        text = result_data.get("data", str(result_data))
        session.add_assistant_message(text, model="blender-worker")
        return JSONResponse(content={"type": "command_result", "result": text, "model": "blender-worker"})

    if classification["type"] == "comfyui":
        session.add_user_message(user_message)
        result_data = await call_comfyui(classification["raw"])
        if result_data.get("subtype") == "image_variants":
            if result_data.get("count", 0) == 0:
                session.add_assistant_message(
                    result_data.get("error", "Image generation failed"), model="comfyui")
            else:
                session.add_assistant_message(
                    f"Generated {result_data['count']} variants for: {result_data['prompt']}", model="comfyui")
            await persist_image_cost_to_baserow(result_data.get("flow", ""), result_data.get("count", 0))
            return JSONResponse(content={"type": "image_variants", **result_data})
        if result_data.get("subtype") == "video_result":
            msg = f"Generated video for: {result_data.get('prompt', '')}" if result_data.get("video_url") else "Video generation failed"
            session.add_assistant_message(msg, model="comfyui")
            return JSONResponse(content={"type": "video_result", **result_data})
        if result_data.get("subtype") == "expand_result":
            session.add_assistant_message(
                f"Expanded image to {result_data.get('target', '1920x1920')}", model="comfyui")
            return JSONResponse(content={"type": "expand_result", **result_data})
        if result_data.get("subtype") == "upscale_result":
            session.add_assistant_message(
                f"Upscaled image by {result_data.get('factor', 2)}x", model="comfyui")
            return JSONResponse(content={"type": "upscale_result", **result_data})
        text = result_data.get("data", str(result_data))
        session.add_assistant_message(text, model="comfyui")
        return JSONResponse(content={"type": "command_result", "result": text, "model": "comfyui"})

    if classification["type"] == "tool_widget":
        session.add_user_message(user_message)
        return JSONResponse(content={"type": "tool_widget"})

    if classification["type"] == "session_done":
        return JSONResponse(content={"type": "session_done",
                                      "result": "Use the Session Done button or POST /session/{sid}/end"})

    session.add_user_message(user_message)
    model_key = session.current_model
    if image_data and not MODELS[model_key]["supports_vision"]:
        model_key = "haiku"

    s = get_session_settings(sid)

    async def event_generator():
        full_response = ""
        usage = {"input_tokens": 0, "output_tokens": 0}
        try:
            async for chunk in stream_llm(session.get_history_for_llm(),
                                           get_system_prompt(sid, model_key), model_key,
                                           image_data, s["temperature"], s["max_tokens"]):
                if chunk["type"] == "text":
                    full_response += chunk["content"]
                    yield {"event": "text", "data": json.dumps({"content": chunk["content"]})}
                elif chunk["type"] == "done":
                    usage = chunk.get("usage", usage)
                    yield {"event": "done", "data": json.dumps({"model": model_key, "usage": usage})}
                elif chunk["type"] == "error":
                    # a failed model call used to end the stream silently (review 5, B5)
                    yield {"event": "error", "data": json.dumps({"error": chunk.get("error", "model call failed")})}
        finally:
            # STOP in the browser closes the generator at a yield; the tokens
            # were still billed, so the turn and its cost are booked with
            # whatever arrived (review 5, B6)
            if full_response or usage.get("output_tokens"):
                session.add_assistant_message(full_response, model=model_key,
                                               tokens_in=usage.get("input_tokens", 0),
                                               tokens_out=usage.get("output_tokens", 0))
                await persist_cost_to_baserow(model_key, usage.get("input_tokens", 0), usage.get("output_tokens", 0))
            # also when nothing came back: what the user wrote belongs to the chat
            chat_archive.save_soon(sid)

    return EventSourceResponse(event_generator())
