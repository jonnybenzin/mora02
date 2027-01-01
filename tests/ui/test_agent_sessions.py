#!/usr/bin/env python3
"""The agent's page and the list of all sessions: past chats, whose sessions, outputs, roll out.

Offline: the UI is served from this checkout and every call to the Pilot is answered here.

    venv/ui-check/bin/python tests/ui/test_agent_sessions.py [--shots DIR]
"""
import functools
import http.server
import json
import re
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
results = []
AGENTS = [{"id": i, "label": n, "description": "", "opening": "", "active": True, "model": "llama-local/current", "skills": [], "tools": []} for i, n in (("poet", "Poet"), ("scout", "Scout"))]
SESSIONS = [{"session_id": s, "title": t, "summary": "", "messages": 2, "model": "", "models": "Qwen", "cost_usd": 0, "agent": a, "updated_at": f"2026-12-3{n}T10:00:00Z", "started_at": ""}
            for n, (s, t, a) in enumerate((("s1", "A plain chat", ""), ("s2", "A poem on rust", "poet")))]
OLD = {**SESSIONS[1], "session_id": "s3", "title": "An old poem", "updated_at": "2026-11-01T10:00:00Z"}   # beyond what the plain list holds
LOG = {"turns": 2, "seconds": 185, "tools": ["web_read"], "last_failed": True}
asked = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def answer(route):
    path = re.sub(r"^https?://[^/]+", "", route.request.url)
    asked.append(path)
    out = {}
    if path.startswith("/sr/agents/roster"):
        out = {"agents": AGENTS}
    elif path.startswith("/sr/agents/skills"):
        out = {"skills": []}
    elif path.startswith("/sr/agents/tools"):
        out = {"tools": []}
    elif path.startswith("/sr/agents/models"):
        out = {"models": []}
    elif path.startswith("/sr/agents/drift"):
        out = {"drift": ["changed: poet/agent.json"]}
    elif path.startswith("/sr/agents/limits"):
        out = {"limits": []}
    elif path.endswith("/orders"):
        out = {"orders": [], "repeats": [], "sends": []}
    elif "/outputs" in path:
        out = {"outputs": [], "next": None}
    elif path.endswith("/detail"):
        out = {"manifest": {**AGENTS[0], "tools": {"allow": []}}, "soul": "You write.", "files": {}}
    elif path.startswith("/sessions"):
        out = {"sessions": [{**s, **LOG} for s in (SESSIONS[1], OLD)] if "agent=poet" in path else [] if "agent=scout" in path else SESSIONS}
    elif path.startswith("/session/"):
        out = {"session_id": "s3", "agent": "poet", "busy": False, "messages": [{"role": "user", "content": "An old poem?", "timestamp": ""}, {"role": "assistant", "content": "Rust.", "timestamp": "", "data": {"agent": "poet"}}]}
    route.fulfill(status=200, body=json.dumps(out), content_type="application/json", headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})


