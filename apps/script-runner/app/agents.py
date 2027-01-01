"""HTTP surface for the agent layer.

Thin on purpose: the CLI bridge lives in ``mora02_core.agents`` so that Pilot,
a later rollout script and the tests can all reach an agent without going
through HTTP. What is left here is what only a web layer can do -- turn a
request into arguments, and an error into a status code.

The first router in this service. main.py has grown past three thousand lines
with every endpoint inline; the agent layer will bring instances, a rollout and
a builder, and starting it in its own module keeps that growth out of there.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException
import httpx
from pydantic import BaseModel

from mcp_tools import (TOOLS, TurnBusy, begin_turn, checks_earlier, checks_since,
                       end_turn,
                       notes_earlier,
                       notes_since, open_notes, reviewed_this_turn,
                       single_source_notes, turn_progress, urls_since)
from mora02_core import auth, costs, pricing
from mora02_core.agents import AgentError, ask, calls, listing, session_key
from mora02_core.agents import models as gateway_models
from mora02_core.agents import deploy as deploy_mod
from mora02_core.agents.store import (LIMITS, NoRoot, NotFound, StoreError,
                                      about_texts, builtin_tools, effective_limits,
                                      instance_detail, is_local_model, iter_instances,
                                      load_manifest, mcp_tool_risk,
                                      roots, save_instance, save_skill, skill_detail,
                                      skills_catalog, trash_instance)
from mora02_core._common import get_logger

log = get_logger("agents")

# Full paths rather than a prefix. The prefix form needed a route literally
# spelled "s" to produce /agents, which reads as a typo to anyone who has not
# been told; with a third route arriving it stops being worth the cleverness.
router = APIRouter(tags=["agents"])

# The roster as the mounts hold it: the platform root (agents/ in the repo:
# skills, tools, the reception desk) and this installation's root (data/agents/:
# every agent). The gateway has its own idea of which agents exist (see
# /agents); this is the other half -- the label, icon and description a person
# needs, which the gateway never stores. Both roots come from the environment
# (MORA02_AGENTS_DIR, MORA02_AGENTS_LOCAL_DIR).
ROOTS = roots()
AGENTS_DIR = ROOTS.platform

# How long a turn may take, when the caller does not say and the agent's own
# manifest does not either. The bridge's own default was set when a turn was a
# question and an answer; a research turn that searches, reads four pages, notes
# and reviews legitimately runs minutes, and cutting it off at three looks
# exactly like a broken agent. An agent that needs longer says so in its
# agent.json rather than everyone waiting for the slowest.
_DEFAULT_TURN_TIMEOUT = 180

# One turn at a time. The MCP surface has ONE set of turn registers, because a
# JSON-RPC call from the gateway names no caller: a second turn starting while
# the first is still reading overwrites its budget, its session stamp and its
# start time, and none of it is visible afterwards (review 2, finding 1).
# Waiting is friendlier than refusing -- two browser tabs is a normal thing to
# do, and the second turn is merely slower -- but the wait is bounded, so a
# hung turn does not swallow every request behind it.
_TURN_LOCK = asyncio.Lock()



def _manifest(agent_id: str) -> dict:
    return load_manifest(agent_id, ROOTS)


def agent_timeout(manifest: dict) -> int:
    """Seconds this agent's turn may take. Takes the manifest, not the id: the
    route reads the file once and passes it on, rather than opening it again
    for each field it wants."""
    try:
        return int(manifest.get("timeout", _DEFAULT_TURN_TIMEOUT))
    except (ValueError, TypeError):
        return _DEFAULT_TURN_TIMEOUT


class AgentMessage(BaseModel):
    message: str
    # The Pilot conversation this turn belongs to. It becomes the OpenClaw
    # session key, so the same conversation keeps its thread across turns --
    # and across a rebuild of this container, because the mapping is computed
    # rather than remembered.
    conversation: str = "default"
    model: Optional[str] = None
    timeout: Optional[int] = None


@router.get("/agents")
async def get_agents():
    """List the agents the GATEWAY knows — the running truth, not the intent."""
    try:
        return {"agents": await listing()}
    except AgentError as e:
        raise HTTPException(status_code=502, detail=str(e))


# The endpoints below read and write files and never await anything. They are
# plain `def` on purpose: FastAPI runs those in its threadpool, whereas an
# `async def` doing file I/O runs ON the event loop and stalls every other
# request -- a chat turn included -- for as long as the disk takes.
@router.get("/agents/roster")
def get_roster(include_inactive: bool = False):
    """The agents as people see them: label, icon, colour, description.

    Read by looking, exactly as the rollout does — one folder under
    ``instances/`` is one agent, and its folder name is its id. Nothing
    enumerates them, so an agent created in the builder appears here without
    anything else being edited. That is the whole of increment 3.

    Only ``active`` agents are returned unless ``include_inactive`` is set --
    the builder asks for all of them, the chat never does. ``main`` never
    appears: it is the gateway's reception desk, not an agent (agents/gateway.json).
    """
    if ROOTS.local is None:
        # A 503 naming the mount rather than an empty list: "no agents" and
        # "the directory was never mounted" look identical to a UI, and only
        # one of them is something an operator can fix.
        raise HTTPException(
            status_code=503,
            detail="no installation root — is /opt/mora02/data/agents mounted and "
                   "MORA02_AGENTS_LOCAL_DIR set for this container?",
        )

    agents = []
    # No guard around iter_instances: a folder that cannot be an agent id is
    # skipped by the store and refused where it matters, at the rollout. The
    # chat's agent list is not the place to fail over someone else's typo.
    for folder in iter_instances(ROOTS):
        # The store's reader, not a second one: it answers {} for a manifest
        # that is missing or unreadable, which is the "hides itself, never the
        # others" rule this loop used to spell out again -- and a schema check
        # added there would never have reached this copy.
        data = load_manifest(folder.name, ROOTS)
        if not data:
            continue
        if not data.get("active", True) and not include_inactive:
            continue
        agents.append({
            "id": folder.name,
            "active": bool(data.get("active", True)),
            "model": data.get("model", ""),
            "label": data.get("label") or folder.name,
            "icon": data.get("icon", ""),
            "colour": data.get("colour", ""),
            "description": data.get("description", ""),
            "skills": data.get("skills", []),
            # What it may use, so a list of tools can say who uses each. The
            # word "unrestricted" stands for every tool there is.
            "tools": (data["tools"].get("allow", []) if isinstance(data.get("tools"), dict)
                      else data.get("tools", [])),
            "sort_order": data.get("sort_order", 100),
            # What a bare "/<agent>" should send. Empty for an agent that needs
            # a question; set for one whose first move is to ask one.
            "opening": data.get("opening", ""),
        })

    agents.sort(key=lambda a: (a["sort_order"], a["id"]))
    return {"agents": agents}


# ---------------------------------------------------------------------------
# The builder's half: what an agent may be made of, one agent in full, and the
# rollout. Everything below writes files into the mounted roster or talks to
# the gateway through the library; nothing here knows the folder layout.
# ---------------------------------------------------------------------------

def _store_error(e: StoreError) -> HTTPException:
    """One rule for every store failure, read off its kind.

    404 for something that is not there, 503 for a missing installation root
    (an operator's problem, not a caller's), 422 for everything the store
    refuses to store. The message is the store's own: it names the field and
    says what is wrong. This used to sniff the message text in one route and
    hard-code a different status in two others, so rewording a message moved a
    status code and a stray folder made the skill pages answer 404 (review 2,
    section D).
    """
    if isinstance(e, NotFound):
        code = 404
    elif isinstance(e, NoRoot):
        code = 503
    else:
        code = 422
    return HTTPException(status_code=code, detail=str(e))


# `openclaw models list` starts a node process inside the gateway, and the
# builder asks for it on every open. What it answers changes at a rollout and
# at nothing else, so it is remembered for a minute and dropped when we patch
# the config ourselves.
_MODELS_CACHE: dict = {"at": 0.0, "models": None}
_MODELS_TTL_S = 60


@router.get("/agents/models")
async def get_models():
    """The models the gateway will accept in an agent's `model` field."""
    fresh = (_MODELS_CACHE["models"] is not None
             and time.monotonic() - _MODELS_CACHE["at"] < _MODELS_TTL_S)
    if fresh:
        models = [dict(m) for m in _MODELS_CACHE["models"]]
    else:
        try:
            models = await gateway_models()
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"gateway model list unavailable: {e}")
        _MODELS_CACHE.update(at=time.monotonic(), models=[dict(m) for m in models])
    # The local entry's id is a port, not a weight (see _loaded_weights). What
    # a person choosing "local" is choosing is whatever llama-server has loaded
    # right now -- so that is what stands beside the entry, asked of the server.
    loaded = await _loaded_weights()
    for m in models:
        if m.get("local"):
            m["loaded"] = loaded
    return {"models": models}


