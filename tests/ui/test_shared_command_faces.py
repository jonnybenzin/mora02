#!/usr/bin/env python3
"""A command in the chat while it runs and when it is done: one drawn face for all, under the
command's own title. Every call to the Pilot is answered here; nothing runs.

    venv/ui-check/bin/python tests/ui/test_shared_command_faces.py [--shots DIR] [--web URL]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))

from playwright.sync_api import sync_playwright  # noqa: E402

from mora02_core.pipeline import vocab  # noqa: E402

WEB = sys.argv[sys.argv.index("--web") + 1] if "--web" in sys.argv else "http://127.0.0.1:8092/pilot/next/"
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
VOCAB = json.loads(json.dumps(vocab.to_dict(), default=str))
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"}
results: list[bool] = []
held: list = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


def answer(route):
    path = route.request.url.split(":8098", 1)[1].split("?")[0]
    if path == "/pipeline/run" and route.request.method == "POST":
        held.append(route)   # the run hangs until the test lets it end
        return
    out = {}
    if path == "/sr/pipeline/ops":
        out = VOCAB
    elif path == "/session/create":
        out = {"session_id": "00000000-0000-0000-0000-000000000001", "id": 1}
    route.fulfill(status=200, json=out, headers=CORS)


def face(page):
    return page.evaluate("""() => { const el = document.querySelector('.chat-thread .vocab--command'); if (!el) return null;
      const t = el.querySelector('.header .input-title'); const p = el.querySelector(':scope > .panel');
      return {face: el.dataset.face, op: el.dataset.op, title: t.querySelector('.input-title-field').placeholder, label: t.querySelector('.label').textContent,
              w: Math.round(p.getBoundingClientRect().width), border: getComputedStyle(p).borderTopColor} }""")


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for cmd, title in (("/img", "Generate Image"), ("/vid", "Generate Video"), ("/sketch", None)):
        held.clear()
        page = browser.new_page(viewport={"width": 1280, "height": 1100})
        errors: list[str] = []
        page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
        page.route("**://*:8098/**", answer)
        page.goto(WEB + "chat.html")
        page.wait_for_timeout(1200)
        box = page.locator(".chat-composer textarea").first
        box.fill(cmd)
        box.press("Enter")
        box.fill("a red fox")
        box.press("Enter")
        page.wait_for_timeout(900)
        now = face(page)
        drawn = page.evaluate("""async cmd => { const d = new DOMParser().parseFromString(await (await fetch('gallery.html')).text(), 'text/html');
            const op = {'/img': 'image.generate', '/vid': 'video.generate', '/sketch': 'image.render'}[cmd];
            return d.querySelector(`[data-command="${op}"][data-face="default"] .input-title .label`).textContent }""", cmd)
        if now and now["face"] == "busy":
            record(now["title"] == now["label"] == drawn and (title is None or drawn == title), f"{cmd} runs under its own title", str(now))
            if SHOTS:
                page.screenshot(path=SHOTS / f"face-busy-{cmd[1:]}.png")
            if held:
                held[0].fulfill(status=500, json={"detail": "stopped by the test"}, headers=CORS)
                page.wait_for_timeout(500)
                record(face(page)["face"] in ("default", "edit"), f"{cmd} comes back to its settings after an error", face(page)["face"])
        else:   # it must be handed something first: the settings stay
            record(now and now["face"] == "default" and now["title"] == drawn, f"{cmd} waits on its settings", str(now))
        # the done face as the page itself would show it
        record(page.evaluate("""async () => { const d = new DOMParser().parseFromString(await (await fetch('gallery.html')).text(), 'text/html');
            return ['busy', 'done'].every(f => d.querySelectorAll(`.vocab--command[data-face="${f}"]`).length === 1) }"""), "one busy and one done face in the gallery")
        record(not errors, f"{cmd}: no script error", "; ".join(errors[:2]))
        page.close()
    browser.close()
print(f"{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
