"""Pipelines: run, re-run and resume a flow; the flow library; the runs view.

Split out of main.py in September 2026. Relay for the headless HITL pipeline
runtime (ADR-022): script-runner holds the docker socket (ADR-020), so it is
the executor -- it calls mora02_core.pipeline, which runs `docker exec
mora02-openclaw lobster run|resume`. Pilot stays socket-free and drives HITL
through these routes: run a flow, then resume it once a human has decided in
the Pilot inbox. The individual step verbs are in steps.py. Same shape as the
other routers main.py includes.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from mora02_core import assets as asset_refs
from mora02_core.pipeline import origin as pipeline_origin
from mora02_core.pipeline import runstate as pipeline_runstate
from mora02_core.pipeline import (
    PipelineError,
    gate_text,
    is_failure,
    new_batch_id,
    read_batch_index,
    report_run_failure,
    write_batch_index,
    rerun_pipeline_spec,
    run_pipeline_batch,
    resume_pipeline,
    run_pipeline,
    run_pipeline_spec,
    cancel as pipeline_cancel,
    runbucket as pipeline_runbucket,
    runlog as pipeline_runlog,
    spec as pipeline_spec,
    vocab as pipeline_vocab,
)
from runtime import _checked_run_id, _FLOW_NAME_RE, _log

# where ComfyUI answers from inside the network (the same switch the generator reads)
_COMFYUI_URL = os.environ.get("COMFYUI_URL", "http://comfyui:8188").rstrip("/")

router = APIRouter()

class PipelineRunRequest(BaseModel):
    pipeline_path: str            # container path to the .lobster workflow file
    args: Optional[dict] = None   # optional --args-json payload
    runner: Optional[str] = None  # override MORA02_PIPELINE_RUNNER (default lobster)


class PipelineRerunRequest(BaseModel):
    """Re-run only what a change made stale, replaying the rest of an earlier run."""
    source_run_id: str              # the run whose stored outputs get replayed
    changed: list[str]              # compiled step ids the user touched
    overrides: Optional[dict] = None  # {step_id: {param: value}} applied before compiling
    spec: Optional[dict] = None     # a spec that may DIFFER from the one that ran
    args: Optional[dict] = None
    runner: Optional[str] = None
    trigger: str = "manual"         # who started it: manual | scheduled | agent | ...


class PipelineResumeRequest(BaseModel):
    token: str                      # resumeToken handed back by a paused run
    response: Optional[dict] = None # structured answer for an input: gate
    approve: Optional[bool] = None  # yes/no for an approval: gate
    cancel: bool = False            # cancel the workflow instead of continuing
    runner: Optional[str] = None
    background: bool = False        # fire-and-forget: resume runs the (possibly long)
                                    # remaining tail without blocking the HTTP call
    run_id: Optional[str] = None    # the run this decision belongs to, so it lands in
                                    # the run log (the resume token does not carry it)
    text: Optional[str] = None      # with a yes: the reviewed text as the person corrected it


def _recover_run_spec(source_run_id: str) -> dict:
    """The spec a past run recorded, or a 404/409 saying which is missing.

    Two endpoints did this lookup and told the two failures apart differently:
    /pipeline/rerun distinguished "there is no such run" from "the run predates
    spec recording", /pipeline/rerun-plan collapsed both into the second — so a
    typo'd run id was diagnosed as an old run (review 3, 2026-09-04).
    """
    events = pipeline_runlog.read_events(_checked_run_id(source_run_id, "source_run_id"))
    start = pipeline_runlog.start_of(events)
    if start is None:
        raise HTTPException(status_code=404, detail=f"no run log for {source_run_id!r}")
    spec = start.get("spec")
    if spec is None:
        raise HTTPException(
            status_code=409,
            detail=f"run {source_run_id!r} predates spec recording — "
                   "pass 'spec' explicitly to re-run it",
        )
    return spec


def _pipeline_result_to_dict(res) -> dict:
    """Flatten a PipelineResult for the JSON response (Pilot reads this verbatim).

    The shape lives on the dataclass; this name stays because six call sites
    use it.
    """
    return res.to_dict()


@router.post("/pipeline/run")
async def pipeline_run(req: PipelineRunRequest):
    """Start a HITL workflow headlessly. May pause at a gate (status needs_input)."""
    if not req.pipeline_path.endswith(".lobster"):
        raise HTTPException(status_code=400, detail="pipeline_path must be a .lobster file")
    try:
        res = await run_pipeline(req.pipeline_path, args=req.args, runner=req.runner)
    except PipelineError as e:
        # Transport failure (runner unreachable / no envelope) — not a workflow error.
        raise HTTPException(status_code=502, detail=f"pipeline runner error: {e}")
    return _pipeline_result_to_dict(res)


class PipelineRunSpecRequest(BaseModel):
    name: Optional[str] = None    # a tracked spec under pipelines/specs/ (no extension needed)
    spec: Optional[dict] = None   # an inline spec dict (e.g. from an authoring front-end)
    args: Optional[dict] = None   # variable inputs for the run
    runner: Optional[str] = None
    trigger: str = "manual"       # recorded in the run log: manual | scheduled | agent | command
    session_id: Optional[str] = None   # the chat a command was given in
    # The id the caller gives this run, where it has to reach it while it is under way
    # (to cancel it): the call only answers when the run is over. Must be new.
    run_id: Optional[str] = None


def _spec_target(req) -> "dict | str":
    """The spec a run request names: an inline dict, or the file a name resolves to."""
    if req.spec is not None:
        # Second door for the same rule as on save: write the implicit wiring
        # down. The builder runs the editor's stack WITHOUT saving it first, so
        # materialising only on save would leave the commonest path implicit -
        # and the spec recorded in the run log (which a partial re-run later
        # reads back) would not say what actually ran.
        try:
            return pipeline_spec.materialize_wiring(req.spec)
        except PipelineError as e:
            # materialize parses the spec, so a bad name or shape surfaces HERE,
            # before the run's own try - uncaught it was a bare 500 with no reason.
            raise HTTPException(status_code=400, detail=f"pipeline spec error: {e}")
    if req.name:
        # The same pattern the flow-library endpoints apply to a name before
        # they build a path from it (review 3).
        stem = req.name[:-len(Path(req.name).suffix)] if Path(req.name).suffix else req.name
        if not _FLOW_NAME_RE.fullmatch(stem):
            raise HTTPException(status_code=422, detail=f"name: {req.name!r} is not a flow name")
        found = pipeline_spec.resolve_spec_path(req.name)
        if found is None:
            raise HTTPException(status_code=404, detail=f"no spec named {req.name!r} in the library")
        return str(found)
    raise HTTPException(status_code=400, detail="provide either 'spec' (inline) or 'name'")


class PipelineBatchRequest(BaseModel):
    name: Optional[str] = None      # a flow from the library ...
    spec: Optional[dict] = None     # ... or an inline spec
    arg_sets: list[dict]            # one entry per run; {} for a run without arguments
    runner: Optional[str] = None
    trigger: str = "manual"


_bg_batches: set = set()


async def _file_gate(res) -> None:
    """A batch run that pauses goes to the Pilot inbox, like a resumed one does."""
    d = _pipeline_result_to_dict(res)
    if not (d.get("is_paused") and d.get("resume_token")):
        return
    async with httpx.AsyncClient(timeout=10.0) as c:
        r = await c.post(f"{_PILOT_URL}/inbox/refile", json=d, headers=_PILOT_HEADERS)
    if r.status_code >= 400:
        raise RuntimeError(f"the inbox answered HTTP {r.status_code}")


@router.post("/pipeline/run-batch")
async def pipeline_run_batch(req: PipelineBatchRequest):
    """Start one flow once per argument set, in the background; answer at once.

    Ten runs of a clip flow are ten times a minute or more, so the HTTP call
    does not wait: it hands back the batch id, the runs start one after the
    other, and GET /pipeline/batch/{id} shows how far they got. Every run is
    a normal run with its own log, marked with the batch. A run that pauses
    at a gate is filed into the inbox; the batch goes on.
    """
    if not req.arg_sets:
        raise HTTPException(status_code=400, detail="arg_sets must hold at least one entry")
    if len(req.arg_sets) > 100:
        raise HTTPException(status_code=422, detail="at most 100 argument sets per batch")
    target = _spec_target(req)
    # Checked BEFORE answering "started": a spec that cannot compile failed
    # every set in the background and the status route answered zeros for
    # ever, indistinguishable from "not yet started" (review 4).
    data = target if isinstance(target, dict) else json.loads(Path(target).read_text(encoding="utf-8"))
    problems, _ = pipeline_spec.check_flow(data)
    if problems:
        raise HTTPException(status_code=422, detail="invalid spec: " + "; ".join(problems))
    bid = new_batch_id()
    # The index exists before the answer leaves, so a status call that races
    # the background task finds the batch rather than nothing.
    write_batch_index(bid, {"batch_id": bid, "pipeline": data.get("name"), "trigger": req.trigger,
                            "size": len(req.arg_sets), "started": None, "finished": None, "runs": []})
    task = asyncio.create_task(run_pipeline_batch(
        target, req.arg_sets, runner=req.runner, trigger=req.trigger, batch_id=bid,
        on_result=_file_gate,
    ))
    _bg_batches.add(task)
    task.add_done_callback(_bg_batches.discard)
    return {"ok": True, "batch_id": bid, "size": len(req.arg_sets), "status": "started"}


def _run_summary(run_id: str) -> dict:
    """What a run's own log says about it: steps done, fate, paused, failed."""
    events = _read_run_events(run_id) or []
    result = pipeline_runlog.last_result(events)
    steps = [e for e in events if e.get("kind") == "step"]
    return {
        "steps_done": len(steps),
        "result": result.get("status") if result else None,
        "paused": bool(result and result.get("is_paused")),
        "failed": any(s.get("status") == "failed" for s in steps)
                  or (bool(result) and is_failure(result.get("status"), result.get("ok"))),
    }


