"""Runs take turns on the GPU and the model server (mora02_core.pipeline.runqueue)."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from mora02_core import pipeline
from mora02_core.pipeline import cancel, runbucket, runlog, runstate
from mora02_core.pipeline.base import PipelineResult

GPU = {"name": "gpu", "steps": [{"llm.complete": {"id": "a", "in": "none", "prompt": "x"}}]}
LIGHT = {"name": "light", "steps": [{"db.query": {"id": "a", "in": "none", "table": 1}}]}


class Fake:
    """A runner that takes a moment and says how many runs it held at once."""
    name = "fake"
    now = most = 0
    order: list = []
    pause = False

    async def _leg(self, what):
        Fake.now += 1
        Fake.most = max(Fake.most, Fake.now)
        Fake.order.append(what)
        try:
            await asyncio.sleep(0.05)
        finally:
            Fake.now -= 1

    async def run(self, path, args=None):
        await self._leg(path.split(".")[-2])
        if Fake.pause:
            return PipelineResult(ok=True, status="needs_input", runner="fake", requires_input={"prompt": "?"}, resume_token="t")
        return PipelineResult(ok=True, status="ok", runner="fake")

    async def resume(self, token, **k):
        await self._leg("resume")
        return PipelineResult(ok=True, status="ok", runner="fake")


@pytest.fixture(autouse=True)
def _world(tmp_path, monkeypatch):
    for k in ("LOG_DIR", "BUCKET_DIR", "WORKSPACE"):
        monkeypatch.setenv("MORA02_PIPELINE_" + k, str(tmp_path / k))
    monkeypatch.delenv("MORA02_RUN_FAILURE_NOTIFY", raising=False)
    cancel._CANCELLED.clear()
    cancel._RUNNING.clear()
    Fake.now = Fake.most = 0
    Fake.order, Fake.pause = [], False
    pipeline.register_runner(Fake())


def rid(n):
    return f"20260101_00000{n}_aaaaaaaa"


def start(spec, n, **k):
    return pipeline.run_pipeline_spec(spec, runner="fake", run_id=rid(n), **k)


def state(n, **k):
    return runstate.summarize(runlog.read_events(rid(n)), **k)


def test_three_starts_run_one_after_the_other_in_order():
    async def go():
        tasks = [asyncio.ensure_future(start(GPU, i)) for i in (1, 2, 3)]
        await asyncio.sleep(0.02)
        assert [state(i)["state"] for i in (1, 2, 3)] == ["running", "queued", "queued"]
        assert [state(i)["ahead"] for i in (1, 2, 3)] == [None, 1, 2]
        assert state(2)["current"] is None and state(2)["plan"][0]["status"] == "pending"
        return await asyncio.gather(*tasks)

    assert [r.status for r in asyncio.run(go())] == ["ok"] * 3
    assert Fake.most == 1 and Fake.order == [rid(1), rid(2), rid(3)]
    assert state(3)["state"] == "done"


def test_the_number_ahead_follows_the_line():
    async def go():
        tasks = [asyncio.ensure_future(start(GPU, i)) for i in (1, 2, 3, 4)]
        await asyncio.sleep(0.01)
        cancel.request(rid(2))
        return await asyncio.gather(*tasks)

    asyncio.run(go())
    said = {i: [e["ahead"] for e in runlog.read_events(rid(i)) if e["kind"] == "run_queued"] for i in (3, 4)}
    assert said == {3: [2, 1], 4: [3, 2, 1]}


def test_what_uses_neither_gpu_nor_model_passes_the_line():
    async def go():
        await asyncio.gather(start(GPU, 1), start(LIGHT, 2), start(GPU, 3, trigger="command"))

    asyncio.run(go())
    assert Fake.most == 3
    assert not any(e["kind"] == "run_queued" for i in (1, 2, 3) for e in runlog.read_events(rid(i)))


def test_a_waiting_run_can_be_cancelled_and_never_starts():
    async def go():
        tasks = [asyncio.ensure_future(start(GPU, i)) for i in (1, 2, 3)]
        await asyncio.sleep(0.02)
        cancel.request(rid(2))
        return await asyncio.gather(*tasks)

    assert [r.status for r in asyncio.run(go())] == ["ok", "cancelled", "ok"]
    assert Fake.order == [rid(1), rid(3)] and state(2)["state"] == "cancelled"


def test_a_caller_that_goes_away_does_not_block_the_line():
    async def go():
        tasks = [asyncio.ensure_future(start(GPU, i)) for i in (1, 2, 3)]
        await asyncio.sleep(0.02)
        tasks[1].cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.wait_for(start(GPU, 4), 2)

    asyncio.run(go())
    assert Fake.order == [rid(1), rid(3), rid(4)]


def test_a_runner_that_breaks_gives_its_turn_back(monkeypatch):
    async def broken(self, path, args=None):
        raise pipeline.PipelineError("gone")

    async def go():
        with monkeypatch.context() as m:
            m.setattr(Fake, "run", broken)
            with pytest.raises(pipeline.PipelineError):
                await start(GPU, 1)
        return await asyncio.wait_for(start(GPU, 2), 2)

    assert asyncio.run(go()).ok


GATED = {"name": "gated", "steps": [{"llm.complete": {"id": "a", "in": "none", "prompt": "x"}}, {"gate": {"id": "ok", "prompt": "?"}},
                                {"llm.translate": {"id": "b", "to": "German"}}]}


def test_a_run_that_waits_for_a_person_holds_nothing_and_its_resume_takes_a_turn():
    async def go():
        Fake.pause = True
        await start(GATED, 1)
        Fake.pause = False
        await asyncio.wait_for(start(GPU, 2), 2)   # nothing is held at the gate
        other = asyncio.ensure_future(start(GPU, 3))
        await asyncio.sleep(0.01)
        tail = asyncio.ensure_future(pipeline.resume_pipeline("t", response={"approved": True}, runner="fake", run_id=rid(1)))
        await asyncio.sleep(0.01)
        seen = state(1)
        await asyncio.gather(other, tail)
        return seen

    seen = asyncio.run(go())
    assert seen["state"] == "queued" and seen["waiting_gate"] is None
    assert seen["plan"][1]["status"] == "answered" and seen["plan"][1]["decision"] == "approve"
    assert Fake.most == 1 and state(1)["state"] == "done"


def test_a_no_waits_for_nobody():
    async def go():
        Fake.pause = True
        await start(GATED, 1)
        Fake.pause = False
        other = asyncio.ensure_future(start(GPU, 2))
        await asyncio.sleep(0.01)
        await pipeline.resume_pipeline("t", response={"approved": False}, runner="fake", run_id=rid(1))
        await other

    asyncio.run(go())
    assert Fake.most == 2


def test_a_waiting_run_whose_process_died_goes_stale():
    runlog.log_event(rid(1), "run_start", pipeline="g", spec=GPU)
    runlog.log_event(rid(1), "run_queued", ahead=1, behind="x")
    assert state(1)["state"] == "queued"
    assert state(1, now=datetime.now(timezone.utc) + timedelta(minutes=31))["state"] == "stale"


# ---- the text under review can be corrected with the yes ----

def paused(spec, n=1, text="the draft"):
    async def go():
        Fake.pause = True
        await start(spec, n)
        Fake.pause = False
    asyncio.run(go())
    runbucket.put(rid(n), "a", text)


def answer(n=1, **k):
    return asyncio.run(pipeline.resume_pipeline("t", runner="fake", run_id=rid(n), **k))


def test_a_correction_replaces_the_text_for_every_step_behind_the_gate():
    paused(GATED)
    assert pipeline.gate_text(rid(1)) == "the draft"
    answer(response={"approved": True}, text="the draft, better")
    assert runbucket.get(rid(1), "a") == "the draft, better"
    assert state(1)["plan"][1]["text"] == "the draft, better"


def test_an_unchanged_text_and_a_no_correct_nothing():
    paused(GATED)
    answer(response={"approved": True}, text="the draft")
    assert "text" not in state(1)["plan"][1]
    paused(GATED, 2)
    answer(2, response={"approved": False}, text="other")
    assert runbucket.get(rid(2), "a") == "the draft"


def test_a_gate_after_a_picture_reviews_no_text():
    spec = {"name": "pic", "steps": [{"image.generate": {"id": "a", "in": "none", "prompt": "x"}}, {"gate": "ok?"}, {"image.upscale": {"id": "b"}}]}
    paused(spec, text="asset://comfyui/x.png")
    assert pipeline.gate_text(rid(1)) is None
    with pytest.raises(pipeline.PipelineError, match="reviews no text"):
        answer(response={"approved": True}, text="hello")


def test_the_step_behind_the_gate_reads_the_bucket_the_others_the_pipe():
    spec = {"name": "gated", "steps": [
        {"llm.complete": {"id": "a", "in": "none", "prompt": "x"}}, {"llm.translate": {"id": "t", "to": "German"}},
        {"gate": {"id": "ok", "prompt": "?"}}, {"llm.summarize": {"id": "s"}}, {"llm.translate": {"id": "u", "to": "English"}}]}
    steps = {s["id"]: s for s in pipeline.compile_to_lobster(spec, run_id=rid(1))["steps"]}
    assert steps["t"]["stdin"] == "$a.stdout" and "__in" not in steps["t"]["run"]
    assert "stdin" not in steps["s"] and "__in=t" in steps["s"]["run"] and "--data-binary" not in steps["s"]["run"]
    assert steps["s"]["condition"] == "$ok.response.approved"
    assert steps["u"]["stdin"] == "$s.stdout"
    # without a run there is no bucket: the plain compile stays as it was
    assert "__in" not in str(pipeline.compile_to_lobster(spec))


def test_a_review_message_hands_the_text_on_under_both_names():
    spec = {"name": "rev", "steps": [{"llm.complete": {"id": "a", "in": "none", "prompt": "x"}},
                                   {"review": {"id": "r", "channel": "signal", "target": "me", "prompt": "?"}}, {"llm.translate": {"id": "b", "to": "German"}}]}
    assert pipeline.reviewed_text(spec, "r") == ["r_send", "a"]
    steps = {s["id"]: s for s in pipeline.compile_to_lobster(spec, run_id=rid(1))["steps"]}
    assert steps["r_send"]["stdin"] == "$a.stdout" and "__in=r_send" in steps["b"]["run"]