ui = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(REPO / "apps/pilot/ui")))
threading.Thread(target=ui.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{ui.server_port}/next/"
CENTRE = "s => { const r = [...document.querySelectorAll(s)].filter(e => e.offsetParent)[0].getBoundingClientRect(); return Math.round(r.left + r.width / 2); }"
SWITCH = ".body > .header .select-switch"

with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch()
    except Exception:
        browser = pw.chromium.launch(channel="chromium")
    page = browser.new_page(viewport={"width": 1500, "height": 950})
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(f"{e} {(e.stack or str())[:300]}"))
    page.route(re.compile(r"^https?://[^/]+:8098/"), answer)

    def shot(name):
        if SHOTS:
            page.wait_for_timeout(500)
            page.screenshot(path=SHOTS / f"{name}.png")

    page.goto(BASE + "agents.html")
    page.locator(".card-teaser").first.wait_for()
    icon = page.locator('.iconsright [aria-label="outputs"]')
    record(not icon.is_visible(), "the overview has no icon for outputs")
    page.locator(".card-teaser").first.click()
    icon.wait_for()
    middle, chat = page.evaluate(CENTRE, SWITCH), page.evaluate(CENTRE, ".content .talk")
    record(abs(middle - chat) <= 1, "the switch and the thread stand on one middle", f"{middle} {chat}")
    icon.click()
    panel = page.locator(".sidebar-outputs")
    panel.get_by_text("Nothing made yet.").wait_for()
    page.wait_for_timeout(600)
    record(page.evaluate(CENTRE, ".content .talk") == chat, "the open panel does not push the thread")
    shot("agent-outputs")
    page.keyboard.press("Escape")
    icon.wait_for()
    record(not panel.count(), "Escape closes the panel")

    icon.click()
    panel.wait_for()
    page.locator(SWITCH + "-option[data-value=builder]:visible").click()
    roll, save = page.locator(".header[data-view=builder] .action > .trigger").all()
    roll.wait_for()
    page.wait_for_timeout(900)
    record(not panel.count() and not icon.is_visible(), "the builder: the panel is closed, its icon gone")
    a, b = roll.bounding_box(), save.bounding_box()
    record(roll.inner_text() == "Roll out" and a["y"] == b["y"] and a["x"] + a["width"] < b["x"], "roll out stands beside Save", f"{a} {b}")
    record(page.evaluate(CENTRE, SWITCH) == middle, "the switch has not moved")
    head, body = (page.locator(s).bounding_box()["x"] for s in (".header[data-view=builder] .input-title-field", ".content[data-view=builder] .blocks > .block >> nth=0"))
    record(abs(head - body) <= 1, "the name stands over the sections", f"{head} {body}")
    drawer = page.locator(".edge-drawer").bounding_box()["y"]
    record(drawer > b["y"] + b["height"] + 100, "the drawer starts under the icons, not over the header", drawer)
    shot("agent-builder")

    page.goto(BASE + "agents.html#agent=poet")
    page.locator(".header[data-view=chat] .action > .trigger").first.click()
    rows = page.locator(".rows .list-row")
    page.wait_for_url("**/sessions.html#agent=poet")
    page.wait_for_function("document.querySelectorAll('.rows .list-row').length === 2")
    record(rows.locator("> .title").all_inner_texts() == ["A poem on rust", "An old poem"], "past chats: that agent's alone, also those the plain list does not reach")
    said = rows.first.locator("> .text").inner_text()
    record("3 min" in said and "1 tool" in said and "failed" in said, "a row says how the turns went", said)
    shot("sessions-agent")

    def choose(words):
        page.locator(".filter-bar .select-pulldown:visible .field").click()
        page.locator(".filter-bar .option:visible", has_text=words).click()

    record(page.locator(".filter-bar .select-pulldown:visible .value").inner_text() == "Poet", "the pulldown names the agent")

    def chip(words):
        return page.locator(".filter-bar .select-chip", has_text=re.compile(f"^{words}$"))

    chip("Chats").click()
    page.get_by_text("A plain chat").last.wait_for()
    page.wait_for_timeout(300)
    record(rows.locator("> .title").all_inner_texts() == ["A plain chat"] and page.locator(".filter-bar .select-pulldown:visible .value").inner_text() == "All agents", "the chats without an agent; the agent is let go", rows.all_inner_texts())
    chip("Agents").click()
    page.wait_for_timeout(300)
    record(rows.locator("> .title").all_inner_texts() == ["A poem on rust", "An old poem"] and page.url.endswith("#kind=agents"), "the talks with any agent")
    chip("Agents").click()
    choose("Scout")
    page.get_by_text("No talks with Scout yet.").wait_for()
    record(not rows.count() and page.url.endswith("#agent=scout"), "an agent without talks; the address keeps the choice")
    choose("All agents")
    page.wait_for_timeout(300)
    record(rows.count() == 3 and "#" not in page.url, "all of them again")
    page.locator(".filter-bar .input-field").fill("rust")
    choose("Poet")
    page.wait_for_timeout(600)   # the pilot is asked too, and answers with both here: what it finds counts
    record(rows.count() == 2 and "agent=poet&q=rust" in page.url, "search and choice work together", rows.all_inner_texts())
    page.locator(".filter-bar .input-field").fill("")
    rows.nth(1).click()
    page.wait_for_url("**/agents.html#agent=poet&session=s3")
    page.get_by_text("Rust.").wait_for()
    record(True, "a talk opens on the agent's own page")
    record(not errors, "no script errors", errors)

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
