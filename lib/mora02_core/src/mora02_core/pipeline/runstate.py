"""What a run is doing right now, derived from its log.

The run log is append-only and records facts only: ``run_start`` with the plan,
``step_start`` when a step begins, ``step`` when it ends, ``gate_decision`` when
a human answered, ``run_result`` when the runner returned. Everything a view
wants to say - "step 3 of 6 is running", "waiting at gate2", "failed", "stale" -
is derived here, in one place, so the Runs list, the run detail and whoever
mirrors a run into a chat all agree. Pure functions over the event list, no I/O.

Why derived and not stored: the runner (lobster) does not know it is being
watched, and a state kept next to the log would be one more thing that can
disagree with it. The log already holds enough to answer the three questions
a person asks of a run (where is it, did it crash, is it waiting for me) once
``step_start`` exists; before that event was written (logs up to 2026-11-06)
the running step is inferred as "the first planned step without an end".
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# A run whose last sign of life is older than this, with no result, is
# presumed dead: a container restart mid-step leaves exactly this picture.
# Generous on purpose - a video step has taken eight minutes.
STALE_AFTER_S = 30 * 60

# Statuses a run_result carries when the run is over and not well.
_FAILED = frozenset({"failed", "error", "paused_unfiled"})


def plan_of(start: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The planned steps, in order, from the spec kept in ``run_start``.

    Each entry: ``{"id", "kind": "op"|"gate", "op"?, "prompt"?}``. A ``review``
    expands the way the compiler expands it: a ``<id>_send`` notify step and a
    gate ``<id>``. Ids follow the parser's defaults (op prefix, gate/gateN), so
    they match the ``step_id`` the step events carry.
    """
    spec = (start or {}).get("spec") or {}
    plan: list[dict[str, Any]] = []
    for raw in spec.get("steps") or []:
        if not isinstance(raw, dict) or len(raw) != 1:
            continue
        key, body = next(iter(raw.items()))
        body = body if isinstance(body, dict) else {}
        if key == "gate":
            plan.append({"id": body.get("id") or "gate", "kind": "gate", "prompt": body.get("prompt")})
        elif key == "review":
            rid = body.get("id") or "review"
            plan.append({"id": f"{rid}_send", "kind": "op", "op": "notify"})
            plan.append({"id": rid, "kind": "gate", "prompt": body.get("prompt")})
        else:
            plan.append({"id": body.get("id") or key.split(".")[0], "kind": "op", "op": key})
    return plan