def _batch_status(batch_id: str) -> dict:
    """The batch's own index, each run enriched from its log.

    The index is written by the batch runner as it goes (review 4): it holds
    the sets that failed before a run existed, and it spares this route a
    scan of every log on disk. A batch from before the index is rebuilt from
    the logs, as it was.
    """
    index = read_batch_index(batch_id)
    runs: list = []
    if index is not None:
        for r in index.get("runs", []):
            entry = {"run_id": r.get("run_id"), "index": r.get("index"), "size": index.get("size"),
                     "args": r.get("args"), "error": r.get("error")}
            if r.get("run_id"):
                entry.update(_run_summary(r["run_id"]))
            else:
                entry.update(steps_done=0, result="error", paused=False, failed=True)
            runs.append(entry)
        size = index.get("size") or 0
        finished = index.get("finished")
    else:
        d = pipeline_runlog.log_dir()
        for p in Path(d).glob("*.jsonl"):
            events = _read_run_events(p.stem) or []
            start = pipeline_runlog.start_of(events)
            if not start or (start.get("batch") or {}).get("id") != batch_id:
                continue
            runs.append({"run_id": p.stem, "index": start["batch"].get("index"),
                         "size": start["batch"].get("size"), "args": start.get("args"),
                         **_run_summary(p.stem)})
        size = max((r.get("size") or 0 for r in runs), default=0)
        finished = None
    runs.sort(key=lambda r: r.get("index") or 0)
    return {
        "ok": True,
        "batch_id": batch_id,
        "pipeline": (index or {}).get("pipeline"),
        "started": len(runs),
        "size": size,
        "finished": finished,
        "done": sum(1 for r in runs if r["result"] == "ok"),
        "paused": sum(1 for r in runs if r["paused"]),
        "failed": sum(1 for r in runs if r["failed"]),
        "runs": runs,
    }


