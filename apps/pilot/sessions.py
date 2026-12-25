"""Sessions: create, switch model, status, per-session settings, and the
end-of-session summary that lands in Baserow and /chathistory.

Split out of app.py in September 2026 (ADR-031). The state itself - the
session store and the per-session settings dict - lives in
session_manager.py, the one owner; this module and chat.py both import it
from there and neither keeps a copy.
"""

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from config import DEFAULT_SYSTEM_PROMPT, MODELS, get_local_profile_label
import agent_turns
import chat_archive
from mora02_core import costs as ledger
from mora02_core.db import api as db_api
from mora02_core.db import write_session
from mora02_core.llm import stream_llm
from runtime import log
from session_manager import Message, session_settings, store

router = APIRouter()


DEFAULT_SETTINGS = {
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "temperature": 0.7,
    "max_tokens": 4096,
}

END_SESSION_PROMPT = """Analyze this conversation and produce a JSON summary. Respond ONLY with valid JSON, no markdown fences, no preamble.

{
  "goal": "One sentence: what was the user trying to accomplish",
  "summary": "2-3 sentences summarizing what happened",
  "decisions": "Key decisions made (or 'none')",
  "open_items": "Unresolved items or next steps (or 'none')"
}"""


def get_session_settings(sid: str) -> dict:
    return {**DEFAULT_SETTINGS, **session_settings.get(sid, {})}


def get_system_prompt(session_id: str, model_key: str) -> str:
    s = get_session_settings(session_id)
    base = s["system_prompt"]
    model = MODELS[model_key]
    # For local LLMs the routing key is fixed but the actual loaded model
    # rotates via the profile switcher — read the real name from
    # /llm-switch/current.json so the identity block doesn't lie.
    # Where it runs is said too: the base prompt lists the local LLM under
    # "System", and a Claude model took that line for itself ("runs locally
    # via llama.cpp", user 2026-12-21).
    if model["type"] == "openai_compatible":
        identity_name = get_local_profile_label()
        runs = "locally on this machine via llama.cpp"
    else:
        identity_name = model["name"]
        runs = "in the cloud via the Anthropic API, not on this machine; the local LLM listed under System is a different model"
    identity = (f"\n\n## Your Identity\nYou are currently running as: {identity_name} ({model['icon']})\n"
                f"Model key: {model_key}\nYou run {runs}.\n"
                "When asked which model you are or where you run, state this clearly.")

    return base + identity


@router.post("/session/create")
async def create_session():
    sid = str(uuid.uuid4())[:8]
    session = store.create(sid)
    return {"session_id": sid, "model": session.current_model}


@router.post("/session/{sid}/model")
async def switch_model(sid: str, request: Request):
    body = await request.json()
    model_key = body.get("model", "qwen")
    if model_key not in MODELS:
        return JSONResponse(status_code=400, content={"error": f"Unknown model: {model_key}"})
    session = chat_archive.open_session(sid)
    session.current_model = model_key
    return {"session_id": sid, "model": model_key,
            "model_name": MODELS[model_key]["name"], "icon": MODELS[model_key]["icon"]}


@router.get("/sessions")
async def list_sessions(q: str = "", limit: int = 50, agent: str = ""):
    """The saved sessions, the one last written to first; `q` searches them, `agent` keeps
    those with one agent ("any": with any), with the record of their turns."""
    try:
        rows = await chat_archive.listing(q, limit, agent)
        for row in rows:
            if row["agent"]:
                row["busy"] = agent_turns.busy(row["session_id"])
        return {"sessions": rows}
    except Exception as e:
        log.warning(f"[pilot] sessions not listed: {e}")
        return JSONResponse(status_code=502, content={"error": f"The sessions could not be read ({e})."})


@router.get("/session/{sid}/messages")
async def session_messages(sid: str):
    """The thread of a session, from memory or from its file, to show it again."""
    session = chat_archive.find(sid)
    if not session:
        return JSONResponse(status_code=404, content={"error": "Session not found"})
    return {"session_id": sid, "title": chat_archive.title_of(session), "model": session.current_model,
            "agent": session.agent, "busy": agent_turns.busy(sid),
            "started_at": session.started_at, "updated_at": session.updated_at,
            "cost_usd": session.get_total_cost(),
            "messages": chat_archive.as_dict(session)["messages"]}


RUN_CARD = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RUN_BYTES = 64 * 1024   # what a kept run may weigh: its settings and a few addresses, never a file


