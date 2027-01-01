#!/usr/bin/env python3
"""The poetry page: word after word, the right template for each, poem after poem.

Offline: the UI is served from this checkout, poems and templates are answered here, with short times.

    venv/ui-check/bin/python tests/ui/test_poetry.py [--ui DIR]
"""
from __future__ import annotations

import functools
import http.server
import json
import re
import sys
import threading
import time
from email.utils import formatdate
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
UI = Path(sys.argv[sys.argv.index("--ui") + 1]) if "--ui" in sys.argv else REPO / "apps/pilot/ui"
POEMS = {"20261231-100000": {"title": "Old", "stanzas": [["one two."]]},
         "20261231-110000": {"title": "New Title", "stanzas": [["It hums. All \u2014", "night."], ["Then not"]]}}
NEWEST = {"title": "Third", "stanzas": [["last."]]}
PLAN: dict = {}
results: list[bool] = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def code(ch="#"):
    """A sample as the studio paints it: the page knows a code by its three corners."""
    eye = ["#######", "#.....#", "#.###.#", "#.###.#", "#.###.#", "#.....#", "#######"]
    rows = [e + "." * 15 + e for e in eye] + ["." * 29] * 15 + [e + "." * 22 for e in eye]
    return [r.replace("#", ch) for r in rows]


LOGO = ["." * 29] * 14 + ["." * 14 + "2" + "." * 14] + ["." * 29] * 14


def template(kind):
    frames = {"title": [LOGO, code("1"), LOGO], "default": [code(), code()], "sentence-out": [code(), LOGO], "break-out": [code(), LOGO], "break-in": [LOGO, code("2")], "end": [code(), LOGO, LOGO]}[kind]
    return {"name": kind, "grid": {"W": 29, "H": 29}, "inks": ["currentColor", "#808080", "#303030"],
            "motion": {"duration": 9000, "hold": 40, "glow": 0.2, "glowColor": "--color-blue-60", "clip": kind == "break-out"},
            "frames": [{"name": "a", "duration": 60, "rows": r} for r in frames]}


