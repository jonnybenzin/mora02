"""A chat is kept as it goes: one file per session, one row in bot_sessions.

Why: a session lived in this process only. What was said was written down when
somebody pressed END SESSION, which nobody did, and a rebuilt container took
every open chat with it. Now each answer is followed by a save, a session that
is no longer in memory is read back when it is written to again, and the list
of sessions is something to look through and pick from.

Two places, each for what it is good at:

  the file   /chathistory/sessions/<sid>.json holds the thread, every message
             with what it carries. It is the truth of a session.
  the row    bot_sessions holds what a list shows and what the weekly costs are
             summed from: title, times, model, tokens, cost, how many messages,
             and `session_id`, which leads back to the file.

The file is written first and does not wait for Baserow: a chat is not lost
because the table was away, its row follows with the next save.

The state in memory stays where it was (session_manager.store, ADR-031); this
module only carries it to disk and back.
"""

import asyncio
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from config import MODELS
from mora02_core.db import api as db_api
from runtime import log
from session_manager import Message, Session, store

TABLE = "bot_sessions"
# an id names a file: nothing in it may leave the folder
SID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TITLE_LENGTH = 60
# A session is named by a model once there is something to name it by: after
# this many messages (user 2026-12-19). Until then, and when the model is away,
# it goes by how its first message begins.
TITLE_AFTER = 10
# the local model: a title costs nothing and no chat leaves the house for it
TITLE_MODEL = "qwen"
TITLE_PROMPT = ("Give this conversation a title: at most six words, in the language the user writes in, "
                "naming its subject. Answer with the title alone - no quotes, no full stop, nothing else.")
# models that answer a command and are no model a chat was held with
# how a row of bot_sessions says that it is a conversation with an agent; the column was the
# persona's, which agents replaced, and rows from that time carry a name without this mark
AGENT_MARK = "agent:"
NOT_A_MODEL = ("runner", "script-runner", "searxng", "system", "context", "comfyui", "blender-worker")

_locks: dict[str, asyncio.Lock] = {}
_pending: set[asyncio.Task] = set()
# sessions a title was asked for at this many messages: asked once per step, not with every save
_asked: dict[str, int] = {}


def folder() -> Path:
    return Path(os.environ.get("PILOT_CHAT_DIR", "/chathistory")) / "sessions"


def path_of(sid: str) -> Path | None:
    return folder() / f"{sid}.json" if SID.match(sid or "") else None


def title_of(session: Session) -> str:
    """What a session is called in a list: the name a model gave it, else how its first message begins."""
    if session.title:
        return session.title
    for m in session.messages:
        if m.role == "user" and m.kind == "text" and m.content.strip():
            text = " ".join(m.content.split())
            if len(text) <= TITLE_LENGTH:
                return text
            cut = text[:TITLE_LENGTH + 1]
            # at a word's end, unless that leaves next to nothing (one long word, a URL)
            head = cut[:cut.rfind(" ")] if cut.rfind(" ") > TITLE_LENGTH // 2 else text[:TITLE_LENGTH]
            return head.rstrip(" ,.;:-") + " …"
    return "New chat"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def models_of(session: Session) -> dict[str, int]:
    counts: dict[str, int] = {}
    for m in session.messages:
        if m.model and m.model not in NOT_A_MODEL:
            counts[m.model] = counts.get(m.model, 0) + 1
    return counts


def as_dict(session: Session) -> dict:
    return {
        "session_id": session.id,
        "title": title_of(session),
        "named": bool(session.title),
        "started_at": session.started_at,
        "updated_at": session.updated_at,
        "current_model": session.current_model,
        "agent": session.agent,
        "row_id": session.row_id,
        "tokens": {"in": session.total_tokens_in, "out": session.total_tokens_out},
        "cost_usd": session.get_total_cost(),
        "messages": [
            {"role": m.role, "content": m.content, "model": m.model, "timestamp": m.timestamp,
             "tokens_in": m.tokens_in, "tokens_out": m.tokens_out, "kind": m.kind, "data": m.data}
            for m in session.messages
        ],
    }


