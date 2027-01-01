#!/usr/bin/env python3
"""The filter bar above every list: library, flows and runs, skills and tools.

Offline: the UI is served from this checkout and every call is answered here.

    venv/ui-check/bin/python tests/ui/test_filter_bars.py [--shots DIR]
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
FLOWS = [{"name": n, "file": n, "description": d, "tags": t, "updated": "", "steps": 2} for n, d, t in (
    ("poem-clip", "A poem as a film", ["video", "demo"]), ("sketch", "Über a sketch", ["image", "demo"]), ("a-flow-with-a-rather-long-name", "", ["image", "once"]))]
RUNS = [{"run_id": f"r{i}", "pipeline": p, "state": s, "steps_done": 1, "steps_total": 2, "ts": "2026-12-30T10:00:00Z"} for i, (p, s) in enumerate(
    (("poem-clip", "done"), ("poem-clip", "failed"), ("sketch", "done")))]
OUTPUTS = [{"agent": "poet", "at": "2027-01-01T09:00:00+00:00", "tool": "poem_publish", "title": "Rust Has Time. Or not", "poem": "20270101-090000"},
           {"agent": "scout", "at": "2026-12-31T09:00:00+00:00", "tool": "flow_run", "title": "", "url": "http://h/comfyui/wip/harbour%20night.png"},
           {"agent": "scout", "at": "2026-12-30T09:00:00+00:00", "tool": "flow_run", "title": "Report · sum", "text": "Three models."}]


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        listing = {"/comfyui/wip/": [{"name": "harbour night.png", "type": "file", "mtime": "Wed, 31 Dec 2026 09:00:00 GMT", "size": 9}, {"name": "chair.png", "type": "file", "mtime": "Tue, 30 Dec 2025 09:00:00 GMT", "size": 5}]}.get(self.path)
        if listing is None:
            return super().do_GET()
        raw = json.dumps(listing).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


broken = False   # the service does not know the outputs yet


def answer(route):
    path = re.sub(r"^https?://[^/]+", "", route.request.url)
    out, status = {}, 200
    if path.startswith("/sr/pipeline/flows"):
        out = {"flows": FLOWS}
    elif path.startswith("/sr/pipeline/runs"):
        out = {"runs": RUNS}
    elif path.startswith("/sr/agents/outputs/poems/"):
        out = {"title": "Rust Has Time", "text": "I wait.\n\nI rust."}
    elif path.startswith("/sr/agents/outputs"):
        skip = int(re.search(r"skip=(\d+)", path).group(1))   # in two pages
        out, status = ({}, 404) if broken else ({"outputs": OUTPUTS[:2], "next": 2} if not skip else {"outputs": OUTPUTS[2:], "next": None}, 200)
    elif path.startswith("/sr/agents/roster"):
        out = {"agents": [{"id": "poet", "label": "Poet"}, {"id": "scout", "label": "Scout"}]}
    elif path.startswith("/sr/agents/skills"):
        out = {"skills": [{"name": n, "description": "", "agents": [], "files": [], "source": "repo"} for n in ("briefing", "recherche")]}
    elif path.startswith("/sr/agents/tools"):
        out = {"tools": []}
    route.fulfill(status=status, body=json.dumps(out), content_type="application/json", headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})


ui = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(REPO / "apps/pilot/ui")))
threading.Thread(target=ui.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{ui.server_port}/next/"

with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch(args=["--disable-gpu"])
    except Exception:
        browser = pw.chromium.launch(channel="chromium", args=["--disable-gpu"])
    page = browser.new_page(viewport={"width": 1500, "height": 950})
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(f"{e} {(e.stack or '')[:300]}"))
    page.route(re.compile(r"^https?://[^/]+:8098/"), answer)
    bar = page.locator(".filter-bar:visible")

    def shot(name):
        if SHOTS:
            page.wait_for_timeout(500)
            page.screenshot(path=SHOTS / f"{name}.png")

    def choose(n, words):
        bar.locator(".select-pulldown:visible").nth(n).locator(".field").click()
        bar.locator(".option:visible", has_text=words).click()
        page.wait_for_timeout(150)

    def chip(words):
        bar.locator(".select-chip", has_text=re.compile(f"^{words}$")).click()
        page.wait_for_timeout(150)

    def even(what):
        boxes = [e.bounding_box() for e in bar.locator(".bar > .input:visible, .bar > .select-pulldown:visible").all()]
        record({round(b["height"]) for b in boxes} == {32} and len({round(b["y"]) for b in boxes}) == 1, f"{what}: field and pulldowns are one height, on one line", boxes[0])

    # the library
    page.goto(BASE + "library.html")
    cards = page.locator(".content[data-view=files] .masonry .column > *")
    page.wait_for_function("document.querySelectorAll('.content[data-view=files] .masonry .column > *').length === 4")
    even("library")
    record(cards.locator(".title").all_inner_texts()[0] == "Rust Has Time. Or not" and "Poet" in cards.nth(0).inner_text(), "a poem stands among the files and names its agent", cards.nth(0).inner_text())
    shot("bar-library")
    choose(1, "Scout")
    record(sorted(cards.locator(".title").all_inner_texts()) == ["Report · sum", "harbour night"] and page.url.endswith("#agent=scout"), "made by: a picture of a flow and a text", cards.locator(".title").all_inner_texts())
    chip("Images")
    record(cards.count() == 1, "with a kind")
    chip("Images")
    choose(1, "All agents")
    record(cards.count() == 4 and "#" not in page.url, "pressing the lit chip again, and all agents: all files")
    field = bar.locator(".input-field")
    label = bar.locator(".input > .label")
    field.click()
    page.wait_for_timeout(300)
    record(label.evaluate("e => getComputedStyle(e).visibility") == "visible", "the field's words stay when it is clicked")
    field.press_sequentially("poet")
    record(label.evaluate("e => getComputedStyle(e).visibility") == "hidden" and cards.count() == 1, "they go with what is typed; an agent's name finds its work")
    page.keyboard.press("Escape")
    record(cards.count() == 4 and label.evaluate("e => getComputedStyle(e).visibility") == "visible", "Escape empties the field")
    page.goto(BASE + "flows.html")
    page.goto(BASE + "library.html#agent=poet")
    cards.first.wait_for()
    page.wait_for_timeout(400)
    record(cards.count() == 1 and bar.locator(".select-pulldown .value").nth(1).inner_text() == "Poet", "See all: the address chooses the agent")
    cards.first.click()
    page.get_by_text("I rust.").wait_for()
    record(True, "a poem opens with its lines")
    page.go_back()
    page.wait_for_timeout(300)
    record(cards.count() == 1, "Back: still that agent's")
    broken = True
    page.goto(BASE + "flows.html")
    page.evaluate("sessionStorage.clear()")
    page.goto(BASE + "library.html")
    page.wait_for_function("document.querySelectorAll('.content[data-view=files] .masonry .column > *').length === 2")
    record(True, "without the outputs the files stand all the same")
    page.locator(".header .select-switch-option[data-value=wiki]:visible").click()
    bar.wait_for()
    even("wiki")

    # flows and runs
    page.goto(BASE + "flows.html")
    tiles = page.locator(".content[data-view=catalogue] .card-tile")
    page.wait_for_function("document.querySelectorAll('.content[data-view=catalogue] .card-tile').length === 3")
    record(bar.locator(".select-chip").all_inner_texts() == ["All Flows", "demo", "image"], "the catalogue's chips: the tags that several flows carry", bar.locator(".select-chip").all_inner_texts())
    chip("demo")
    record(tiles.count() == 2 and bar.locator(".select-chip[aria-pressed=true] svg").is_visible(), "a tag, ticked")
    bar.locator(".input-field").fill("uber")
    record(tiles.count() == 1, "and a word in the description, accents or not")
    bar.locator(".input-field").fill("nothing")
    page.get_by_text("No flow fits this choice.").wait_for()
    shot("bar-catalogue")
    page.locator(".view-tab:visible", has_text="Runs").click()
    rows = page.locator(".content[data-view=runs] .list-row:visible")
    rows.first.wait_for()
    even("runs")
    choose(0, "poem-clip")
    record(rows.count() == 2, "the runs of one flow")
    chip("Failed")
    record(rows.count() == 1, "that failed")
    choose(0, "sketch")
    page.get_by_text("No run fits this choice.").wait_for()
    chip("All Runs")
    record(rows.count() == 1, "all states again")
    shot("bar-runs")

    page.goto(BASE + "agents.html")
    page.locator(".view-tab:visible", has_text="Skills").click()
    minis = page.locator(".content[data-view=skills] .card-mini")
    page.wait_for_function("document.querySelectorAll('.content[data-view=skills] .card-mini').length === 2")
    bar.locator(".input-field").fill("brief")
    record(minis.count() == 1, "skills are searched")

    # a phone
    phone = browser.new_page(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    phone.set_default_timeout(8000)
    phone.on("pageerror", lambda e: errors.append(str(e)))
    phone.route(re.compile(r"^https?://[^/]+:8098/"), answer)
    for screen in ("library", "sessions", "flows"):
        phone.goto(BASE + screen + ".html")
        phone.locator(".filter-bar:visible").wait_for()
        phone.wait_for_timeout(500)
        high = phone.locator(".filter-bar:visible .input-field").bounding_box()["height"]
        over = phone.evaluate("document.documentElement.scrollWidth")
        record(high >= 44 and over <= 390, f"phone, {screen}: high enough for a finger, nothing sticks out", f"{high} {over}")
        if SHOTS:
            phone.screenshot(path=SHOTS / f"bar-phone-{screen}.png")
    record(not errors, "no script errors", errors)

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