@router.get("/pipeline/batch/{batch_id}")
async def pipeline_batch_status(batch_id: str):
    """How far a batch got: its runs, each with steps done and its fate."""
    if not batch_id.startswith("batch_"):
        raise HTTPException(status_code=422, detail="not a batch id")
    _checked_run_id(batch_id[len("batch_"):], "batch_id")
    return await asyncio.to_thread(_batch_status, batch_id)


@router.post("/pipeline/run-spec")
async def pipeline_run_spec(req: PipelineRunSpecRequest):
    """Compile a mora02 pipeline spec to .lobster and run it (may pause at a gate).

    Pass exactly one of: ``spec`` (an inline spec dict) or ``name`` (a tracked spec
    file in pipelines/specs/, with or without extension). This is the trigger that
    drives the whole spec → compile → run → run-log chain; the compiled .lobster is
    written to the OpenClaw workspace and left for inspection.
    """
    target = _spec_target(req)
    try:
        res = await run_pipeline_spec(target, args=req.args, runner=req.runner,
                                      trigger=req.trigger, session_id=req.session_id,
                                      run_id=_checked_run_id(req.run_id) if req.run_id else None)
    except PipelineError as e:
        # Covers compile errors (bad spec / unknown or planned op) and runner transport.
        raise HTTPException(status_code=400, detail=f"pipeline spec error: {e}")
    return _pipeline_result_to_dict(res)


