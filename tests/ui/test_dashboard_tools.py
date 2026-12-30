#!/usr/bin/env python3
"""The dashboard's row "Tools": four triggers, each opens its tool in a new tab.

Offline: the UI is served from this checkout, calls to the Pilot are answered here and the
tools themselves are not visited.

    venv/ui-check/bin/python tests/ui/test_dashboard_tools.py [--ui DIR] [--shots DIR]
"""
from __future__ import annotations

import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]


def option(name, default=None):
    return Path(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


UI, SHOTS = option("--ui", REPO / "apps/pilot/ui"), option("--shots")
WANT = {"Baserow": ":8085/", "ComfyUI": "localhost:8188/", "Motion Studio": "http://localhost:8092/pilot/motion-lab.html", "Pixel Studio": "/next/pixel.html"}
results: list[bool] = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


SERVICES = {"services": [{"label": n, "state": "ok", "port": 8000 + i, "detail": "", "container": n} for i, n in enumerate(("llama", "Pilot", "Baserow", "ComfyUI"))]}
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(UI)))
threading.Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch()
    except Exception:
        browser = pw.chromium.launch(channel="chrome")
    context = browser.new_context(viewport={"width": 1500, "height": 1100})
    context.add_init_script("localStorage.setItem('pilot_token','test')")
    context.route(lambda u: ":8098" in u, lambda r: r.fulfill(status=200, json=SERVICES if "services" in r.request.url else {},
                  headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"}))
    context.route(lambda u: ":8085" in u or ":8188" in u, lambda r: r.fulfill(status=200, body="there"))
    # the step in between is served from this checkout; what reaches ComfyUI must not look foreign, it answers 403 then
    context.route("http://localhost:8092/pilot/comfyui.html", lambda r: r.fulfill(status=200, content_type="text/html", body=(UI / "comfyui.html").read_text()))
    context.route("http://localhost:8092/pilot/motion-lab.html", lambda r: r.fulfill(status=200, body="there"))
    page = context.new_page()
    page.goto(f"http://127.0.0.1:{server.server_port}/next/dashboard.html")
    page.wait_for_timeout(1500)
    row = page.locator(".rows > .row", has=page.locator(".typo-h3", has_text="Tools"))
    record(row.count() == 1 and row.is_visible(), "the row is there")
    keys = row.locator(".trigger")
    record(keys.all_inner_texts() == list(WANT), "with its four triggers", str(keys.all_inner_texts()))
    services = page.locator(".typo-h3", has_text="Services").bounding_box()
    record(services and row.bounding_box()["y"] > services["y"], "under the services")
    for name, end in WANT.items():
        with context.expect_page() as opened:
            keys.filter(has_text=name).click()
        tab = opened.value
        if name == "ComfyUI":
            tab.wait_for_url("**localhost:8188/")
        record(end in tab.url, f"{name} opens in a new tab", tab.url)
        tab.close()
    record(page.url.endswith("/next/dashboard.html"), "the dashboard stays where it was")
    for width in (1500, 390):
        page.set_viewport_size({"width": width, "height": 1100})
        page.wait_for_timeout(500)
        row.scroll_into_view_if_needed()
        boxes = [k.bounding_box() for k in keys.all()]
        record(all(b and b["x"] >= 0 and b["x"] + b["width"] <= width for b in boxes), f"nothing sticks out at {width} px", str([round(b["x"] + b["width"]) for b in boxes]))
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"dash-{width}.png"))
    browser.close()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
