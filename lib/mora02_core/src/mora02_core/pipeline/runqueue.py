"""One run at a time on what there is only one of.

Three runs of a flow started within three seconds; the third switched the local model,
and the two others died on the server that was loading (2026-09-11). There is one GPU and
one model server, so runs that use them take turns, in the order they were started.

A turn is one leg of a run: from its start to its end or to the gate it stops at. A run
that waits for a person holds nothing; its resume takes a new turn. What does not wait:

  - a run none of whose steps needs the GPU or the model server (publishing, tables,
    messages): it would only wait for something it does not use;
  - a single command given in a chat: ComfyUI queues pictures itself, and a sentence to
    translate does not wait eight minutes for a clip.

That a run waits is a fact of its log (``run_queued``, then ``run_turn``), from which
:mod:`runstate` derives the state "queued". The line itself lives in this process, which
is the only one that drives runs; it is kept per event loop, so the sync wrappers and the
tests, which bring a loop of their own, never meet a lock of another one.
"""
from __future__ import annotations

import asyncio
import weakref
from collections import deque
from contextlib import asynccontextmanager
from typing import Any

from mora02_core.pipeline import cancel, runlog, vocab
from mora02_core.pipeline.spec import OpStep, PipelineSpec, ReviewStep

# A waiting run says so again this often: its last sign of life stays young, and a run
# whose process died while it waited is told apart from one that still stands in line.
HEARTBEAT_S = 10 * 60

_FREE_TRIGGERS = frozenset({"command"})


class _Line:
    def __init__(self) -> None:
        self.busy: str | None = None          # the run that has its turn
        self.waiting: deque[tuple[str, asyncio.Future[bool]]] = deque()
        self.moved: asyncio.Future[None] | None = None   # done when somebody before them left

    def move(self) -> None:
        """Tell the ones still waiting to count again how many are ahead of them."""
        if self.moved is not None and not self.moved.done():
            self.moved.set_result(None)
        self.moved = None

    def next(self) -> None:
        self.busy = None
        self.move()
        while self.waiting:
            run_id, turn = self.waiting.popleft()
            if not turn.done():
                self.busy = run_id
                turn.set_result(True)
                return


_LINES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Line]" = weakref.WeakKeyDictionary()


def _line() -> _Line:
    return _LINES.setdefault(asyncio.get_running_loop(), _Line())


def needs_turn(spec: PipelineSpec, trigger: str | None = None) -> bool:
    """Whether a run of this spec uses the GPU or the model server, and has to take turns."""
    if trigger in _FREE_TRIGGERS:
        return False
    for step in spec.steps:
        if isinstance(step, ReviewStep) or not isinstance(step, OpStep):
            continue
        op = vocab.get_op(step.op)
        if step.op == "llm.switch" or (op is not None and op.runs_on == "local-gpu"):
            return True
    return False


@asynccontextmanager
async def turn(run_id: str | None, *, needed: bool = True, **facts: Any):
    """Hold the run's turn. Yields True once it may go, False if it was cancelled waiting.

    ``facts`` go into the log events of a run that waits (the gate that was just
    answered: its decision is logged only when the resumed leg is over).
    """
    if not needed or not run_id:
        yield True
        return
    line = _line()
    if line.busy is not None:
        mine: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        entry = (run_id, mine)
        line.waiting.append(entry)
        try:
            said = None
            while True:
                ahead = 1 + next((i for i, e in enumerate(line.waiting) if e is entry), 0)
                if ahead != said:
                    runlog.log_event(run_id, "run_queued", ahead=ahead, behind=line.busy, **facts)
                    said = ahead
                if line.moved is None:
                    line.moved = asyncio.get_running_loop().create_future()
                done, _ = await asyncio.wait({mine, line.moved}, timeout=HEARTBEAT_S, return_when=asyncio.FIRST_COMPLETED)
                if mine.done():
                    break
                if not done:
                    said = None   # nothing moved for that long: say it again, to stay young
        except asyncio.CancelledError:   # the caller went away while its run stood in line
            if mine.done() and not mine.cancelled() and mine.result():
                line.next()              # the turn had just been given: pass it on
            elif entry in line.waiting:
                line.waiting.remove(entry)
                line.move()
            raise
        if not mine.result():
            yield False
            return
        runlog.log_event(run_id, "run_turn", **facts)
    else:
        line.busy = run_id
    try:
        yield True
    finally:
        line.next()


def leave(run_id: str) -> bool:
    """Take a waiting run out of the line (it was cancelled). True if it stood there."""
    for line in list(_LINES.values()):
        for entry in list(line.waiting):
            if entry[0] == run_id and not entry[1].done():
                line.waiting.remove(entry)
                entry[1].set_result(False)
                line.move()
                return True
    return False


cancel.on_request(leave)