@router.get("/agents/roots")
def get_roots():
    """Where things live, so the builder can say where an agent goes -- and say
    plainly when there is nowhere (no installation root mounted)."""
    return {"platform": str(ROOTS.platform),
            "local": str(ROOTS.local) if ROOTS.local else None,
            "can_create": ROOTS.local is not None}


@router.get("/agents/limits")
def get_limits():
    """The payload limits an agent may set: key, default, what it means, and the
    label and range of its slider in the builder.

    Served rather than repeated in the builder's JavaScript, which used to
    carry its own copy of the keys and its own help texts.
    """
    return {"limits": [{"key": k, **v} for k, v in LIMITS.items()]}


@router.get("/agents/skills")
def get_skills():
    try:
        about = about_texts(ROOTS)["skills"]
        # `does` is for people; `description` stays what the agent reads.
        return {"skills": [{**s, "does": (about.get(s.get("name")) or {}).get("does", "")}
                           for s in skills_catalog(ROOTS)]}
    except StoreError as e:
        raise _store_error(e)


@router.get("/agents/skills/{name}")
def get_skill(name: str):
    """One skill with its files, readable. What the agent reads, a person can."""
    try:
        return skill_detail(name, ROOTS)
    except StoreError as e:
        raise _store_error(e)


class SkillSave(BaseModel):
    # path inside the skill -> its text; a file not named is left alone
    files: Dict[str, str]