@router.post("/session/{sid}/run")
async def keep_run(sid: str, request: Request):
    """A command's finished run, kept with the thread it ran in.

    A run goes from the page straight to the pipeline and never passes the chat, so the
    saved thread knew nothing of it and came back without it. The page hands it in once
    it has a result: the vocabulary, what was set, the run's id, what it made. It is a
    message of kind "run" - part of what the user sees, no turn a model is handed.
    One card is one message: a run started again from the same card takes the place of
    the one before, as it does on the page."""
    if not chat_archive.SID.match(sid):
        return JSONResponse(status_code=400, content={"error": "Not a session id"})
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "The run is not JSON"})
    card, command = str(body.get("card") or ""), str(body.get("command") or "")
    result = body.get("result") if isinstance(body.get("result"), dict) else {}
    error = str(body.get("error") or "")[:2000]
    # a run is kept for what it made - or for why it made nothing: a run that failed
    # comes back as its settings with what went wrong said under it
    if not RUN_CARD.match(card) or not command or not (result.get("url") or error):
        return JSONResponse(status_code=400, content={"error": "A run needs a card, a command and a result or an error"})
    values = body.get("values") if isinstance(body.get("values"), dict) else {}
    data = {"card": card, "command": command, "values": values, "run_id": str(body.get("run_id") or "")}
    if result.get("url"):
        data["result"] = {"url": str(result.get("url")), "type": str(result.get("type") or ""), "ref": str(result.get("ref") or "")}
    else:
        data["error"] = error
    if len(json.dumps(data)) > RUN_BYTES:
        return JSONResponse(status_code=413, content={"error": "The run is too large to keep"})
    session = chat_archive.open_session(sid)
    # what the list of sessions and a search find of it: the command and its prompt
    said = f"{command} {values.get('prompt') or ''}".strip()
    for message in session.messages:
        if message.kind == "run" and (message.data or {}).get("card") == card:
            message.content, message.data = said, data
            break
    else:
        session.messages.append(Message(role="assistant", content=said, kind="run", data=data))
    chat_archive.save_soon(sid)
    return {"session_id": sid, "card": card}


@router.get("/session/{sid}/status")
async def session_status(sid: str):
    session = chat_archive.find(sid)
    if not session:
        return JSONResponse(status_code=404, content={"error": "Session not found"})
    return {"session_id": sid, "model": session.current_model,
            "message_count": len(session.messages),
            "tokens_in": session.total_tokens_in,
            "tokens_out": session.total_tokens_out,
            "cost_usd": session.get_total_cost()}


@router.get("/session/{sid}/system-prompt")
async def get_prompt(sid: str):
    s = get_session_settings(sid)
    return {
        "session_id": sid,
        "system_prompt": s["system_prompt"],
        "temperature": s["temperature"],
        "max_tokens": s["max_tokens"],
        "is_default": sid not in session_settings,
    }


@router.put("/session/{sid}/system-prompt")
async def set_prompt(sid: str, request: Request):
    body = await request.json()
    updates = {}
    prompt = body.get("system_prompt", "").strip()
    if prompt:
        updates["system_prompt"] = prompt
    if "temperature" in body:
        try:
            updates["temperature"] = max(0.0, min(1.5, float(body["temperature"])))
        except (TypeError, ValueError):
            return JSONResponse(status_code=400, content={"error": "temperature must be a number"})
    if "max_tokens" in body:
        try:
            updates["max_tokens"] = max(256, min(8192, int(body["max_tokens"])))
        except (TypeError, ValueError):
            return JSONResponse(status_code=400, content={"error": "max_tokens must be an integer"})
    if not prompt and "temperature" not in body and "max_tokens" not in body:
        session_settings.pop(sid, None)
        return {**DEFAULT_SETTINGS, "session_id": sid, "is_default": True, "action": "reset"}
    session_settings[sid] = {**session_settings.get(sid, {}), **updates}
    s = get_session_settings(sid)
    return {
        "session_id": sid,
        "system_prompt": s["system_prompt"],
        "temperature": s["temperature"],
        "max_tokens": s["max_tokens"],
        "is_default": False,
        "action": "updated",
    }


