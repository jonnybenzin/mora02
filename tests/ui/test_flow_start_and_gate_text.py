#!/usr/bin/env python3
"""The Builder in a browser: a field asked for at the start, and a text corrected at a stop.

Offline: the UI is served from this checkout and every call to the Pilot is answered here,
so nothing is started and nothing is saved.

    venv/ui-check/bin/python tests/ui/test_flow_start_and_gate_text.py [--shots DIR]
"""
from __future__ import annotations

import functools
import http.server
import json
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from playwright.sync_api import sync_playwright  # noqa: E402

FLOW = {"name": "poem", "description": "A poem, checked, then translated.", "steps": [
    {"llm.complete": {"id": "llm", "in": "none", "prompt": "write about rain"}},
    {"gate": {"id": "ok", "prompt": "Good enough?"}},
    {"llm.translate": {"id": "tr", "to": "English"}}]}
DRAFT = "Rain falls.\n\nIt stops."
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
results: list[bool] = []
calls: list[tuple[str, str, dict]] = []
world = {"state": "none", "spec": FLOW, "args": None, "text": DRAFT}


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def run_detail(rid):
    st = world["state"]
    plan = [{"id": "llm", "kind": "op", "op": "llm.complete", "status": "pending" if st == "queued" else "ok"},
            {"id": "ok", "kind": "gate", "status": {"queued": "pending", "waiting": "waiting"}.get(st, "answered")},
            {"id": "tr", "kind": "op", "op": "llm.translate", "status": "ok" if st == "done" else "pending"}]
    if st == "done" and world["text"] != DRAFT:
        plan[1]["text"] = world["text"]
    return {"run_id": rid, "pipeline": "poem", "ts": "2026-12-29T10:00:00Z", "spec": world["spec"], "args": world["args"],
            "steps": [] if st == "queued" else [{"step_id": "llm", "status": "ok", "out": DRAFT, "out_type": "text"}],
            "state": {"queued": "queued", "waiting": "paused", "done": "done"}[st], "ahead": 2 if st == "queued" else None,
            "plan": plan, "waiting_gate": {"id": "ok", "prompt": "Good enough?", "text": DRAFT} if st == "waiting" else None}


