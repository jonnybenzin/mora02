"""A run that is under way can be stopped (mora02_core.pipeline.cancel)."""
import asyncio

import pytest

from mora02_core.pipeline import cancel, runlog, runstate


@pytest.fixture(autouse=True)
def _logs(tmp_path, monkeypatch):
    monkeypatch.setenv("MORA02_PIPELINE_LOG_DIR", str(tmp_path))
    cancel._CANCELLED.clear()
    cancel._RUNNING.clear()


def _spec():
    return {"name": "t", "steps": [{"image.generate": {"id": "image"}}, {"image.upscale": {"id": "up"}}]}


def test_a_cancel_stops_the_step_that_runs_and_marks_the_run():
    run_id = "20260101_000000_aaaaaaaa"
    runlog.log_event(run_id, "run_start", pipeline="t", spec=_spec())
    runlog.log_event(run_id, "step_start", step_id="image", op="image.generate")

    async def go():
        task = asyncio.ensure_future(asyncio.sleep(60))
        cancel.track(run_id, "image", "image.generate", task)
        was = cancel.request(run_id)
        with pytest.raises(asyncio.CancelledError):
            await task
        cancel.untrack(run_id, task)
        return was

    was = asyncio.run(go())
    assert was == {"run_id": run_id, "step_id": "image", "op": "image.generate"}
    assert cancel.is_cancelled(run_id)
    assert run_id not in cancel._RUNNING
    # the state is read off the log, before the runner's result has arrived ...
    assert runstate.summarize(runlog.read_events(run_id))["state"] == "cancelled"
    # ... and after it, whatever the runner made of the step it lost
    runlog.log_event(run_id, "step", step_id="image", op="image.generate", status="cancelled")
    runlog.log_event(run_id, "run_result", status="cancelled", ok=False, is_paused=False)
    seen = runstate.summarize(runlog.read_events(run_id))
    assert seen["state"] == "cancelled"
    assert [p["status"] for p in seen["plan"]] == ["cancelled", "pending"]


def test_a_cancel_is_remembered_by_the_log_not_by_the_process():
    run_id = "20260101_000000_bbbbbbbb"
    runlog.log_event(run_id, "run_start", pipeline="t", spec=_spec())
    cancel.request(run_id)
    cancel._CANCELLED.clear()          # a restart of the process
    assert cancel.is_cancelled(run_id)
    assert not cancel.is_cancelled("20260101_000000_cccccccc")   # a run nobody stopped, or never logged
    # asked twice: one event, no error
    cancel.request(run_id)
    assert sum(1 for e in runlog.read_events(run_id) if e.get("kind") == "run_cancel") == 1


def test_a_run_nobody_stopped_keeps_its_state():
    run_id = "20260101_000000_dddddddd"
    runlog.log_event(run_id, "run_start", pipeline="t", spec=_spec())
    runlog.log_event(run_id, "step_start", step_id="image", op="image.generate")
    assert runstate.summarize(runlog.read_events(run_id))["state"] == "running"