@router.post("/pipeline/run/{run_id}/cancel")
async def pipeline_run_cancel(run_id: str):
    """Stop a run that is under way (mora02_core.pipeline.cancel).

    The step that runs now is cancelled and no further one is let in; the run's
    state reads "cancelled" from then on. A step on the GPU has handed its work to
    ComfyUI, which would compute it to the end: ComfyUI is interrupted as well.
    That interrupt stops whatever ComfyUI computes at this moment - with two runs
    on the GPU at once it can hit the other one's job (one GPU, one queue: rare).
    Work a step gave to a thread (a clip's encode) ends on its own, in seconds."""
    _checked_run_id(run_id)
    if not await asyncio.to_thread(pipeline_runlog.has_log, run_id):
        raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
    was = pipeline_cancel.request(run_id)
    interrupted = None
    op = pipeline_vocab.get_op(was["op"]) if was.get("op") else None
    if op is not None and op.runs_on == "local-gpu":
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(f"{_COMFYUI_URL}/interrupt")
            interrupted = resp.status_code < 400
        except httpx.HTTPError as e:
            _log.warning("cancel of run %s: ComfyUI interrupt failed: %r", run_id, e)
            interrupted = False
    return {"ok": True, **was, "comfyui_interrupted": interrupted}


@router.post("/pipeline/rerun")
async def pipeline_rerun(req: PipelineRerunRequest):
    """Re-run a flow partially: recompute what changed, replay the rest.

    Without ``spec`` the one the source run RECORDED is used — not the library
    file, which may have been edited since, and which never existed for a flow
    sent straight from the builder. Passing ``spec`` explicitly is what makes a
    revision possible: hand in a spec with an extra edit step and the unchanged
    parts still come from the earlier run.
    """
    spec = req.spec
    if spec is None:
        spec = await asyncio.to_thread(_recover_run_spec, req.source_run_id)
    try:
        res = await rerun_pipeline_spec(
            spec, source_run_id=req.source_run_id, changed=req.changed,
            overrides=req.overrides, args=req.args, runner=req.runner,
            trigger=req.trigger,
        )
    except PipelineError as e:
        raise HTTPException(status_code=400, detail=f"pipeline rerun error: {e}")
    return _pipeline_result_to_dict(res)


@router.post("/pipeline/rerun-plan")
async def pipeline_rerun_plan(req: PipelineRerunRequest):
    """What a re-run WOULD do — same inputs, nothing executed.

    The honest thing to show before spending GPU minutes: which steps come back
    from the earlier run, which are recomputed, and which approvals stand.
    """
    spec = req.spec
    if spec is None:
        spec = await asyncio.to_thread(_recover_run_spec, req.source_run_id)
    try:
        plan = pipeline_spec.plan_rerun(spec, req.changed)
    except PipelineError as e:
        raise HTTPException(status_code=400, detail=f"invalid spec: {e}")
    return {
        "redo": plan.redo,
        "reuse": plan.reuse,
        "gates_needed": plan.gates_needed,
        "saved_steps": len(plan.reuse),
    }


