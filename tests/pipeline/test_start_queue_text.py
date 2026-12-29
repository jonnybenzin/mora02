#!/usr/bin/env python3
"""Against the running service: a field asked for at the start, a text corrected where it
is approved, and runs that take turns on the local model.

Everything runs on the local model with sentences of a few words. No gate here is a
review and every run is marked as a test, so nobody's phone rings.

    python3 tests/pipeline/test_start_queue_text.py

Environment: SCRIPT_RUNNER_URL (default http://127.0.0.1:8096).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from uuid import uuid4

RUNNER = os.environ.get("SCRIPT_RUNNER_URL", "http://127.0.0.1:8096")
WORD, CORRECTED = "Kranich", "Nashorn"
results: list[bool] = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {str(detail)[:200]}", flush=True)


def call(path, payload=None):
    req = urllib.request.Request(RUNNER + path, data=None if payload is None else json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return {"http_status": exc.code, "detail": exc.read().decode("utf-8", "replace")[:300]}


def state(run_id):
    return call(f"/pipeline/run/{run_id}")


def new_id():
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + uuid4().hex[:8]


def say(step_id, prompt, **more):
    return {"llm.complete": {"id": step_id, "prompt": prompt, **more}}


def start_and_text():
    spec = {"name": "test-start-and-text", "steps": [
        say("draft", {"arg": "topic"}, **{"in": "none"}),
        {"gate": {"id": "ok", "prompt": "Good enough?"}},
        say("copy", "Repeat the following text word for word and add nothing.", **{"in": "draft"})]}
    res = call("/pipeline/run-spec", {"spec": spec, "trigger": "test", "args": {"topic": f"Answer with this one word only: {WORD}"}})
    run_id = res.get("run_id")
    if not res.get("is_paused"):
        return record(False, "the run stops at the gate", res)
    gate = (state(run_id).get("waiting_gate") or {})
    record(WORD.lower() in str(gate.get("text")).lower(), "what was asked at the start reached the step", gate)
    call("/pipeline/resume", {"token": res["resume_token"], "run_id": run_id, "response": {"approved": True}, "text": f"{CORRECTED} am Morgen"})
    after = state(run_id)
    copy = next((s for s in after.get("steps") or [] if s.get("step_id") == "copy"), {})
    out = str(copy.get("out"))
    record(after.get("state") == "done" and CORRECTED in out and WORD not in out, "the step behind reads the corrected text", (after.get("state"), out))


def queue():
    ids = [new_id() for _ in range(3)]
    answers = {}

    def go(i):
        spec = {"name": f"test-queue-{i + 1}", "steps": [say("a", "Write a story of 400 words about the sea.", **{"in": "none"}),
                                                        say("b", "Shorten this to three sentences.", **{"in": "a"})]}
        answers[i] = call("/pipeline/run-spec", {"spec": spec, "trigger": "test", "run_id": ids[i]})
    threads = [threading.Thread(target=go, args=(i,)) for i in range(3)]
    for i, t in enumerate(threads):   # each one stands in line before the next one comes
        t.start()
        for _ in range(50):
            if state(ids[i]).get("state") in ("running", "queued"):
                break
            time.sleep(0.05)
    seen: list[tuple] = []
    together = cancelled = False
    until = time.time() + 150
    while any(t.is_alive() for t in threads) and time.time() < until:
        now = [state(i) for i in ids]
        shot = tuple((n.get("state"), n.get("ahead")) for n in now)
        if not seen or seen[-1] != shot:
            seen.append(shot)
        together = together or sum(n.get("state") == "running" for n in now) > 1
        if not cancelled and now[2].get("state") == "queued":
            call(f"/pipeline/run/{ids[2]}/cancel", {})
            cancelled = True
        time.sleep(0.25)
    record(any(s[1] == ("queued", 1) for s in seen), "the second run waits and says one is ahead", seen)
    record(not together, "never two at once", "")
    end = [state(i).get("state") for i in ids]
    record(end[:2] == ["done", "done"], "both get their turn", end)
    record(cancelled and end[2] in ("cancelled", "canceled"), "the third leaves the line when it is cancelled", (cancelled, end[2]))


if __name__ == "__main__":
    start_and_text()
    queue()
    print(f"{sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if all(results) else 1)
