"""Stopping a run that is under way.

A run is driven by a runner in another container (lobster, via ``docker exec``):
ending that call from here does not end the workflow there, it would go on to its
next step. What every step of every run does pass through is the step endpoint of
the script-runner - so that is where a run is stopped:

  - the step that is running is a task of this process: it is cancelled, and its
    call answers the runner with an error, which ends the workflow there;
  - no further step of the run is let in (the endpoint asks :func:`is_cancelled`),
    should the runner try one anyway.

That a run was cancelled is a fact of its log (``run_cancel``), like everything
else a view says about a run: :mod:`runstate` derives the state from it, and it
still holds after a restart of this process. The set kept here only saves reading
the log again for a run already known to be cancelled.

What cancelling does NOT reach is work a step has handed to something else: a
thread that encodes a clip runs to its end (seconds), and a job on the GPU is
ComfyUI's - whoever calls :func:`request` for a GPU step interrupts ComfyUI as
well (the script-runner's cancel endpoint does).
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from mora02_core.pipeline import runlog

_CANCELLED: set[str] = set()
# run id -> the step of it that runs now: {"step_id", "op", "task"}
_RUNNING: dict[str, dict[str, Any]] = {}
# told of every run that is stopped (runqueue: one that still waits for its turn leaves the line)
_LISTENERS: list[Callable[[str], Any]] = []


def on_request(listener: Callable[[str], Any]) -> None:
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def is_cancelled(run_id: str | None) -> bool:
    """Whether the run was asked to stop (now, or before a restart: the log says so)."""
    if not run_id:
        return False
    if run_id in _CANCELLED:
        return True
    try:
        hit = runlog.has_log(run_id) and any(e.get("kind") == "run_cancel" for e in runlog.read_events(run_id))
    except Exception:
        hit = False
    if hit:
        _CANCELLED.add(run_id)
    return hit


def track(run_id: str | None, step_id: str, op: str, task: "asyncio.Future[Any]") -> None:
    """The step endpoint says which step of a run is running, as the task that does it."""
    if run_id:
        _RUNNING[run_id] = {"step_id": step_id, "op": op, "task": task}


def untrack(run_id: str | None, task: "asyncio.Future[Any]") -> None:
    if run_id and (_RUNNING.get(run_id) or {}).get("task") is task:
        del _RUNNING[run_id]


def request(run_id: str) -> dict[str, Any]:
    """Stop the run: record it, cancel the step that runs now, let no further one in.

    Returns ``{"run_id", "step_id", "op"}`` - the step that was running, or None
    for both where none was (between two steps, at a gate, or already over).
    Asking twice is harmless."""
    runlog.check_run_id(run_id)
    first = run_id not in _CANCELLED
    _CANCELLED.add(run_id)
    now = _RUNNING.get(run_id)
    if first:
        runlog.log_event(run_id, "run_cancel", step_id=(now or {}).get("step_id"), op=(now or {}).get("op"))
    if now and not now["task"].done():
        now["task"].cancel()
    for listener in _LISTENERS:
        listener(run_id)
    return {"run_id": run_id, "step_id": (now or {}).get("step_id"), "op": (now or {}).get("op")}
