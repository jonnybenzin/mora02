"""Talking to an agent, as a session like any other.

A conversation with an agent is a session of its own: the file, the row in
bot_sessions and the list of all sessions are the ones every chat has, and the
session says whose it is (Session.agent). The session's id is also the name of
the agent's thread in the gateway, so taking a session up again takes up the
agent's own memory of it.

A turn takes minutes. It therefore belongs to the pilot and not to the page
that asked: POST stores the question and answers at once, the turn runs as a
task here, and the page asks for the state of it until it is done. Who leaves
the page and comes back finds the turn still running, or its answer.

script-runner holds one turn at a time over all agents (its registers are one
set); a second one waits there for its go. That is said, not hidden: a turn
whose progress is another's reads "waiting".
"""

import asyncio
import time

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import chat_archive
from mora02_core.agents.store import ID_RE
from proxy import SCRIPT_RUNNER_URL
from runtime import log

router = APIRouter()

MESSAGE_CHARS = 60_000
# what of a turn's envelope is kept with the answer: enough to say how it went,
# not the pages it read
KEPT = ("run_id", "duration_ms", "tool_calls", "tools_used", "model_real", "model_declared",
        "notes_with_limit", "checks_confirmed", "cost_usd_last_call")

# session id -> {"agent", "started", "task"} while a turn runs
_turns: dict[str, dict] = {}


def busy(sid: str) -> bool:
    return sid in _turns


def _kept(result: dict) -> dict:
    data = {k: result[k] for k in KEPT if result.get(k) not in (None, "", [])}
    sources = result.get("sources") or {}
    if sources.get("read_count"):
        data["pages_read"] = sources["read_count"]
        data["pages"] = [str(u) for u in (sources.get("read") or [])][:40]
    if result.get("open_unchecked"):
        data["open_points"] = [str(o.get("claim") or "")[:300] for o in result["open_unchecked"]][:20]
    return data


async def _ask(agent: str, message: str, sid: str) -> tuple[str, dict]:
    """The answer and what is known about it. A failure is an answer too: it says why."""
    # Only the connection has a time limit: how long a turn may take is the
    # agent's own setting and is enforced where the turn runs.
    limits = httpx.Timeout(connect=5.0, read=None, write=60.0, pool=5.0)
    try:
        async with httpx.AsyncClient(timeout=limits) as client:
            r = await client.post(f"{SCRIPT_RUNNER_URL}/agent/{agent}/message",
                                  json={"message": message, "conversation": sid})
        body = r.json()
    except (httpx.HTTPError, ValueError) as e:
        return "", {"error": f"The agent service did not answer ({e!r})."}
    if r.status_code != 200:
        detail = body.get("detail") if isinstance(body, dict) else None
        return "", {"error": str(detail or f"HTTP {r.status_code}")[:2000]}
    text = str(body.get("text") or "")
    data = _kept(body)
    if not text.strip():
        data["error"] = "The agent came back without an answer."
    return text, data


async def _turn(sid: str, agent: str, message: str) -> None:
    started = time.time()
    try:
        text, data = await _ask(agent, message, sid)
        data.setdefault("duration_ms", round((time.time() - started) * 1000))
        session = chat_archive.open_session(sid)
        # A failed turn stays in the thread as what went wrong; `data.error`
        # is what tells it from an answer.
        session.add_assistant_message(text or data["error"], str(data.get("model_real") or ""))
        session.messages[-1].data = {"agent": agent, **data}
    except Exception as e:   # a turn nobody awaits must not vanish without a word
        log.exception(f"[pilot] agent turn {agent}/{sid} broke: {e}")
        session = chat_archive.open_session(sid)
        session.add_assistant_message(f"The turn broke off ({e}).", "")
        session.messages[-1].data = {"agent": agent, "error": str(e)[:2000]}
    finally:
        _turns.pop(sid, None)
        chat_archive.save_soon(sid)


@router.post("/session/{sid}/agent/{agent}")
async def ask_agent(sid: str, agent: str, request: Request):
    """One question to an agent. 202 at once; GET /session/{sid}/agent says when it is answered.

    A session belongs to one agent from its first message on. One in which something
    else was said before is refused: the agent would know nothing of it, and the thread
    would look as if it did."""
    if not chat_archive.SID.match(sid) or not ID_RE.match(agent):
        return JSONResponse(status_code=400, content={"error": "Not a session or not an agent"})
    try:
        message = str((await request.json()).get("message") or "").strip()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "The message is not JSON"})
    if not message or len(message) > MESSAGE_CHARS:
        return JSONResponse(status_code=400, content={"error": f"A message has 1 to {MESSAGE_CHARS} characters"})
    session = chat_archive.open_session(sid)
    if session.messages and session.agent != agent:
        return JSONResponse(status_code=409, content={"error": "This session is not a conversation with that agent"})
    if busy(sid):
        return JSONResponse(status_code=409, content={"error": "The agent is still answering"})
    session.agent = agent
    session.add_user_message(message)
    started = time.time()
    _turns[sid] = {"agent": agent, "started": started}
    _turns[sid]["task"] = asyncio.create_task(_turn(sid, agent, message))
    chat_archive.save_soon(sid)
    return JSONResponse(status_code=202, content={"session_id": sid, "agent": agent, "messages": len(session.messages)})


@router.get("/session/{sid}/agent")
async def agent_state(sid: str):
    """Is a turn running in this session, for how long, and what is it doing."""
    session = chat_archive.find(sid)
    if not session:
        return JSONResponse(status_code=404, content={"error": "Session not found"})
    turn = _turns.get(sid)
    state = {"session_id": sid, "agent": session.agent, "busy": bool(turn), "messages": len(session.messages)}
    if not turn:
        return state
    state["seconds"] = round(time.time() - turn["started"], 1)
    first = min(_turns.values(), key=lambda t: t["started"]) is turn
    if not first:
        state["phase"] = "waiting"   # script-runner's progress is that of the turn before
        return state
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            p = (await client.get(f"{SCRIPT_RUNNER_URL}/agent/progress")).json()
        state["phase"] = p.get("phase") or "thinking"
        state["progress"] = p
    except (httpx.HTTPError, ValueError):
        state["phase"] = "thinking"
    return state
