#!/usr/bin/env python3
"""Standing orders in the agent builder: made, shown, run, paused, changed, deleted.

The page is served from this checkout; the routes and the clock are the real ones over agents in
a temp folder; the turn itself is played by a stand-in.

    venv/ui-check/bin/python tests/ui/test_standing_orders.py [--shots DIR]     (python3 needs fastapi)
"""
import functools
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib/mora02_core/src"))
from mora02_core.agents import calls  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
results = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


tmp = Path(tempfile.mkdtemp(prefix="orders-ui-"))
(tmp / "instances/poet").mkdir(parents=True)
(tmp / "poems").mkdir()
os.environ["MORA02_AGENTS_LOCAL_DIR"] = str(tmp)   # the record of calls goes there
MANIFEST = {"label": "Poet", "description": "Writes poems.", "active": True, "model": "llama-local/current", "skills": [], "tools": {"allow": ["read", "mora02__poem_publish"]}}
(tmp / "instances/poet/agent.json").write_text(json.dumps(MANIFEST))
(tmp / "instances/poet/SOUL.md").write_text("You write.\n")
SERVICE = """
import asyncio, sys, uvicorn
from fastapi import FastAPI, HTTPException
import agents, orders, outputs
async def turn(agent_id, req):
    await asyncio.sleep(1.5)
    if 'fail' in req.message: raise HTTPException(status_code=502, detail='Unknown agent id "poet".')
    return {'text': 'The poem Rust Has Time is published.'}
agents.post_agent_message = turn
app = FastAPI(lifespan=orders.clock); app.include_router(agents.router); app.include_router(orders.router); app.include_router(outputs.router)
uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')
"""
with socket.create_server(("127.0.0.1", 0)) as s:
    port = s.getsockname()[1]
env = {**os.environ, "POETRY_DIR": str(tmp / "poems"), "MORA02_SCRIPT_RUNNER_DATA": str(tmp / "data"), "MORA02_AGENTS_LOCAL_DIR": str(tmp), "MORA02_AGENTS_DIR": str(REPO / "agents"),
       "PYTHONPATH": f"{REPO}/lib/mora02_core/src:{REPO}/apps/script-runner/app"}
service = subprocess.Popen(["python3", "-c", SERVICE, str(port)], env=env)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


