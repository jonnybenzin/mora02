#!/usr/bin/env python3
"""The page to try the new pixel movements on (pixel-next.html), in a browser.

    venv/ui-check/bin/python tests/ui/test_pixel_next.py [--shots DIR]
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

UI = Path(__file__).resolve().parents[2] / "apps/pilot/ui"
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
results = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(UI)))
threading.Thread(target=web.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{web.server_port}/pixel-next.html"
LIT = "() => { const c = document.querySelector('canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; }"

with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch()
    except Exception:
        browser = pw.chromium.launch(channel="chromium")
    page = browser.new_page(viewport={"width": 1200, "height": 1000}, accept_downloads=True)
    errors, sent = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: sent.append(r.method) if r.method != "GET" else None)
    page.goto(URL)
    page.wait_for_function("document.querySelectorAll('#c-film option').length > 40")
    page.wait_for_timeout(300)
    page.wait_for_function(f"({LIT})() > 100", timeout=5000)
    record(True, "something is drawn")
    start = page.url
    page.locator("#c-move").select_option("zoom")
    record(not page.locator("#c-turns").is_visible() and page.locator("#c-dir").input_value() == "in", "what does not count is not there")
    page.locator("#undo").click()
    record(page.locator("#c-move").input_value() == "morph" and page.locator("#c-turns").is_visible(), "Back")
    dark = []
    for i, name in enumerate(page.locator(".presets button").all_inner_texts()):
        page.locator(".presets button").nth(i).click()
        page.wait_for_timeout(700)
        if page.evaluate(LIT) < 50:
            dark.append(name)
        if SHOTS and name in ("Vortex in", "Labyrinth", "Circle in"):
            page.locator("canvas").screenshot(path=SHOTS / f"px-{name.replace(' ', '-')}.png")
    record(not dark, "every preset plays", dark)
    page.get_by_label("Lock Turns").click()
    turns, links = page.locator("#c-turns").input_value(), set()
    for _ in range(25):
        page.locator("#roll").click()
        links.add(page.url)
    record(len(links) == 25 and page.evaluate("document.querySelector('#c-turns').value") == turns and page.locator("#c-film").input_value() == "loader", "Random: always another one, what is locked stays")
    other = browser.new_page()
    other.on("pageerror", lambda e: errors.append(str(e)))
    other.goto(page.url)
    other.wait_for_function("document.querySelectorAll('#c-film option').length > 40")
    other.wait_for_timeout(200)
    record(other.url == page.url and other.evaluate("[...document.querySelectorAll('.row input, .row select')].map(n => n.checked || n.value).join()") == page.evaluate("[...document.querySelectorAll('.row input, .row select')].map(n => n.checked || n.value).join()"), "the link brings the same settings")
    other.goto(URL + "#move=nonsense&dir=%3Cb%3E&turns=9999&film=nope")
    other.reload()
    other.wait_for_timeout(500)
    record(other.locator("#c-move").input_value() == "morph" and other.evaluate("document.querySelector('#c-turns').value") == "8", "a broken link does no harm")
    with page.expect_download() as got:
        page.locator("#save").click()
    svg = Path(got.value.path()).read_text()
    record(svg.startswith("<svg") and "<animate" in svg and "NaN" not in svg, "the SVG", f"{len(svg) // 1024} KB")
    if SHOTS:
        page.locator("#fresh").click()
        page.wait_for_timeout(700)
        page.screenshot(path=SHOTS / "px-page.png", full_page=True)
    phone = browser.new_page(viewport={"width": 390, "height": 800})
    phone.goto(start)
    phone.wait_for_timeout(900)
    record(phone.evaluate("document.documentElement.scrollWidth") <= 390, "fits a phone")
    if SHOTS:
        phone.screenshot(path=SHOTS / "px-phone.png")
    record(not errors and not sent, "no errors, nothing is written", errors + sent)
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