def answer(route):
    req = route.request
    path = req.url.split(":8098", 1)[1].split("?")[0]
    body = req.post_data_json if req.method == "POST" and req.post_data else {}
    if req.method == "POST":
        calls.append((req.method, path, body))
    out = {}
    if path == "/sr/pipeline/ops":
        out = VOCAB
    elif path == "/sr/pipeline/flows":
        out = {"flows": [{"name": "poem", "file": "poem", "steps": 3, "description": "", "tags": []}]}
    elif path == "/sr/pipeline/runs":
        out = {"runs": [{"run_id": "q", "pipeline": "poem", "state": "queued", "ts": "2026-12-29T10:00:00Z"}]}
    elif path.startswith("/sr/pipeline/flow/"):
        out = FLOW
    elif path == "/pipeline/run":
        world.update(state="queued", spec=body["spec"], args=body.get("args"))
        out = {"result": {}}
    elif path.startswith("/sr/pipeline/run/"):
        if world["state"] == "none":
            return route.fulfill(status=404, json={})
        out = run_detail(path.rsplit("/", 1)[1])
    elif path == "/inbox":
        out = {"items": [{"id": "i1", "run_id": world.get("rid"), "response_schema": {"properties": {"approved": {"type": "boolean"}}}}]}
    elif path.endswith("/resolve"):
        world.update(state="done", text=body.get("text", DRAFT))
        out = {"result": {"ok": True}}
    return route.fulfill(status=200, json=out, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"})


def vocabulary():
    from mora02_core.pipeline import vocab
    return vocab.to_dict()


VOCAB = json.loads(json.dumps(vocabulary(), default=str))


def main() -> int:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(REPO / "apps/pilot/ui")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception:
            browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.set_default_timeout(8000)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script("localStorage.setItem('pilot_token','test')")
        page.route("**/*:8098/**", answer)
        page.route(lambda u: ":8098" in u, answer)
        shot = lambda name: SHOTS and page.screenshot(path=str(SHOTS / f"{name}.png"))  # noqa: E731
        page.goto(f"http://127.0.0.1:{server.server_port}/next/flows.html#flow=poem")
        page.wait_for_selector(".lab-chain > .vocab")
        spec = lambda: page.evaluate("window.vocabLab.flow()")  # noqa: E731
        record(spec() == FLOW["steps"], "a flow comes back as it was read", json.dumps(spec())[:90])

        # the prompt becomes something every run is asked for
        page.locator(".lab-chain > .vocab").first.click()
        root = page.locator(".lab-chain > .vocab--large .input-source").first
        root.locator(".body > .select-chip-step").click()
        root.locator(".menu > .select-chip-step[data-source=start]").click()
        page.wait_for_timeout(400)
        shot("1-builder-at-start")
        record(spec()[0]["llm.complete"].get("prompt") == {"arg": "prompt", "default": "write about rain"},
               "what was typed becomes the suggestion", json.dumps(spec()[0]))
        root.locator(".input-source-field").fill("")
        record(spec()[0]["llm.complete"].get("prompt") == {"arg": "prompt"}, "emptied it asks without one", json.dumps(spec()[0]))

        # the Runner: the field is the question
        page.locator(".lab-switch .select-switch-option[data-value=runner]").click()
        page.wait_for_timeout(500)
        run = page.locator(".body > .header .action > .trigger:visible").first
        run.click()
        page.wait_for_timeout(500)
        record(not any(p == "/pipeline/run" for _, p, _ in calls), "without an answer nothing is started",
               page.locator(".body > .header .title .meta:visible").first.inner_text())
        field = page.locator(".lab-chain .input-source[data-source=start] .input-source-field").first
        record(field.is_visible() and page.evaluate("document.activeElement.classList.contains('input-source-field')"), "the cursor stands in the field")
        shot("2-runner-asks")
        page.keyboard.type("write about snow")
        run.click()
        page.wait_for_timeout(1500)
        sent = next((b for _, p, b in calls if p == "/pipeline/run"), {})
        record(sent.get("args") == {"prompt": "write about snow"} and sent["spec"]["steps"][0]["llm.complete"]["prompt"] == {"arg": "prompt"},
               "the answer goes to the run, not into the flow", json.dumps(sent.get("args")))
        record("queued, 2 runs before it" in page.locator(".body > .header .title .meta:visible").first.inner_text(), "a waiting run says so",
               page.locator(".body > .header .title .meta:visible").first.inner_text())
        shot("3-queued")

        # the stop: the text is corrected where it is approved
        world.update(state="waiting", rid=sent["run_id"])
        text = page.locator(".lab-chain > .gate--large .stage .text")
        text.wait_for()
        record(text.inner_text() == DRAFT, "the stop shows the text")
        text.click()
        page.keyboard.press("Control+End")
        page.keyboard.type(" Then sun.")
        page.wait_for_timeout(5500)   # two rounds of reading the run again
        record(text.inner_text() == DRAFT + " Then sun.", "the correction outlives the reading of the run", repr(text.inner_text()))
        shot("4-corrected")
        page.locator(".lab-chain > .gate--large .actions .trigger.tone-blue").click()
        page.wait_for_timeout(1200)
        said = next((b for _, p, b in calls if p.endswith("/resolve")), {})
        record(said == {"response": {"approved": True}, "text": DRAFT + " Then sun."}, "approve sends it along", json.dumps(said))
        page.wait_for_timeout(1500)
        shown = page.locator(".lab-chain > .gate--large .stage .text")
        record(shown.count() and shown.inner_text().endswith("Then sun.") and shown.get_attribute("contenteditable") is None,
               "afterwards the stop shows what was approved, no longer writable")
        shot("5-done")
        page.locator(".lab-switch .select-switch-option[data-value=builder]").click()
        page.wait_for_timeout(400)
        record(spec()[0]["llm.complete"].get("prompt") == {"arg": "prompt"}, "back in the Builder the flow is what it was", json.dumps(spec()[0]))
        record(not errors, "no script errors", "; ".join(errors)[:200])
        browser.close()
    print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