@router.put("/agents/skills/{name}")
def put_skill(name: str, req: SkillSave):
    """Write files of a skill. As with an agent, saving does not roll out."""
    try:
        return save_skill(name, req.files, ROOTS)
    except StoreError as e:
        raise _store_error(e)


def _for_people(entry: dict | None) -> dict:
    """The words a person reads: they stand on the card in place of the model's."""
    return {"what": entry["does"], "about": entry} if entry and entry.get("does") else {}


@router.get("/agents/tools/{tool_id}/calls")
def get_tool_calls(tool_id: str, limit: int = 12):
    """The newest calls of one tool: when, by which agent, with what, what came back."""
    name = tool_id.split("__", 1)[1] if "__" in tool_id else f"gateway:{tool_id}"
    return calls.recent(name, min(max(limit, 1), 100))


@router.get("/agents/tools")
def get_tools():
    """Every tool an allow list may name, with what each one does.

    Two sources, deliberately. The house's MCP tools come from the live server
    in this very process -- a tool added to mcp_tools.py is in the builder
    without a second edit. The gateway's own tools come from agents/tools.json,
    curated, because only a person can write what `exec` means for an agent.
    Ids are what the allow list wants: MCP tools carry the server prefix.
    """
    server = "mora02"
    try:
        servers = json.loads((AGENTS_DIR / "mcp.json").read_text(encoding="utf-8"))
        names = [k for k in servers if not k.startswith("_")]
        if names:
            server = names[0]
    except (OSError, ValueError):
        pass
    about = about_texts(ROOTS)["tools"]
    mcp = [{
        "id": f"{server}__{t['name']}",
        "risk": mcp_tool_risk(t["name"], ROOTS),
        "what": t.get("description", "")[:220],
        # In full for the page of one tool: what the agent is told about it,
        # and what it may hand in.
        "description": t.get("description", ""),
        "inputs": [{"name": k, "type": v.get("type", ""), "what": v.get("description", ""),
                    "required": k in (t.get("inputSchema", {}).get("required") or [])}
                   for k, v in (t.get("inputSchema", {}).get("properties") or {}).items()],
        "source": "mcp",
        **_for_people(about.get(t["name"])),
    } for t in TOOLS]
    builtin = [{**t, "source": "gateway",
                **_for_people(about.get(f"gateway:{t['id']}") or about.get(t["id"]))}
               for t in builtin_tools(ROOTS)]
    return {"tools": mcp + builtin}