@router.get("/pipeline/flows")
async def pipeline_flows():
    """The flow LIBRARY — the named flows under pipelines/specs/.

    Each entry is a saved pipeline spec (name + steps). Consumed by the /flow
    authoring tool to offer a picker and to load a flow by name.
    """
    flows = [
        {
            "name": data.get("name") or path.stem,
            "file": path.stem,
            "description": data.get("description", ""),
            "tags": data.get("tags", []),
            "updated": data.get("updated", ""),
            "steps": len(data.get("steps", [])),
            "source": pipeline_spec.spec_source(path),
        }
        for path, data in await asyncio.to_thread(pipeline_spec.list_specs)
    ]
    return {"flows": flows}


@router.get("/pipeline/flow/{name}")
async def pipeline_flow(name: str):
    """Return one named flow spec (matched by spec name or filename stem)."""
    for p, spec in await asyncio.to_thread(pipeline_spec.list_specs):
        if spec.get("name") == name or p.stem == name:
            return spec
    raise HTTPException(status_code=404, detail=f"flow {name!r} not found")


# A flow name doubles as its file name, so it has to survive both a file system
# and a URL. The authoring UI slugifies before it posts; this is the guard for
# every other caller.


@router.post("/pipeline/flow/{name}")
async def pipeline_flow_save(name: str, request: Request, overwrite: bool = False):
    """Save an authored flow to this installation's library (pipelines/local/specs/).

    Body = the whole spec: metadata (description, tags) plus steps. The checks,
    the wiring materialisation and the write are the library's (save_flow), the
    same path the MCP flow_save tool takes; this route only maps its refusals
    onto status codes.
    """
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="body must be JSON")
    try:
        # In a thread: it parses, checks and writes a file.
        out = await asyncio.to_thread(pipeline_spec.save_flow, name, data, overwrite=overwrite)
    except pipeline_spec.BadFlowName as e:
        raise HTTPException(status_code=400, detail=str(e))
    except pipeline_spec.FlowExists as e:
        raise HTTPException(status_code=409, detail=str(e))
    except PipelineError as e:
        raise HTTPException(status_code=422, detail=str(e))
    _log.info("flow saved: %s (%d steps, overwrite=%s)", name, out["steps"], out["replaced"])
    return out


@router.delete("/pipeline/flow/{name}")
async def pipeline_flow_delete(name: str):
    """Delete a saved flow.

    The same name rule as the save endpoint guards this one: it allows no dots
    and no slashes, so a traversal like ``../../etc/x`` is rejected before any
    path is built. The authoring UI asks the human first; this endpoint does not.
    """
    if not _FLOW_NAME_RE.fullmatch(name):
        raise HTTPException(
            status_code=400,
            detail="flow name must be 2-64 chars of lowercase letters, digits and dashes",
        )
    target = pipeline_spec.local_specs_dir() / f"{name}.json"
    if not target.is_file():
        if (pipeline_spec.specs_dir() / f"{name}.json").is_file():
            # Shipped with the platform: not this endpoint's to remove. Deleting
            # it here would come back with the next checkout anyway.
            raise HTTPException(
                status_code=403,
                detail=f"flow {name!r} is shipped with the platform - remove it through git, "
                       "or save a local flow of the same name to shadow it",
            )
        raise HTTPException(status_code=404, detail=f"flow {name!r} not found")
    try:
        target.unlink()
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"could not delete: {e}")
    _log.info("flow deleted: %s", name)
    return {"ok": True, "name": name, "deleted": True}


def _read_run_events(run_id: str):
    """A run's events, or None when it has no log - the library's reader, with
    the one difference the routes need: a missing run is a 404, not an empty
    run. This used to be a copy of the reader with its own path building."""
    if not pipeline_runlog.has_log(run_id):
        return None
    return pipeline_runlog.read_events(run_id)