ui = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(REPO / "apps/pilot/ui")))
threading.Thread(target=ui.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{ui.server_port}"


CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"}


def answer(route):
    """Everything the page asks of the Pilot (it looks for it on 8098). None of it gets there."""
    r, path = route.request, re.sub(r"^https?://[^/]+", "", route.request.url)

    def give(body, status=200):
        route.fulfill(status=status, body=body if isinstance(body, bytes) else json.dumps(body), content_type="application/json", headers=CORS)

    if r.method == "OPTIONS":
        give({})
    elif path.startswith("/sr/agents/models"):
        give({"models": [{"key": "llama-local/current", "name": "local", "local": True, "loaded": "Qwen3-8B"}]})
    elif path.startswith("/sr/agents/drift"):
        give({"drift": []})
    elif path.startswith("/sr/"):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path[3:]}", r.post_data_buffer, method=r.method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as f:
                give(f.read(), f.status)
        except urllib.error.HTTPError as e:
            give(e.read(), e.code)
    else:
        give({"sessions": []} if path.startswith("/sessions") else {}, 200 if path.startswith("/sessions") else 404)


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/agents/poet/orders", timeout=2)
            break
        except OSError:
            time.sleep(0.25)
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception:
            browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page(viewport={"width": 1500, "height": 1300})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(re.compile(r"^https?://[^/]+:8098/"), answer)
        page.goto(f"{BASE}/next/agents.html#build=poet")
        form, cards = page.locator(".order-form"), page.locator(".order-cards")

        def shot(name):
            if SHOTS:
                page.wait_for_timeout(500)
                form.locator("xpath=..").screenshot(path=SHOTS / f"{name}.png")

        form.wait_for(state="visible", timeout=15000)
        page.wait_for_function("document.querySelectorAll('.order-form .option').length > 8")
        record(not form.locator(".row-text-third").first.is_visible(), "every hour: no time to set")
        shot("1-form")
        save = form.locator("> .trigger")
        save.click()
        page.wait_for_timeout(400)
        record("Not saved" in form.inner_text(), "without a text it says why")
        form.locator("textarea").fill("Write the next poem.")
        save.click()
        cards.locator(".card-mini").wait_for()
        card = cards.locator(".card-mini")
        record("every hour" in card.inner_text().lower() and "Next:" in card.inner_text(), "saved, unfolded, with its next time", repr(card.inner_text()))
        record(not form.is_visible(), "the list takes the form's place")
        record(json.loads((tmp / "instances/poet/agent.json").read_text()) == MANIFEST, "the agent itself is not changed by it")
        card.get_by_text("Run now").click()
        page.wait_for_function("/running/.test(document.querySelector('.order-cards').innerText)", timeout=4000)
        record(True, "run by hand: it shows that it runs")
        page.wait_for_function("/Rust Has Time/.test(document.querySelector('.order-cards').innerText)", timeout=9000)
        record("static-badge--green" in card.inner_html(), "then, by itself, what the agent said")
        shot("2-ran")
        card.get_by_text("Pause").click()
        page.wait_for_function("/Paused/.test(document.querySelector('.order-cards').innerText)")
        record(json.loads((tmp / "instances/poet/orders.json").read_text())["orders"][0]["active"] is False, "paused, at once and on disk")
        card.get_by_text("Edit").click()
        record(form.locator("textarea").input_value() == "Write the next poem.", "edit: back in the form")
        form.locator(".select-pulldown").first.locator(".field").click()
        form.get_by_role("option", name="Every Monday").click()
        record(form.locator(".row-text-third").first.is_visible(), "a day of the week has a time")
        form.locator("textarea").fill("Please fail, and take your time to say in many words what it was that went wrong.")
        form.locator(".row-text-third input").first.fill("9:30")
        form.locator(".row-starts input").fill("01/02/2027 00:00")
        shot("3-edit")
        save.click()
        page.wait_for_function("/every monday, 09:30/i.test(document.querySelector('.order-cards').innerText)")
        record(cards.locator(".card-mini").count() == 1, "changed, not doubled")
        card.get_by_text("Resume").click()
        page.wait_for_function("/Next: 01\\/02\\/2027 09:30/.test(document.querySelector('.order-cards').innerText)")
        card.get_by_text("Run now").click()
        page.wait_for_function("/Unknown agent/.test(document.querySelector('.order-cards').innerText)", timeout=9000)
        record("static-badge--red" in card.inner_html(), "a failure is red and says why")
        shot("4-failed")
        cards.locator(".take-out").click()
        record(cards.locator(".card-mini").count() == 1, "the cross asks first")
        cards.locator(".take-out").click()
        form.wait_for(state="visible")
        record(json.loads((tmp / "instances/poet/orders.json").read_text())["orders"] == [], "deleted, the blank form is back")
        page.goto(f"{BASE}/next/agents.html#build=")
        page.wait_for_timeout(600)
        for n in range(8):
            poem = {"title": f"Poem {n}" if n else "", "stanzas": [["I wake to a <b>ping."], ["I wait."]], "by": "Glimmer"}
            (tmp / f"poems/2027010{n + 1}-000025.json").write_text(json.dumps(poem))
            calls.record("poem_publish", agent="poet", made=calls.made("poem_publish", {"published": True, "name": f"2027010{n + 1}-000025"}))
        calls.record("poem_publish", agent="poet", made={"kind": "poem", "id": "20270109-000025"})   # its file is gone
        calls.record("poem_publish", agent="other", made={"kind": "poem", "id": "20270101-000025"})
        page.goto(f"{BASE}/next/agents.html#agent=poet")
        page.reload()
        page.locator('.iconsright .trigger[aria-label="outputs"]').click()
        out = page.locator(".sidebar-outputs .list-row > .rows > .title")
        out.first.wait_for(timeout=10000)
        more = page.locator(".sidebar-outputs > .actions > .trigger")
        record(out.all_inner_texts() == [f"Poem {n}" for n in range(7, 1, -1)] and more.is_visible(), "the outputs panel: what it has made, the newest first", out.all_inner_texts())
        more.click()
        page.wait_for_function("document.querySelectorAll('.sidebar-outputs .list-row').length === 8")
        record(out.all_inner_texts()[-2:] == ["Poem 1", "I wake to a <b>ping."] and not more.is_visible(), "the rest on demand; without a title its first line")
        out.first.click()
        over = page.locator("body > .overlay-asset")
        over.wait_for()
        record("Poem 7\n\nI wake to a <b>ping.\n\nI wait.\n\npoem written by: Glimmer" in over.locator(".media").inner_text(), "a click opens it like an asset", repr(over.locator(".media").inner_text()))
        if SHOTS:
            page.wait_for_timeout(500)
            page.screenshot(path=SHOTS / "10-overlay.png")
        page.keyboard.press("ArrowRight")
        record("Poem 6" in over.locator(".media").inner_text(), "the arrow leads to the next")
        page.keyboard.press("Escape")
        record(not over.count(), "Escape closes it")
        if SHOTS:
            page.screenshot(path=SHOTS / "9-outputs.png")
        record(not errors, "no errors", str(errors))
        browser.close()
finally:
    service.terminate()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