def answer(route):
    name = route.request.url.split("?")[0].rsplit("/", 1)[1][:-5]
    if name == "plan":
        route.fulfill(json=PLAN, headers={"Date": formatdate(time.time(), usegmt=True)}) if PLAN else route.fulfill(status=404)
    elif name == "index":
        route.fulfill(json=sorted(POEMS, reverse=True))
    elif name == "poetry-sentence-in":
        route.fulfill(status=404)
    elif name.startswith("poetry-"):
        route.fulfill(json=template(name[7:]))
    else:
        route.fulfill(json=POEMS[name])


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(UI)))
threading.Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch()
    except Exception:
        browser = pw.chromium.launch(channel="chromium")
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.route(re.compile(r"/(script-bot-assets/poetry|pixel)/.*\.json"), answer)
    page.add_init_script("""document.addEventListener('DOMContentLoaded', () => { window.log = [];
      new MutationObserver(ms => ms.forEach(m => { const s = m.target; if (m.attributeName === 'data-done')
        log.push([s.dataset.poem, s.dataset.kind, s.dataset.word, (s.querySelector('path[d]') || {getAttribute: () => ''}).getAttribute('fill')]); }))
        .observe(document.body, {subtree: true, attributes: true}); })""")
    page.goto(f"http://127.0.0.1:{server.server_port}/poetry/")
    end = time.time() + 20
    while time.time() < end:
        page.wait_for_timeout(100)
        log = page.evaluate("log")
        if len({e[0] for e in log}) == 2 and "20261231-120000" not in POEMS:
            POEMS["20261231-120000"] = NEWEST    # comes while the oldest plays
        if [e[0] for e in log].count("20261231-120000") >= 4:
            break
    steps = []
    for e in log:
        steps.append(e)
    first = [(e[1], e[2]) for e in steps if e[0] == "20261231-110000"]
    record(first == [("title", ""), ("title", "New"), ("title", "Title"), ("title", ""), ("default", "It"), ("default", "hums."), ("sentence-out", ""), ("default", "All \u2014"), ("default", "night."),
                      ("break-out", ""), ("break-in", "Then"), ("default", "not"), ("end", ""), ("end", "")], "the title between its pictures, words, the closing pictures, no code twice", json.dumps(first))
    order = [e[0] for i, e in enumerate(steps) if not i or steps[i - 1][0] != e[0]]
    record(order == ["20261231-110000", "20261231-100000", "20261231-120000"], "the newest, the older one, then the one that came meanwhile", str(order))
    ink = {e[1]: e[3] for e in steps if e[2]}
    record(ink == {"title": "#808080", "default": "rgb(255, 255, 255)", "break-in": "#303030"}, "each template's colour", str(ink))
    box = page.locator("svg").bounding_box()
    record(box["x"] >= 0 and box["x"] + box["width"] <= 390, "fits a phone", str(box))
    page.close()

    # by the plan: 40 words of 1.2 s, on air for 12 s when the first visitor comes
    look = {"size": 29, "motion": {}, "frames": [{"code": True, "ink": "", "duration": 400, "hold": 800, "glow": 0}]}
    poem = {"title": "Long", "stanzas": [[" ".join(f"w{i}" for i in range(38))]], "by": "Qwen"}
    POEMS.update({"20261231-130000": poem, "20261231-125900": {"title": "Before", "stanzas": [["x."]]}})
    start = time.time() * 1000 - 12000
    PLAN.update({"slots": [{"name": "20261231-130000", "at": start, "ms": 39 * 1200}, {"name": "20261231-125900", "at": start + 39 * 1200, "ms": 2 * 1200}],
                 "loop": 0, "newest": "20261231-130000", "cursor": "", "looks": {"title": look, "default": look}})
    errors: list[str] = []

    def visitor(wrong_clock=0):
        p = browser.new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.route(re.compile(r"/(script-bot-assets/poetry|pixel)/.*\.json"), answer)
        if wrong_clock:
            p.add_init_script(f"{{ const real = Date.now.bind(Date); Date.now = () => real() + {wrong_clock}; }}")
        p.goto(f"http://127.0.0.1:{server.server_port}/poetry/")
        return p

    def word(p, off=0):
        """The word on the page and the time it stood there."""
        p.wait_for_function("document.querySelector('svg').dataset.word")
        return p.evaluate("[document.querySelector('svg').dataset.word, Date.now()]")

    def due(ms):
        i = int((ms - start) // 1200)
        return "Long" if i < 1 else f"w{i - 1}"

    a = visitor()
    w, t = word(a)
    record(w == due(t) and w not in ("Long", "w0", "w1"), "whoever comes later joins where the poem is", f"{w}, due {due(t)}")
    b = visitor()
    word(b)
    pair = [p.evaluate("[document.querySelector('svg').dataset.word, Date.now()]") for p in (a, b)]
    record(all(not w or w == due(t) for w, t in pair), "a second visitor sees the same word", str(pair))
    c = visitor(-3600000)   # an hour behind
    w, t = word(c)
    record(abs(int(w[1:] or 0) - int(due(t + 3600000)[1:])) <= 1, "a wrong clock does not matter", f"{w}, due {due(t + 3600000)}")
    text = a.locator(".plain").text_content()
    record(text.startswith("Long\n\nw0 w1") and text.endswith("w37\n\npoem written by: Qwen\n31 December 2026, 13:00") and "Before" not in text, "the text out of sight is the poem on air")
    a.evaluate("const s = Date.now(); while (Date.now() - s < 3000);")   # the tab stood still
    a.wait_for_timeout(1300)
    w, t = word(a)
    record(w == due(t), "after standing still it is right again", f"{w}, due {due(t)}")
    # silence, and then the first poem: whoever waited sees it from its title on
    kept = dict(PLAN)
    PLAN.update({"slots": [], "loop": 0, "newest": "", "cursor": ""})
    d = visitor()
    d.wait_for_timeout(1500)
    record(not d.locator("svg path[d]").count(), "nothing on air: dark, and no error")
    PLAN.update({**kept, "slots": [{"name": "20261231-130000", "at": time.time() * 1000 + 7000, "ms": 39 * 1200}], "loop": 0})
    w, t = word(d)
    record(w == "Long", "the first poem comes without loading again, from its title on", w)
    record(not errors, "no errors", str(errors))
    browser.close()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