@router.get("/assets/origin")
async def asset_origin(path: str):
    """What is known about how a file was made: run, flow, model, cost. {} when nothing is.

    ``path`` is the file's path on the asset server, e.g. /comfyui/wip/img_1.png.
    """
    try:
        ref = asset_refs.ref_for_url_path(path)
        if ref is None or not asset_refs.resolve_ref(ref).is_file():
            return {}
        return await asyncio.to_thread(pipeline_origin.origin, ref)
    except asset_refs.AssetRefError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/pipeline/runs")
async def pipeline_runs():
    """List recent pipeline runs (newest first) for the Runs view — a summary per run."""
    d = pipeline_runlog.log_dir()
    runs = []

    def _scan() -> list:
        try:
            return sorted(Path(d).glob("*.jsonl"),
                          key=lambda p: p.stat().st_mtime, reverse=True)[:40]
        except OSError:
            return []

    files = await asyncio.to_thread(_scan)
    for p in files:
        events = await asyncio.to_thread(_read_run_events, p.stem) or []
        start = pipeline_runlog.start_of(events) or {}
        steps = [e for e in events if e.get("kind") == "step"]
        result = pipeline_runlog.last_result(events)
        last = steps[-1] if steps else None
        # State comes from the events, not from the file's mtime: the old
        # "touched in the last 90 s" guess called a three-minute image step
        # inactive and a dead worker active (2026-11-06).
        state = pipeline_runstate.summarize(events)
        runs.append({
            "run_id": p.stem,
            "pipeline": start.get("pipeline") or p.stem,
            "args": start.get("args"),
            "ts": start.get("ts"),
            "steps_done": len(steps),
            "steps_total": state["steps_total"],
            "last_op": last.get("op") if last else None,
            "last_status": last.get("status") if last else None,
            "failed": state["state"] == "failed",
            "active": state["state"] == "running",
            "state": state["state"],
            "current": state["current"],
            "waiting_gate": state["waiting_gate"],
            "result": result.get("status") if result else None,
            "trigger": start.get("trigger"),
            "batch": start.get("batch"),
        })
    return {"runs": runs}


# Structural log fields, already mapped above or too bulky for the view: inputs
# and params can carry whole prompts, and the view has its own place for them.
_RUN_VIEW_SKIP = {"kind", "inputs", "params", "out_name"}


@router.get("/pipeline/run/{run_id}")
async def pipeline_run_detail(run_id: str):
    """Full step-by-step detail of one run (for the live Runs view)."""
    # In a thread: the Runs view polls this every three seconds for as long as
    # a run looks alive — which is exactly the window in which this same loop is
    # driving that run's steps. Reading and parsing a growing log file on it
    # competed with the work it was reporting on (review 3, 2026-09-04).
    events = await asyncio.to_thread(_read_run_events, os.path.basename(run_id))
    if events is None:
        raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
    start = pipeline_runlog.start_of(events) or {}
    result = pipeline_runlog.last_result(events)
    steps = []
    for e in events:
        if e.get("kind") != "step":
            continue
        out = e.get("out")
        # one address per file: a step may have made several (one ref per line)
        try:
            urls = [asset_refs.url_for_ref(ref) for ref in asset_refs.split_refs(out)]
        except Exception:
            urls = []
        entry = {
            "step_id": e.get("step_id"), "op": e.get("op"), "status": e.get("status"),
            "out": out, "out_type": e.get("out_type"), "url": urls[0] if urls else None, "urls": urls, "error": e.get("error"),
        }
        # Pass the handler's own "log" fields through - token counts, model name,
        # the truncation flag and its hint. The view renders them (runs.js reads
        # s.truncated, s.hint, s.tokens_out); without this they never left the
        # log file, so a completion cut at max_tokens looked like a whole one.
        # Generic on purpose: a new op attaching a new field needs no change here.
        entry.update({k: v for k, v in e.items()
                      if k not in entry and k not in _RUN_VIEW_SKIP})
        steps.append(entry)
    # The plan and the state answer what the step list alone could not: where
    # the run stands (plan with a status per entry, incl. gates), whether it is
    # working, waiting or dead, and which gate it waits at. The step list stays
    # as it was for the current view; the new fields are additive.
    state = pipeline_runstate.summarize(events)
    if state["waiting_gate"]:
        # the text to decide on, whole: it can be corrected there (resume with `text`)
        state["waiting_gate"]["text"] = await asyncio.to_thread(gate_text, run_id)
    return {
        "run_id": run_id,
        "pipeline": start.get("pipeline"),
        "args": start.get("args"),
        "ts": start.get("ts"),
        # The flow as this run ran it (run_start records it). The saved flow may
        # have changed since, and a run started from the chat has no saved flow at
        # all; the Runner view shows each step with the values it really ran on.
        "spec": start.get("spec"),
        "steps": steps,
        "result": result.get("status") if result else None,
        "state": state["state"],
        "plan": state["plan"],
        "current": state["current"],
        "waiting_gate": state["waiting_gate"],
        "ahead": state["ahead"],
        "is_paused": state["is_paused"],
        "steps_total": state["steps_total"],
        "steps_done": state["steps_done"],
    }


