#!/usr/bin/env python3
"""runstate.summarize(): the run's state and per-step status from its log.

Stdlib only, no stack needed: the module is pure functions over event lists.
Also replays every real log under pipelines/logs (when present) to make sure
the derivation never raises on what the runner actually wrote.

  python3 -I tests/pipeline/test_runstate.py
"""
import glob
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lib", "mora02_core", "src"))
from mora02_core.pipeline import runstate  # noqa: E402

T0 = datetime(2026, 11, 6, 10, 0, tzinfo=timezone.utc)


def ts(seconds):
    return (T0 + timedelta(seconds=seconds)).isoformat()


SPEC = {"name": "song", "steps": [
    {"llm.complete": {"id": "llm"}},
    {"gate": {"id": "gate1", "prompt": "Lyrics ok?"}},
    {"image.generate": {"id": "image"}},
    {"review": {"id": "review", "prompt": "Image ok?"}},
    {"music.generate": {"id": "music"}},
]}


def start(**extra):
    return {"kind": "run_start", "ts": ts(0), "pipeline": "song", "spec": SPEC, **extra}


def step(sid, op, t, status="ok", **extra):
    return {"kind": "step", "ts": ts(t), "step_id": sid, "op": op, "status": status, "duration_ms": 1000, **extra}


def step_start(sid, op, t):
    return {"kind": "step_start", "ts": ts(t), "step_id": sid, "op": op}


def result(t, status="ok", ok=True, paused=False):
    return {"kind": "run_result", "ts": ts(t), "status": status, "ok": ok, "is_paused": paused}


class Plan(unittest.TestCase):
    def test_plan_expands_review_and_keeps_order(self):
        plan = runstate.plan_of(start())
        self.assertEqual([p["id"] for p in plan], ["llm", "gate1", "image", "review_send", "review", "music"])
        self.assertEqual([p["kind"] for p in plan], ["op", "gate", "op", "op", "gate", "op"])
        self.assertEqual(plan[1]["prompt"], "Lyrics ok?")

    def test_plan_without_spec_is_what_ran(self):
        s = runstate.summarize([{"kind": "run_start", "ts": ts(0)}, step("a", "x.y", 1), result(2)])
        self.assertEqual([p["id"] for p in s["plan"]], ["a"])
        self.assertEqual(s["state"], "done")


class State(unittest.TestCase):
    def test_running_with_step_start_names_the_open_step(self):
        s = runstate.summarize([start(), step_start("llm", "llm.complete", 1), step("llm", "llm.complete", 3),
                                step_start("image", "image.generate", 4)], now=T0 + timedelta(seconds=60))
        self.assertEqual(s["state"], "running")
        self.assertEqual(s["current"]["id"], "image")
        self.assertEqual(s["current"]["since"], ts(4))
        self.assertEqual([p["status"] for p in s["plan"]], ["ok", "pending", "running", "pending", "pending", "pending"])
        self.assertEqual((s["steps_done"], s["steps_total"]), (1, 6))

    def test_running_without_step_start_is_inferred(self):
        # Logs written before step_start existed: the first planned step without an end runs.
        s = runstate.summarize([start(), step("llm", "llm.complete", 3)], now=T0 + timedelta(seconds=60))
        self.assertEqual(s["state"], "running")
        # The gate after llm is evaluated by the runner within milliseconds and
        # then shows as paused; while nothing says so, the next OP is the guess.
        self.assertEqual(s["current"]["id"], "image")
        self.assertEqual(s["plan"][1]["status"], "pending")
        self.assertEqual(s["current"]["since"], ts(3))

    def test_paused_names_the_waiting_gate(self):
        s = runstate.summarize([start(), step("llm", "llm.complete", 3), result(4, "needs_input", True, True)])
        self.assertEqual(s["state"], "paused")
        self.assertTrue(s["is_paused"])
        self.assertEqual(s["waiting_gate"], {"id": "gate1", "prompt": "Lyrics ok?"})
        self.assertEqual(s["plan"][1]["status"], "waiting")

    def test_resume_answers_the_gate_and_runs_on(self):
        events = [start(), step("llm", "llm.complete", 3), result(4, "needs_input", True, True),
                  step_start("image", "image.generate", 40), step("image", "image.generate", 50),
                  {"kind": "gate_decision", "ts": ts(50), "gate_id": "gate1", "decision": "approve"},
                  result(51, "needs_input", True, True)]
        s = runstate.summarize(events)
        self.assertEqual(s["state"], "paused")
        self.assertEqual(s["plan"][1]["status"], "answered")
        self.assertEqual(s["plan"][1]["decision"], "approve")
        self.assertEqual(s["waiting_gate"]["id"], "review")
        # work after the last result = running again
        s2 = runstate.summarize(events + [step_start("music", "music.generate", 60)], now=T0 + timedelta(seconds=70))
        self.assertEqual(s2["state"], "running")
        self.assertEqual(s2["current"]["id"], "music")

    def test_failed_step_then_result(self):
        s = runstate.summarize([start(), step("llm", "llm.complete", 3, status="failed", error="boom")])
        self.assertEqual(s["state"], "failed")
        self.assertEqual(s["failed_steps"], ["llm"])
        s2 = runstate.summarize([start(), step("llm", "llm.complete", 3, status="failed"), result(4, "error", False)])
        self.assertEqual(s2["state"], "failed")

    def test_paused_unfiled_counts_as_failed(self):
        s = runstate.summarize([start(), step("llm", "llm.complete", 3), result(4, "paused_unfiled", False)])
        self.assertEqual(s["state"], "failed")

    def test_stale_after_silence(self):
        events = [start(), step_start("image", "image.generate", 4)]
        self.assertEqual(runstate.summarize(events, now=T0 + timedelta(minutes=20))["state"], "running")
        self.assertEqual(runstate.summarize(events, now=T0 + timedelta(minutes=40))["state"], "stale")

    def test_done(self):
        s = runstate.summarize([start(), step("llm", "llm.complete", 3), result(4)])
        self.assertEqual(s["state"], "done")
        self.assertIsNone(s["current"])


class RealLogs(unittest.TestCase):
    def test_every_real_log_summarizes(self):
        logs = glob.glob(os.path.join(HERE, "..", "..", "pipelines", "logs", "*.jsonl"))
        if not logs:
            self.skipTest("no run logs on this machine")
        states = {}
        for path in logs:
            events = []
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        pass
            s = runstate.summarize(events)
            self.assertIn(s["state"], ("queued", "running", "paused", "done", "failed", "cancelled", "stale"))
            self.assertEqual(len(s["plan"]), s["steps_total"])
            states[s["state"]] = states.get(s["state"], 0) + 1
        print("\n  real logs by state:", states, f"({len(logs)} logs)")


if __name__ == "__main__":
    unittest.main(verbosity=1)
