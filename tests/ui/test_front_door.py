#!/usr/bin/env python3
"""The front door: /pilot/ opens the chat, and every screen loads whole.

Reads the served UI; calls to the Pilot are answered here, so nothing is started.
A file that a page asks for and does not get is a failure: this is what tells whether
a file went missing. The first UI stays reachable as old.html.

    venv/ui-check/bin/python tests/ui/test_front_door.py

Environment: PILOT_UI_URL (default http://127.0.0.1:8092/pilot/).
"""
import os
import sys

from playwright.sync_api import sync_playwright

UI = os.environ.get("PILOT_UI_URL", "http://127.0.0.1:8092/pilot/")
PAGES = ["", "old.html", *(f"next/{n}.html" for n in ("chat", "flows", "agents", "library", "pixel", "sessions", "dashboard")),
         "gallery.html", "vocab-lab.html", "pixel-lab.html", "motion-lab.html", "key-lab.html", "pixel-demo.html"]
results: list[bool] = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch()
    except Exception:
        browser = pw.chromium.launch(channel="chrome")
    for path in PAGES:
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        lost: list[str] = []
        page.add_init_script("localStorage.setItem('pilot_token','test')")
        page.route(lambda u: ":8098" in u, lambda r: r.fulfill(status=200, json={}, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"}))
        page.on("response", lambda r, lost=lost: lost.append(r.url) if r.status >= 400 and "/pilot/" in r.url else None)
        page.goto(UI + path)
        page.wait_for_timeout(1500)
        record(not lost, f"/{path or ' (front door)'} gets every file it asks for", ", ".join(sorted(set(lost)))[:300])
        if not path:
            record(page.url.endswith("/next/chat.html"), "the front door leads to the chat", page.url)
            record(page.locator("textarea:visible, [contenteditable=true]:visible").count() > 0, "a message can be typed there")
            page.locator(".sidebar .list--sessions .trigger", has_text="Show all").click()
            page.wait_for_url("**/next/sessions.html", timeout=5000)
            keys = page.locator(".sidebar .list--sessions .trigger")
            record(keys.count() == 1 and keys.get_attribute("aria-current") == "page", "Show all above the last sessions opens their page", page.url)
        page.close()
    browser.close()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