@router.post("/session/{sid}/end")
async def end_session(sid: str, request: Request):
    # Parse optional JSON body (may contain bucket)
    bucket_items = []
    try:
        body = await request.json()
        bucket_items = body.get("bucket", []) if isinstance(body, dict) else []
    except Exception:
        pass

    session = chat_archive.find(sid)
    if not session:
        return JSONResponse(status_code=404, content={"error": "Session not found"})

    if len(session.messages) < 2:
        return JSONResponse(content={
            "type": "session_done",
            "result": "Session too short to summarize (< 2 messages)."
        })

    # Summaries always run via a cloud model — local LLMs (openai_compatible)
    # don't reliably emit valid JSON. Fall back to haiku for any local profile.
    current = session.current_model
    model_key = current if MODELS.get(current, {}).get("type") != "openai_compatible" else "haiku"
    history = session.get_history_for_llm()
    history.append({"role": "user", "content": END_SESSION_PROMPT})

    full_response = ""
    ledger.set_context(origin="chat", session_id=session.id)
    try:
        async for chunk in stream_llm(history, "You are a conversation summarizer. Respond only with valid JSON.",
                                       model_key):
            if chunk["type"] == "text":
                full_response += chunk["content"]
    except Exception as e:
        full_response = json.dumps({
            "goal": "Error generating summary", "summary": str(e),
            "decisions": "none", "open_items": "none"
        })

    try:
        clean = full_response.strip().replace("```json", "").replace("```", "").strip()
        summary_data = json.loads(clean)
    except json.JSONDecodeError:
        summary_data = {
            "goal": "Summary parse error", "summary": full_response[:500],
            "decisions": "none", "open_items": "none"
        }

    model_counts = {}
    for msg in session.messages:
        if msg.model and msg.model not in ("runner", "script-runner", "searxng", "system", "context"):
            model_counts[msg.model] = model_counts.get(msg.model, 0) + 1
    primary_model = max(model_counts, key=model_counts.get) if model_counts else "qwen"

    now = datetime.now(timezone.utc).isoformat()
    models_used = ", ".join(sorted(model_counts.keys())) if model_counts else "qwen"
    row_data = {
        "Name": summary_data.get("goal", "")[:255],
        "started_at": datetime.fromtimestamp(session.started_at, tz=timezone.utc).isoformat(),
        "ended_at": now,
        "model_used": primary_model,
        "goal": summary_data.get("goal", ""),
        "summary": summary_data.get("summary", ""),
        "decisions": summary_data.get("decisions", ""),
        "open_items": summary_data.get("open_items", ""),
        "tokens_in": session.total_tokens_in,
        "tokens_out": session.total_tokens_out,
        "cost_usd": str(session.get_total_cost()),
        "models_used": models_used,
    }
    if bucket_items:
        row_data["bucket"] = json.dumps(bucket_items, ensure_ascii=False)

    # a chat saved as it goes has its row already: the summary joins it there
    baserow_result = None
    if session.row_id:
        try:
            baserow_result = await db_api.update("bot_sessions", session.row_id, row_data)
        except Exception as e:
            log.warning(f"[pilot] summary not written to row {session.row_id}: {e}")
    if baserow_result is None:
        baserow_result = await write_session(row_data)

    # Save full chat history as JSON before deleting session
    try:
        history_dir = Path("/chathistory")
        history_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        history_file = history_dir / f"{ts}_{sid}.json"
        chat_data = {
            "session_id": sid,
            "started_at": datetime.fromtimestamp(session.started_at, tz=timezone.utc).isoformat(),
            "ended_at": now,
            "primary_model": primary_model,
            "models_used": models_used,
            "summary": summary_data,
            "tokens": {"in": session.total_tokens_in, "out": session.total_tokens_out},
            "cost_usd": session.get_total_cost(),
            "bucket": bucket_items if bucket_items else None,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "model": m.model,
                    "tokens_in": m.tokens_in,
                    "tokens_out": m.tokens_out,
                    "timestamp": m.timestamp if hasattr(m, 'timestamp') else None,
                }
                for m in session.messages
            ],
        }
        history_file.write_text(json.dumps(chat_data, ensure_ascii=False, indent=2))
        log.info(f"[pilot] Chat history saved: {history_file}")
    except Exception as e:
        log.info(f"[pilot] Failed to save chat history: {e}")

    store.delete(sid)
    session_settings.pop(sid, None)

    return JSONResponse(content={
        "type": "session_ended",
        "summary": summary_data,
        "tokens": {"in": session.total_tokens_in, "out": session.total_tokens_out},
        "cost_usd": session.get_total_cost(),
        "baserow_saved": baserow_result is not None,
        "bucket_items": len(bucket_items),
    })