def from_dict(d: dict) -> Session:
    session = Session(id=d["session_id"])
    session.started_at = float(d.get("started_at") or time.time())
    session.updated_at = float(d.get("updated_at") or session.started_at)
    model = d.get("current_model")
    session.current_model = model if model in MODELS else session.current_model
    session.row_id = d.get("row_id")
    session.agent = str(d.get("agent") or "")
    session.title = (d.get("title") or "") if d.get("named") else ""
    for m in d.get("messages") or []:
        session.messages.append(Message(
            role=m.get("role", "user"), content=m.get("content") or "", model=m.get("model"),
            timestamp=float(m.get("timestamp") or session.started_at),
            tokens_in=int(m.get("tokens_in") or 0), tokens_out=int(m.get("tokens_out") or 0),
            kind=m.get("kind") or "text", data=m.get("data")))
    tokens = d.get("tokens") or {}
    session.total_tokens_in = int(tokens.get("in") or 0)
    session.total_tokens_out = int(tokens.get("out") or 0)
    return session


def write(session: Session) -> bool:
    """The session's file, whole or not at all (written aside, then moved into place)."""
    path = path_of(session.id)
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        aside = path.with_suffix(".json.part")
        aside.write_text(json.dumps(as_dict(session), ensure_ascii=False, indent=1))
        os.replace(aside, path)
        return True
    except OSError as e:
        log.warning(f"[pilot] chat not written to {path}: {e}")
        return False


def read(sid: str) -> Session | None:
    path = path_of(sid)
    if path is None or not path.is_file():
        return None
    try:
        return from_dict(json.loads(path.read_text()))
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning(f"[pilot] chat file {path} not read: {e}")
        return None


def find(sid: str) -> Session | None:
    """The session, from memory or from its file; None when there is no such session."""
    session = store.get(sid)
    if session is None:
        session = read(sid)
        if session is not None:
            store.sessions[sid] = session
    return session


def find_quietly(sid: str) -> Session | None:
    """As find, without keeping what was read: a list looks at many sessions and opens none."""
    return store.get(sid) or read(sid)


def open_session(sid: str) -> Session:
    """The session to write to: the one in memory, the one on disk, or a new one."""
    return find(sid) or store.create(sid)


def row_of(session: Session) -> dict:
    counts = models_of(session)
    # a turn of an agent that never reached a model leaves nothing to name
    none = "" if session.agent else session.current_model
    last = _iso(session.updated_at)
    return {
        "Name": title_of(session)[:255],
        "session_id": session.id,
        "started_at": _iso(session.started_at),
        # the weekly sum counts a session by `ended_at`: a chat that is saved as
        # it goes has ended, for the books, with its last message
        "ended_at": last,
        "updated_at": last,
        "messages": len(session.messages),
        "model_used": max(counts, key=counts.get) if counts else none,
        "models_used": ", ".join(sorted(counts)) or none,
        "tokens_in": session.total_tokens_in,
        "tokens_out": session.total_tokens_out,
        "cost_usd": str(session.get_total_cost()),
        **({"persona_name": AGENT_MARK + session.agent} if session.agent else {}),
    }


async def save(session: Session) -> None:
    """File first, then the row. A session nothing was said in is not kept."""
    if not session.messages:
        return
    lock = _locks.setdefault(session.id, asyncio.Lock())
    async with lock:   # two saves of one session would each make a row
        write(session)
        try:
            if session.row_id:
                if await db_api.update(TABLE, session.row_id, row_of(session)) is None:
                    session.row_id = None   # the row was removed by hand: the next save makes a new one
            if not session.row_id:
                row = await db_api.insert(TABLE, row_of(session))
                session.row_id = (row or {}).get("id")
                write(session)   # the file knows its row, for the process that reads it back
        except Exception as e:   # Baserow away or a column missing: the file is written, the row follows
            log.warning(f"[pilot] session {session.id} not indexed in {TABLE}: {e}")


def touch(session: Session) -> None:
    session.updated_at = time.time()


def clean_title(text: str) -> str:
    """One line a list can show, out of what a model answered (which may think aloud first)."""
    text = re.sub(r"<think>.*?</think>", " ", text or "", flags=re.S)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    title = re.sub(r"^(title|titel)\s*:\s*", "", lines[-1], flags=re.I).strip(" \"'`*#«»„“”.")
    title = " ".join(title.split())
    return title if len(title) <= TITLE_LENGTH else title[:TITLE_LENGTH].rstrip() + " …"


def wants_title(session: Session) -> bool:
    """Is it time to have the session named? Once at TITLE_AFTER messages, and again every
    TITLE_AFTER further ones for as long as no name came of it."""
    said = sum(1 for m in session.messages if m.kind == "text")
    step = said // TITLE_AFTER
    if session.title or step < 1 or _asked.get(session.id) == step:
        return False
    _asked[session.id] = step
    return True