def _deploy_status(res: dict) -> int:
    """502 when the gateway is the problem, 422 when the roster is.

    Read off the kind the library reports, not guessed from what happened to
    be in `drift`: a stopped container used to come back as 422, so the
    builder showed a roster validation error for an outage nobody could fix
    by editing an agent (review 2, finding 5).
    """
    return 502 if res.get("error_kind") == "gateway" else 422


@router.get("/agents/drift")
async def get_drift():
    """`agents-deploy.py --check` as a GET: what the rollout would change."""
    res = await asyncio.to_thread(deploy_mod.run, check=True, rt=ROOTS)
    if res["error"]:
        raise HTTPException(status_code=_deploy_status(res), detail=res["error"])
    return res


@router.post("/agents/deploy")
async def post_deploy(agent: Optional[str] = None):
    """Render the roster into the gateway. Returns what changed and whether it
    took; 502 when the gateway refused, 422 when the roster itself is unfit."""
    res = await asyncio.to_thread(deploy_mod.run, check=False, only=agent, rt=ROOTS)
    # A rollout is the only thing that changes what the gateway offers.
    _MODELS_CACHE.update(at=0.0, models=None)
    if res["error"]:
        raise HTTPException(status_code=_deploy_status(res), detail=res["error"])
    return res


@router.get("/agents/{agent_id}/detail")
def get_detail(agent_id: str):
    try:
        return instance_detail(agent_id, ROOTS)
    except StoreError as e:
        raise _store_error(e)


class AgentSave(BaseModel):
    manifest: dict
    soul: Optional[str] = None
    soul_shared_with: Optional[str] = None
    # TOOLS.md / USER.md / IDENTITY.md: absent = untouched, "" = removed.
    # Typed down to the value, so a null from a client that reads "absent" and
    # "empty" as the same thing is a 422 here rather than a half-written agent
    # further in. The store refuses it a second time, for callers with no
    # model in front of them.
    files: Optional[Dict[str, str]] = None


@router.put("/agents/{agent_id}")
def put_agent(agent_id: str, req: AgentSave):
    """Write one agent's folder. Saving does NOT roll out: the drift view shows
    what changed, and the person decides when the gateway follows. Two steps
    on purpose -- a form that deploys on every keystroke's save is a form that
    cannot be used to prepare anything."""
    try:
        return save_instance(agent_id, req.manifest, soul=req.soul,
                             soul_shared_with=req.soul_shared_with, files=req.files,
                             rt=ROOTS)
    except StoreError as e:
        raise _store_error(e)


@router.delete("/agents/{agent_id}")
def delete_agent(agent_id: str):
    """Move the folder to instances/.trash/. The gateway's copy goes at the next
    rollout, which reads the trash as the record of intent."""
    try:
        return trash_instance(agent_id, ROOTS)
    except StoreError as e:
        raise _store_error(e)