def _ts(event: dict[str, Any] | None) -> datetime | None:
    raw = (event or {}).get("ts")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def summarize(events: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """The run's state and a per-step status over its plan.

    Returns ``state`` (queued | running | paused | done | failed | cancelled | stale), ``plan`` with a
    ``status`` per entry (op: ok | failed | cancelled | running | pending; gate: answered |
    waiting | pending, answered ones carry ``decision``), ``current`` (the entry
    being worked on or waited for, with ``since``), ``waiting_gate``,
    ``is_paused``, ``steps_total``, ``steps_done``, ``last_event_ts``.
    """
    now = now or datetime.now(timezone.utc)
    start = next((e for e in events if e.get("kind") == "run_start"), None)
    result_idx = max((i for i, e in enumerate(events) if e.get("kind") == "run_result"), default=None)
    result = events[result_idx] if result_idx is not None else None

    ends: dict[str, dict[str, Any]] = {}       # step id -> its last end event
    starts: dict[str, dict[str, Any]] = {}     # step id -> its last start event
    decisions: list[dict[str, Any]] = []
    queue: dict[str, Any] | None = None        # the last word of the line (runqueue)
    for e in events:
        kind = e.get("kind")
        if kind == "step" and e.get("step_id"):
            ends[str(e["step_id"])] = e
        elif kind == "step_start" and e.get("step_id"):
            starts[str(e["step_id"])] = e
        elif kind == "gate_decision":
            decisions.append(e)
        elif kind in ("run_queued", "run_turn"):
            queue = e

    plan = plan_of(start)
    if not plan:  # a log without a spec (older runs): the plan is what ran
        plan = [{"id": sid, "kind": "op", "op": e.get("op")} for sid, e in ends.items()]

    # Which gates are answered: by id when the decision names one, else by order.
    answered: dict[str, dict[str, Any]] = {}
    gates = [p for p in plan if p["kind"] == "gate"]
    unnamed = 0
    for d in decisions:
        gid = d.get("gate_id")
        if not gid:
            if unnamed < len(gates):
                gid = gates[unnamed]["id"]
            unnamed += 1
        if gid:
            answered[str(gid)] = d
    # A resumed leg that had to wait names the gate it comes from: its decision is logged
    # only when the leg is over, and until then the gate looked unanswered.
    if queue is not None and queue.get("gate_id"):
        answered.setdefault(str(queue["gate_id"]), queue)

    # The run's state, from the last result and what came after it.
    after_result = events[result_idx + 1:] if result_idx is not None else []
    worked_after_result = any(e.get("kind") in ("step", "step_start") for e in after_result)
    failed_steps = [sid for sid, e in ends.items() if e.get("status") == "failed"]
    if result is not None and not worked_after_result:
        if result.get("status") in _FAILED or result.get("ok") is False:
            state = "failed"
        elif result.get("is_paused"):
            state = "paused"
        else:
            state = "done"
    elif failed_steps and result is None:
        state = "failed"           # a step failed; the runner's result is on its way
    else:
        state = "running"

    # Waiting for its turn: the last thing it did was to stand in line.
    if state in ("running", "done", "paused") and events and events[-1].get("kind") == "run_queued":
        state = "queued"

    # A run someone stopped (cancel.request) is neither failed nor running, whatever the
    # runner reported for the step it lost and whether its result has arrived yet. Work
    # logged after the cancel (a re-run under the same id) makes it a run again.
    cancel_idx = max((i for i, e in enumerate(events) if e.get("kind") == "run_cancel"), default=None)
    if cancel_idx is not None and not any(e.get("kind") == "step_start" for e in events[cancel_idx + 1:]):
        state = "cancelled"

    last_ts = _ts(events[-1]) if events else None
    if state in ("running", "queued") and last_ts is not None and (now - last_ts).total_seconds() > STALE_AFTER_S:
        state = "stale"

    # Open step: started and not ended since (needs step_start; else inferred).
    open_steps = [sid for sid, s in starts.items()
                  if sid not in ends or (_ts(ends[sid]) or now) < (_ts(s) or now)]
    current: dict[str, Any] | None = None
    waiting_gate: dict[str, Any] | None = None
    prev_ts: datetime | None = _ts(start)
    waits = bool(events) and events[-1].get("kind") == "run_queued"   # nothing of it runs
    for p in plan:
        if p["kind"] == "gate":
            if p["id"] in answered:
                p["status"] = "answered"
                p["decision"] = answered[p["id"]].get("decision")
                if answered[p["id"]].get("text") is not None:
                    p["text"] = answered[p["id"]]["text"]   # approved like this: the corrected text
                prev_ts = _ts(answered[p["id"]]) or prev_ts
            elif state == "paused" and waiting_gate is None and current is None:
                p["status"] = "waiting"
                waiting_gate = {"id": p["id"], "prompt": p.get("prompt")}
                current = {**p, "since": (_ts(result) or prev_ts).isoformat() if (_ts(result) or prev_ts) else None}
            else:
                p["status"] = "pending"
            continue
        end = ends.get(p["id"])
        if end is not None and (p["id"] not in open_steps):
            p["status"] = end.get("status") or "ok"
            p["duration_ms"] = end.get("duration_ms")
            prev_ts = _ts(end) or prev_ts
        elif state in ("running", "stale") and not waits and current is None and (p["id"] in open_steps or not open_steps):
            p["status"] = "running"
            since = _ts(starts.get(p["id"])) or prev_ts
            current = {**p, "since": since.isoformat() if since else None}
        else:
            p["status"] = "pending"

    done_count = sum(1 for p in plan if p.get("status") in ("ok", "answered"))
    return {
        "state": state,
        "plan": plan,
        "current": current,
        "waiting_gate": waiting_gate,
        "ahead": queue.get("ahead") if state == "queued" and queue else None,   # runs before it in line
        "is_paused": state == "paused",
        "steps_total": len(plan),
        "steps_done": done_count,
        "failed_steps": failed_steps,
        "last_event_ts": last_ts.isoformat() if last_ts else None,
    }