async def name(session: Session) -> None:
    """Have the local model name the session by what was said so far, and keep the name."""
    from mora02_core.llm import stream_llm   # not needed to save a chat: loaded when a title is
    turns = [{"role": m.role, "content": m.content[:1500]} for m in session.messages
             if m.kind == "text" and m.role in ("user", "assistant") and m.content.strip()][:TITLE_AFTER]
    while turns and turns[0]["role"] != "user":
        turns = turns[1:]
    if not turns:
        return
    said = "\n\n".join(f"{t['role'].upper()}: {t['content']}" for t in turns)
    answer = ""
    try:
        async for chunk in stream_llm([{"role": "user", "content": f"{said}\n\n---\n{TITLE_PROMPT}"}],
                                      "You name conversations. You answer with a title and nothing else.",
                                      TITLE_MODEL, None, 0.2, 1024):
            if chunk["type"] == "text":
                answer += chunk["content"]
    except Exception as e:
        log.warning(f"[pilot] session {session.id} not named: {e}")
        return
    title = clean_title(answer)
    if title:
        session.title = title
        await save(session)


def _later(coro) -> None:
    task = asyncio.create_task(coro)
    _pending.add(task)   # a task nobody holds may be collected before it ran
    task.add_done_callback(_pending.discard)


def save_soon(sid: str) -> None:
    """Save after the answer has gone out: the reply does not wait for the disk or for Baserow."""
    session = store.get(sid)
    if session is None or not session.messages:
        return
    touch(session)
    _later(save(session))
    if wants_title(session):
        _later(name(session))


def entry(row: dict) -> dict:
    """A row of bot_sessions as the list of sessions shows it."""
    def number(v):
        try:
            return float(v or 0)
        except (TypeError, ValueError):
            return 0.0
    whose = str(row.get("persona_name") or "")
    return {
        "session_id": row.get("session_id") or "",
        "title": row.get("Name") or "New chat",
        "started_at": row.get("started_at"),
        "updated_at": row.get("updated_at") or row.get("ended_at"),
        "model": row.get("model_used") or "",
        "models": row.get("models_used") or "",
        "messages": int(number(row.get("messages"))),
        "cost_usd": round(number(row.get("cost_usd")), 4),
        "summary": row.get("summary") or "",
        "agent": whose[len(AGENT_MARK):] if whose.startswith(AGENT_MARK) else "",
    }


def turns_of(session: Session) -> dict:
    """How the turns of a conversation with an agent went: the log of that agent."""
    answers = [m.data for m in session.messages if m.role == "assistant" and isinstance(m.data, dict) and m.data.get("agent")]
    tools: dict[str, int] = {}
    for d in answers:
        used = d.get("tools_used") or []
        for t in (used if isinstance(used, list) else [used]):
            tools[str(t)] = tools.get(str(t), 0) + 1
    return {"turns": len(answers), "failed": sum(1 for d in answers if d.get("error")),
            "last_failed": bool(answers and answers[-1].get("error")),
            "seconds": round(sum(float(d.get("duration_ms") or 0) for d in answers) / 1000),
            "tools": sorted(tools, key=lambda t: -tools[t])}


async def listing(search: str = "", limit: int = 50, agent: str = "") -> list[dict]:
    """The sessions that can be opened again, the one last written to first.

    `agent` keeps the conversations with that agent ("any": with any), each with how its
    turns went.

    Only rows that name their session: the rows from before chats were saved as
    they go carry a summary and nothing to reopen. Raises db_api.DbError when
    Baserow refuses (a table without `session_id` and `updated_at` does).
    """
    wanted = {"session_id__not_empty": "1"}
    if agent:
        wanted["persona_name__contains"] = AGENT_MARK + ("" if agent == "any" else agent)
    rows = await db_api.query(TABLE, filter=wanted, order_by="-updated_at",
                              size=max(1, min(int(limit), 200)), search=search)
    out = [entry(r) for r in rows]
    if not agent:
        return out
    # "contains" also finds recherche-plus when recherche is asked for
    out = [e for e in out if e["agent"] and agent in ("any", e["agent"])]
    for e in out:
        session = find_quietly(e["session_id"])
        if session is not None:
            e.update(turns_of(session))
    return out