# Where llama.cpp answers. Same default as mora02_core.llm.models, and for the
# same reason: the container is called llama-server for every profile.
_QWEN_URL = auth.get("QWEN_URL", "http://llama-server:8080")


async def _loaded_weights() -> str:
    """Which model file is actually loaded, asked of the server itself.

    Why this exists at all. A local agent's `model` line reads
    "llama-local/current" and cannot say anything else: that is the id
    configured in the gateway's provider block, and an unconfigured one makes
    the agent fail to resolve. Meanwhile llama-server serves whatever GGUF is
    loaded and ignores the id in the request -- so the name in the manifest is
    a port, not a weight. Measured 2026-09-02: the manifest said qwen3-14b,
    llm-switch said qwen36-27b, and the server had Qwen3.6-27B.

    Asked of the server rather than read from llm-switch/current.json, because
    that file records what was REQUESTED. This reports what is LOADED, and the
    two can differ -- a switch that failed leaves the old weights answering
    under the new name.

    The wider point is the day's lesson. A model name nobody could check cost
    three research runs on a cloud model while everyone believed they were
    local. This puts the answer beside the answer.
    """
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{_QWEN_URL}/v1/models")
            data = r.json()["data"][0]
    except Exception:
        # Never delay or fail a turn over a label. Silence here reads as
        # "unknown" in the envelope, which is honest.
        return ""
    name = (data.get("id") or "").rsplit("/", 1)[-1]
    return name[:-5] if name.endswith(".gguf") else name


async def writing_model(agent_id: str) -> str:
    """The model behind the agent whose turn is running: the weights loaded, or the cloud model's
    name. Empty when nobody can say, which is better than a guess."""
    model = str((await asyncio.to_thread(_manifest, agent_id)).get("model") or "") if agent_id else ""
    return await _loaded_weights() if is_local_model(model) else model.rsplit("/", 1)[-1]


@router.get("/agent/progress")
async def get_agent_progress():
    """What the turn currently running has done so far.

    Polled by the Pilot while it waits. Deliberately a separate GET rather than
    a stream: the answer route is one request that takes minutes, and turning it
    into a stream would mean reshaping the gateway call underneath it. A poll
    reads registers that are already being kept, costs nothing on the model, and
    can be dropped without touching the turn.
    """
    return turn_progress()


