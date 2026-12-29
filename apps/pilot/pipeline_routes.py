"""The HITL inbox (ADR-022, building block 2b): start a pipeline through
script-runner, file a pause at a gate as an inbox item, list and resolve
those items. The name carries the _routes suffix because `pipelines` is
what script-runner calls its counterpart and the two must not be confused.

Split out of app.py in September 2026 (ADR-031).
"""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import inbox_store
from config import settings

router = APIRouter()


# Pilot is the human-decision surface for paused pipelines, and stays socket-free:
# the lobster run/resume runs in script-runner (which holds the docker socket,
# ADR-020). Pilot proxies there, persists the pending decision in inbox_store,
# and lists/resolves it for the UI. Inbox entry = the gate payload (prompt +
# response schema + subject context) plus the resume_token.

async def _script_runner_pipeline(path: str, payload: dict) -> dict:
    """POST to script-runner's /pipeline/* and return the parsed JSON result."""
    import httpx
    # A run is answered when it has ended or paused, and a media step takes
    # minutes: at 120 s a video came back as a 502 while it was still being
    # made. Same waiting as the /sr proxy - only the connect fails fast.
    timeout = httpx.Timeout(connect=5.0, read=6 * 3600.0, write=120.0, pool=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(f"{settings.script_runner_url}{path}", json=payload)
        if resp.status_code >= 400:
            # raise_for_status() dropped the body, which is where script-runner
            # puts the validation message (review 5, B9)
            raise RuntimeError(f"script-runner {resp.status_code}: {resp.text[:500]}")
        return resp.json()


def _inbox_item_from_result(result: dict, *, title: str, pipeline_path: str) -> dict:
    """Build the inbox payload from a paused pipeline result."""
    gate = result.get("requires_input") or result.get("requires_approval") or {}
    return {
        "title": title,
        "pipeline_path": pipeline_path,
        "resume_token": result["resume_token"],
        "gate_type": "input" if result.get("requires_input") else "approval",
        "prompt": gate.get("prompt"),
        "response_schema": gate.get("responseSchema"),
        "subject": gate.get("subject"),
        # Carried so the decision can be logged against the right run when the
        # human finally clicks — the resume token alone does not identify it.
        "run_id": result.get("run_id"),
    }


@router.post("/pipeline/run")
async def pipeline_run(request: Request):
    """Start a HITL pipeline. If it pauses at a gate, file it in the inbox."""
    body = await request.json()
    pipeline_path = body.get("pipeline_path")
    name = body.get("name")
    spec = body.get("spec")
    # Three entry shapes: a pre-compiled .lobster path, a named library flow, or an
    # inline spec (what the FLOWS builder sends, so a run can use the state in the
    # editor without saving first). Either way, a pause at a gate is filed into the
    # inbox HERE — that is the reason every caller routes through Pilot instead of
    # calling script-runner's run-spec directly.
    if pipeline_path:
        endpoint, payload = "/pipeline/run", {"pipeline_path": pipeline_path}
        title_default = Path(pipeline_path).stem
        origin = pipeline_path
    elif name:
        endpoint, payload = "/pipeline/run-spec", {"name": name}
        title_default = name
        origin = name
    elif spec:
        endpoint, payload = "/pipeline/run-spec", {"spec": spec}
        title_default = (spec.get("name") if isinstance(spec, dict) else None) or "Flow"
        origin = title_default
    else:
        return JSONResponse(
            status_code=400, content={"error": "pipeline_path, name or spec required"}
        )
    if body.get("args") is not None:
        payload["args"] = body["args"]
    # The caller's own id for the run (the chat names its runs to be able to cancel them
    # while this call is still waiting); only a spec or a named flow starts a new run.
    if body.get("run_id") and endpoint == "/pipeline/run-spec":
        payload["run_id"] = body["run_id"]
    # A command given in a chat is a run as well; its costs name the chat.
    if body.get("session_id") and endpoint == "/pipeline/run-spec":
        payload.update(trigger="command", session_id=body["session_id"])
    try:
        result = await _script_runner_pipeline(endpoint, payload)
    except Exception as e:
        return JSONResponse(status_code=502, content={"error": f"script-runner: {e}"})

    inbox_item = None
    if result.get("is_paused") and result.get("resume_token"):
        inbox_item = inbox_store.add(_inbox_item_from_result(
            result,
            title=body.get("title") or title_default,
            pipeline_path=origin,
        ))
    return {"result": result, "inbox_item": inbox_item}


@router.get("/inbox")
async def inbox_list():
    """List pending HITL decisions for the inbox UI."""
    return {"items": inbox_store.list_pending()}


@router.post("/inbox/{item_id}/resolve")
async def inbox_resolve(item_id: str, request: Request):
    """Resolve a pending decision: resume the pipeline, then update or clear it."""
    item = inbox_store.get(item_id)
    if item is None or item.get("status") != "pending":
        return JSONResponse(status_code=404, content={"error": "inbox item not found"})
    body = await request.json()
    payload: dict = {"token": item["resume_token"]}
    if item.get("run_id"):
        payload["run_id"] = item["run_id"]
    if isinstance(body.get("text"), str) and item.get("run_id"):
        payload["text"] = body["text"]   # the reviewed text, corrected by the person who says yes
    if body.get("cancel"):
        payload["cancel"] = True
    elif body.get("response") is not None:
        payload["response"] = body["response"]
        # Resume the (possibly long) tail detached so the click doesn't block; a
        # further gate is re-filed via /inbox/refile.
        payload["background"] = True
    elif body.get("approve") is not None:
        payload["approve"] = bool(body["approve"])
        payload["background"] = True
    else:
        return JSONResponse(status_code=400, content={"error": "need response, approve, or cancel"})

    try:
        result = await _script_runner_pipeline("/pipeline/resume", payload)
    except Exception as e:
        return JSONResponse(status_code=502, content={"error": f"script-runner: {e}"})

    if result.get("is_paused") and result.get("resume_token"):
        # Multi-gate pipeline: another decision is needed — keep the item, new token.
        inbox_store.update(item_id, **_inbox_item_from_result(
            result, title=item.get("title"), pipeline_path=item.get("pipeline_path"),
        ))
    elif result.get("ok"):
        inbox_store.remove(item_id)
    # On a workflow runtime error (ok=False, not paused) we keep the item so the
    # user can see the error and cancel it; the error travels in `result`.
    return {"result": result}


@router.post("/inbox/refile")
async def inbox_refile(request: Request):
    """Re-file a further gate into the inbox — called by script-runner when a
    backgrounded resume pauses again at a gate. Body = the paused result dict."""
    result = await request.json()
    item = None
    if result.get("is_paused") and result.get("resume_token"):
        item = inbox_store.add(_inbox_item_from_result(
            result, title=result.get("pipeline") or "Pipeline", pipeline_path="",
        ))
    return {"inbox_item": item}