def _archive_run(run_id: str) -> dict:
    """Gather everything a run produced into one folder next to its log.

    The bucket is the run's manifest - each step's output, a text value or an
    asset ref - but the files those refs name sit scattered across the tool
    stores under timestamps, and ComfyUI's is scratch. This copies them under
    ``<log_dir>/<run_id>/`` as ``<step_id>__<file>``, writes text outputs as
    ``<step_id>.txt``, adds the log and the bucket, and a ``manifest.json``
    saying what came from where. Self-contained on purpose (decided 2026-07-01):
    the bytes are doubled, and in return the folder can be handed over or
    replayed without the stores. Idempotent - archiving twice overwrites.
    """
    log_dir = Path(pipeline_runlog.log_dir())
    src_log = log_dir / f"{run_id}.jsonl"
    if not src_log.is_file():
        raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
    dest = log_dir / run_id
    dest.mkdir(parents=True, exist_ok=True)
    entries: list = []
    for step_id, value in pipeline_runbucket.items(run_id).items():
        safe_id = step_id.replace("/", "_")
        refs = asset_refs.split_refs(value)
        if refs:
            for ref in refs:
                try:
                    src = asset_refs.resolve_ref(ref)
                except asset_refs.AssetRefError as e:
                    entries.append({"step_id": step_id, "ref": ref, "missing": str(e)})
                    continue
                if not src.is_file():
                    entries.append({"step_id": step_id, "ref": ref, "missing": "file not found"})
                    continue
                target = dest / f"{safe_id}__{src.name}"
                shutil.copy2(src, target)
                entries.append({"step_id": step_id, "ref": ref, "file": target.name,
                                "bytes": target.stat().st_size})
        elif isinstance(value, str):
            target = dest / f"{safe_id}.txt"
            target.write_text(value, encoding="utf-8")
            entries.append({"step_id": step_id, "file": target.name,
                            "bytes": len(value.encode("utf-8"))})
        else:
            target = dest / f"{safe_id}.json"
            target.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
            entries.append({"step_id": step_id, "file": target.name, "bytes": target.stat().st_size})
    shutil.copy2(src_log, dest / src_log.name)
    bucket_file = Path(pipeline_runbucket.bucket_dir()) / f"{run_id}.json"
    if bucket_file.is_file():
        shutil.copy2(bucket_file, dest / "bucket.json")
    events = pipeline_runlog.read_events(run_id)
    start = pipeline_runlog.start_of(events) or {}
    manifest = {
        "ok": True,
        "run_id": run_id,
        "pipeline": start.get("pipeline"),
        "started": start.get("ts"),
        "archived": datetime.now(timezone.utc).isoformat(),
        "files": entries,
        "bytes": sum(e.get("bytes", 0) for e in entries),
        "missing": sum(1 for e in entries if "missing" in e),
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    pipeline_runlog.log_event(
        run_id, "run_archived", path=str(dest), files=len(entries) - manifest["missing"],
        missing=manifest["missing"], bytes=manifest["bytes"],
    )
    manifest["path"] = str(dest)
    return manifest


@router.post("/pipeline/run/{run_id}/archive")
async def pipeline_run_archive(run_id: str):
    """Copy a run's outputs, log and bucket into one folder (see _archive_run)."""
    rid = _checked_run_id(run_id, "run_id")
    # In a thread: it copies media files, possibly many megabytes of them.
    return await asyncio.to_thread(_archive_run, rid)


_bg_resume_tasks: set = set()  # keep detached resume tasks referenced until done
_PILOT_URL = os.environ.get("PILOT_URL", "http://pilot:8098")
# Pilot requires its shared token since auth stage 1; the callback into the
# inbox is a server-to-server call and carries it like the browser does.
_PILOT_HEADERS = {"Authorization": f"Bearer {os.environ.get('MORA02_PILOT_TOKEN', '')}"}


async def _bg_resume_and_refile(req: "PipelineResumeRequest") -> None:
    """Run a detached resume; if it pauses again at a further gate, ask Pilot to
    re-file that decision into the HITL inbox so multi-gate flows keep working."""
    try:
        res = await resume_pipeline(
            req.token, response=req.response, approve=req.approve,
            cancel=req.cancel, runner=req.runner, run_id=req.run_id, text=req.text,
        )
    except Exception as e:
        # The caller was told "resuming" before any of this was attempted, and
        # the Pilot cleared the inbox item on that answer. So a failure here is
        # invisible everywhere: no inbox item, no HTTP error, and — until now —
        # nothing in the run log either, so the RUNS view showed a flow that
        # simply stops after its last step (review 3, 2026-09-04). The run log
        # is where a run's fate belongs, so that is where this goes.
        _log.exception("background resume failed")
        pipeline_runlog.log_event(
            req.run_id, "run_result", ok=False, status="failed",
            error=f"background resume failed: {e}",
        )
        await report_run_failure(req.run_id, error=f"background resume failed: {e}")
        return
    d = _pipeline_result_to_dict(res)
    if d.get("is_paused") and d.get("resume_token"):
        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                r = await c.post(f"{_PILOT_URL}/inbox/refile", json=d, headers=_PILOT_HEADERS)
            if r.status_code >= 400:
                raise RuntimeError(f"the inbox answered HTTP {r.status_code}")
        except Exception as e:
            # Same reasoning: a gate nobody can see is a run that waits for ever.
            _log.warning("could not re-file the next gate into the inbox: %s", e)
            pipeline_runlog.log_event(
                req.run_id or d.get("run_id"), "run_result", ok=False,
                status="paused_unfiled",
                error=f"paused at a further gate, but the inbox did not take it: {e}",
            )
            # The one state in which a run waits for ever is the one that told
            # nobody (review 4): it goes out on the failure channel.
            await report_run_failure(
                req.run_id or d.get("run_id"),
                error=f"paused at a further gate, but the inbox did not take it: {e}",
                headline="is waiting at a gate nobody was told about",
            )


@router.post("/pipeline/resume")
async def pipeline_resume(req: PipelineResumeRequest):
    """Resume a paused workflow with the external decision (Pilot inbox click).

    ``background=True`` detaches the resume: the remaining tail (which can be long —
    several video steps after a gate) runs without blocking the HTTP call, so the
    inbox click returns at once and the run continues server-side (visible in the
    run log). A further gate is re-filed into the inbox via the Pilot callback.
    """
    if req.text is not None and await asyncio.to_thread(gate_text, req.run_id) is None:
        # said before "resuming" is answered: in the background nobody would hear it
        raise HTTPException(status_code=409, detail="this gate reviews no text, there is nothing to correct")
    if req.background:
        task = asyncio.create_task(_bg_resume_and_refile(req))
        _bg_resume_tasks.add(task)
        task.add_done_callback(_bg_resume_tasks.discard)
        return {"ok": True, "status": "resuming", "is_paused": False}
    try:
        res = await resume_pipeline(
            req.token,
            response=req.response,
            approve=req.approve,
            cancel=req.cancel,
            runner=req.runner,
            run_id=req.run_id,
            text=req.text,
        )
    except PipelineError as e:
        raise HTTPException(status_code=502, detail=f"pipeline runner error: {e}")
    return _pipeline_result_to_dict(res)