@router.post("/agent/{agent_id}/message")
async def post_agent_message(agent_id: str, req: AgentMessage):
    """Run one turn and return the answer.

    502 rather than 500 on an AgentError: the failure is in the gateway
    container behind us, and saying so distinguishes "the agent could not
    answer" from "this service is broken".
    """
    # How much a tool may hand back per call belongs to the agent, not to the
    # module: a limit cut for a 32k window forces a large-context model into
    # five calls where one would do, and every call is a round trip.
    # Resolved through the store so a `same_as` reference lands here as the
    # other agent's numbers -- the coupling that keeps two comparable agents
    # comparable.
    # One read of the manifest for the whole turn, and off the event loop.
    # It used to be opened three times per turn (limits, timeout, model) plus
    # once more for a `same_as` reference, synchronously, inside an `async def`
    # -- so a chat turn stalled the loop that also serves the MCP calls that
    # same turn makes, and the progress poll beside it. Reading once also means
    # a save landing mid-turn cannot give one turn two different manifests.
    manifest = await asyncio.to_thread(_manifest, agent_id)
    limits = await asyncio.to_thread(effective_limits, manifest, ROOTS)
    # The notebook needs to know which conversation it belongs to. Computed the
    # same way the gateway session is, so a follow-up question finds what the
    # previous one wrote down -- the thread held, the notes did not.
    sess = session_key(agent_id, req.conversation or "")
    seconds = req.timeout or agent_timeout(manifest)
    try:
        await asyncio.wait_for(_TURN_LOCK.acquire(), timeout=seconds)
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=409,
            detail=f"another agent turn is still running; this one waited {seconds}s "
                   f"for it. Try again when it has finished.",
        )
    try:
        started = begin_turn(limits if isinstance(limits, dict) else None, session=sess, agent=agent_id)
    except TurnBusy as e:
        # The lock says otherwise, so this is a turn nobody is waiting for any
        # more -- an abandoned one whose registers were never released.
        _TURN_LOCK.release()
        raise HTTPException(status_code=409, detail=str(e))
    # Which weights llama-server holds does not depend on the turn, so the
    # question is asked WHILE the turn runs rather than after it. Awaited at
    # the tail, it added its two-second timeout to every local answer that had
    # already been produced.
    weights = (asyncio.create_task(_loaded_weights())
               if is_local_model(str(manifest.get("model") or "")) else None)
    try:
        result = await ask(
            agent_id,
            req.message,
            conversation=req.conversation,
            model=req.model,
            timeout=seconds,
        )
    except AgentError as e:
        log.warning("agent %s failed: %s", agent_id, e)
        if weights is not None:
            weights.cancel()
        raise HTTPException(status_code=502, detail=str(e))
    finally:
        # Every exit, so a failed turn stops reporting itself as running.
        end_turn()
        _TURN_LOCK.release()

    # The house's own tools record each call themselves (mcp_tools). Of the gateway's we
    # learn only that they were used, not with what.
    for used in sorted({str(u) for u in result.get("tools_used") or [] if "__" not in str(u)}):
        await asyncio.to_thread(calls.record, f"gateway:{used}", agent=agent_id)

    # What the web tools really touched during this turn. Not decoration: a
    # citation that is not in `sources.read` was not read, and that is a fact
    # about the answer which the answer itself cannot be trusted to report.
    result["sources"] = urls_since(started)
    # The notes the agent took while reading. Held beside the answer on purpose:
    # a restriction that is in the notes and NOT in the answer is the failure
    # this whole stage exists to catch, and it is only visible if both are shown.
    notes = notes_since(started)
    result["notes"] = notes
    result["notes_with_limit"] = sum(1 for n in notes if n.get("restriction"))
    # Did it look at its own notes before composing? Notes taken and never
    # re-read is the measured failure one step on: the coffee-machine answer
    # named a different winner than its own note did.
    result["notes_reviewed"] = reviewed_this_turn()
    # Which weights actually answered. For a cloud model the reported name IS
    # the model; for a local one it is the name of a port, so the server is
    # asked. Reported on every turn rather than only for local ones, because
    # "which model was that" is the question, not "was it local".
    # Locality is decided by the MANIFEST, never by what the gateway reports
    # back. Measured within an hour of writing this: OpenClaw returns the bare
    # id ("claude-sonnet-4-6", "qwen3-14b") with no provider prefix, so a test
    # for a missing slash called a cloud turn local and printed the local
    # weights under a Sonnet answer -- the very confusion this field exists to
    # end. The manifest carries the full "anthropic/..." or "llama-local/..."
    # string and is right here already.
    declared = str(manifest.get("model") or "")
    reported = str(result.get("model") or "")
    result["model_declared"] = declared or reported
    if weights is not None:
        result["model_real"] = (await weights) or declared
    else:
        result["model_real"] = reported or declared
    # Carried across from earlier questions in the same conversation. Reported
    # separately from `notes`: what stands beside THIS answer is what was read
    # for it, and what merely still applies is a different claim.
    result["notes_carried"] = len(notes_earlier(sess, started))
    result["checks_carried"] = len(checks_earlier(sess, started))

    # Step 4 of the method, made visible whether or not the agent mentions it.
    # This is the whole point of the block: the two runs that missed the answer
    # both NAMED the gap in their notes and then walked past it, and nothing in
    # the output said so -- the report simply read as finished. So the envelope
    # states it instead. `checks` is what was verified at a source and what came
    # back; `open` is what the notes themselves flag as unestablished; and
    # `open_unchecked` is the difference -- the ones no `verify` call closed.
    #
    # WHAT THIS DOES NOT KNOW, and what its first real run taught: it never
    # reads the answer. Measured 2026-09-02, the ComfyUI turn -- one open point
    # was flagged here while the report had declared it in plain words ("Hinweis
    # zur Lücke: ... habe ich nicht direkt an der offiziellen WHL-Index-Seite
    # geprüft"), which is the second of the two legitimate endings. The agent
    # behaved better than the display credited it for.
    #
    # So this counts ONE thing: open points that were not verified at a source.
    # Whether the report declared them is a different question, and a crude word
    # match against the answer would answer it wrongly in the direction that
    # matters -- a false "declared" would hide exactly the case this was built
    # to catch. Left unmeasured on purpose until a run shows a point genuinely
    # passed over in silence, so the detector can be built against a real one.
    #
    # Zero is a legitimate value everywhere here. A turn that verified nothing
    # because nothing load-bearing was in doubt is fine. What is no longer
    # possible is for that to be indistinguishable from a turn that had three
    # open figures and said nothing.
    checks = checks_since(started)
    offen = open_notes(notes)
    closed = {(c.get("claim") or "")[:60] for c in checks}
    result["checks"] = checks
    result["checks_confirmed"] = sum(1 for c in checks
                                     if c.get("result") == "confirmed")
    result["open_points"] = offen
    result["open_unchecked"] = [o for o in offen
                                if (o.get("claim") or "")[:60] not in closed]
    # Weaker signal, shown separately so the strong warning stays strong: a
    # figure resting on one host that no verify call touched. Candidates, not
    # faults -- but this is the class the Blender turn's one real error fell
    # into, and nothing in the output had named it.
    _solo = single_source_notes(notes)
    result["one_source_family"] = _solo["one_family"]
    result["single_source_unchecked"] = [
        n for n in _solo["candidates"]
        if (n.get("claim") or "")[:60] not in closed
        and (n.get("claim") or "")[:60] not in {o.get("claim", "")[:60] for o in offen}
    ]

    # Price the reported usage. A floor, not a total -- openclaw reports the
    # last model call of the turn, and a research turn makes many. Said out
    # loud in the field name rather than left for someone to discover on an
    # invoice.
    usd = pricing.usd_last_call(
        result.get("model"),
        tokens_in=result.get("usage_in"),
        tokens_out=result.get("usage_out"),
        tokens_cache_read=result.get("usage_cache_read"),
    )
    if declared.startswith("anthropic/"):
        # The gateway counts out the last model call of the turn only: the least it cost.
        costs.book("anthropic", reported or declared, {
            "token_in": result.get("usage_in"), "token_out": result.get("usage_out"),
            "token_cache_read": result.get("usage_cache_read"),
        }, kind="text", partial=True, who={"origin": "agent", "agent_id": agent_id,
                                           "session_id": req.conversation, "op": "agent.message"})
    if usd is not None:
        result["cost_usd_last_call"] = round(usd, 4)
        result["cost_eur_last_call"] = round(pricing.to_eur(usd) or 0, 4)

    log.info(
        "agent %s answered in %sms with %s tool call(s) %s, read %s page(s) (session %s)",
        agent_id, result.get("duration_ms"), result.get("tool_calls"),
        result.get("tools_used"), result["sources"]["read_count"],
        result.get("session_key"),
    )
    if result["open_unchecked"]:
        # Says only what it knows. Whether the report declared the point is not
        # measured here -- see the note above.
        log.warning("agent %s left %s open point(s) unverified at a source",
                    agent_id, len(result["open_unchecked"]))
    if result["sources"]["read_count"] and not notes:
        # Not an error, but the exact shape of the failure that was measured:
        # pages read, nothing written down, restrictions lost on the way out.
        log.warning("agent %s read %s page(s) and took no notes",
                    agent_id, result["sources"]["read_count"])
    return result
