#!/usr/bin/env python3
"""Edit Image with its modes (Builder, chat) and the Library's file page, in a browser.

The pages and the Library's file lists come from the web server of this machine, read only.
Every call to the Pilot is answered here: nothing runs, nothing is uploaded, nothing is deleted.

    venv/ui-check/bin/python tests/ui/test_edit_image_and_library.py [--shots DIR]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))

from playwright.sync_api import sync_playwright  # noqa: E402

from mora02_core.pipeline import vocab  # noqa: E402

WEB = "http://127.0.0.1:8092/pilot/next/"
VOCAB = json.loads(json.dumps(vocab.to_dict(), default=str))
MODES = VOCAB["families"]["image.edit"]["ops"]
LABEL = {o["name"]: o["label"] for o in VOCAB["ops"]}
PARAMS = {o["name"]: {p["name"] for p in o["params"]} for o in VOCAB["ops"]}
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
FLOW = {"name": "probe", "description": "", "steps": [
    {"image.generate": {"id": "first", "in": "none", "prompt": "a house"}},
    {"image.generate": {"id": "second", "in": "none", "prompt": "a tree"}},
    {"image.upscale": {"id": "third", "factor": 2}}]}
results: list[bool] = []
calls: list[tuple[str, str, str]] = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


def answer(route):
    req = route.request
    path = req.url.split(":8098", 1)[1].split("?")[0]
    if req.method != "GET":
        calls.append((req.method, path, "" if "upload" in path else (req.post_data or "")))
    out = {}
    if path == "/sr/pipeline/ops":
        out = VOCAB
    elif path == "/sr/pipeline/flows":
        out = {"flows": [{"name": "probe", "file": "probe", "steps": 3, "description": "", "tags": []}]}
    elif path.startswith("/sr/pipeline/flow/"):
        out = FLOW
    elif path == "/session/create":
        out = {"session_id": "00000000-0000-0000-0000-000000000001", "id": 1}
    elif path == "/upload/source" or path == "/api/files/delete":
        out = {"success": True}
    route.fulfill(status=200, json=out, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})


def rows(form):
    return form.evaluate("""f => [...f.querySelectorAll('[data-param]')].filter(e => e.offsetParent).map(e => e.dataset.param)""")


def choose(page, form, op):
    row = form.locator('[data-param="mode"]').first
    row.locator(".field").first.click()
    row.locator(".option", has_text=LABEL[op]).first.click()
    page.wait_for_timeout(400)


def main() -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        errors: list[str] = []

        def open_(name, height=1400):
            page = browser.new_page(viewport={"width": 1500, "height": height})
            page.set_default_timeout(6000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script("localStorage.setItem('pilot_token','test')")
            page.route(lambda u: ":8098" in u, answer)
            page.goto(WEB + name)
            page.wait_for_timeout(1500)
            return page
        shot = lambda page, name: SHOTS and page.screenshot(path=str(SHOTS / f"{name}.png"))  # noqa: E731

        # ---- chat
        page = open_("chat.html")
        box = page.locator(".chat-composer .field textarea").first
        box.click()
        box.type("/edit")
        page.wait_for_timeout(300)
        record("/edit-image" in page.locator(".chat-composer .suggestions").inner_text(), "/edit-image is among the suggestions")
        for typed, op in (("/edit-image", MODES[0]), ("/upscale", "image.upscale"), ("/expand", "image.expand")):
            page.goto(WEB + "chat.html")
            page.wait_for_timeout(1200)
            box = page.locator(".chat-composer .field textarea").first
            box.fill(typed)
            page.keyboard.press("Enter")   # the word becomes a chip ...
            page.wait_for_timeout(200)
            page.keyboard.press("Enter")   # ... and the chip is sent
            card = page.locator(".vocab--command").first
            card.wait_for()
            page.wait_for_timeout(400)
            head = card.inner_text().replace("\n", " | ")
            record(card.count() and LABEL[op] in head, f"{typed} opens the card on {LABEL[op]}", head[:110])
        shot(page, "edit-image-chat")
        page.close()

        # ---- Library, one file
        page = open_("library.html")
        page.wait_for_selector(".masonry .column > *")
        page.locator(".masonry .column > *").first.click()
        page.wait_for_timeout(900)
        meta = lambda: page.locator(".top > .meta:visible").first.inner_text()  # noqa: E731
        first = meta()
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(500)
        second = meta()
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(500)
        record(first.startswith("1 of") and second.startswith("2 of") and meta() == first, "the arrow keys leaf through", f"{first} -> {second} -> {meta()}")
        shot(page, "library-file")
        gone = page.locator(".trigger:visible", has_text="Delete").first
        gone.click()
        page.wait_for_timeout(200)
        asked = page.locator(".trigger:visible", has_text="Really delete?")
        record(asked.count() == 1 and not calls_to("/api/files/delete"), "Delete asks once more on the same button, nothing sent yet")
        page.wait_for_timeout(4300)
        record(asked.count() == 0 and not calls_to("/api/files/delete"), "left alone it calms down")
        page.locator(".trigger:visible", has_text="Delete").first.click()
        page.locator(".trigger:visible", has_text="Really delete?").first.click()
        page.wait_for_timeout(900)
        record(len(calls_to("/api/files/delete")) == 1, "the second press deletes that one file and goes on", meta())
        page.goto(WEB + "library.html")
        page.wait_for_timeout(1200)

        # ---- Library, upload
        page.locator(".header .action > .trigger:visible", has_text="pload").first.click()
        zone = page.locator(".input-drop:visible").first
        record(zone.count() == 1, "the blue button opens the drop zone")
        png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2f36d5e0000000049454e44ae426082")
        with page.expect_file_chooser() as picked:
            zone.click()
        picked.value.set_files([{"name": "check.png", "mimeType": "image/png", "buffer": png}])
        page.wait_for_timeout(2500)
        record(len(calls_to("/upload/source")) == 1, "a picture is sent once", page.locator(".note[role=status]:visible").first.inner_text())
        page.close()

        # ---- Builder
        page = open_("flows.html#flow=probe", 1600)
        page.wait_for_selector(".lab-chain > .vocab")
        steps = page.evaluate("window.vocabLab.flow()")
        record(steps == FLOW["steps"], "a flow with Edit Image comes back as it was read", json.dumps(steps)[:200])
        last = page.locator(".lab-chain > .vocab").last
        if "vocab--large" not in (last.get_attribute("class") or ""):
            last.click()
            page.wait_for_timeout(400)
        form = page.locator(".lab-chain > .vocab--large").last
        form.locator('.input-source[data-param="prompt"] .input-source-field').first.fill("a red door")
        for op in MODES:
            choose(page, form, op)
            form = page.locator(".lab-chain > .vocab--large").last
            shown = set(rows(form)) - {"mode", "in"}
            record(shown == PARAMS[op], f"{LABEL[op]} shows its own rows and no others", sorted(shown) if shown == PARAMS[op] else f"shown {sorted(shown)}, its own {sorted(PARAMS[op])}")
        choose(page, form, "image.edit")
        now = page.evaluate("window.vocabLab.flow()")[-1]
        record(now.get("image.edit", {}).get("prompt") == "a red door", "the prompt survives leafing through the modes", json.dumps(now))
        shot(page, "edit-image-builder")
        # the row on top: which picture comes in
        root = form.locator('.row-source-fourth[data-param="in"] .input-source').first
        root.locator(".body > .select-chip-step").first.click()
        offers = root.locator(".menu > .select-chip-step").all_inner_texts()
        record([o.lower() for o in offers] == ["previous", "01 first", "02 second"], "the row on top offers previous and the picture steps above", offers)
        root.locator(".menu > .select-chip-step").nth(1).click()
        page.wait_for_timeout(400)
        now = page.evaluate("window.vocabLab.flow()")[-1]
        record(now["image.edit"].get("in") in ("first", ["first"]), "an earlier step is written as in", json.dumps(now))
        page.close()
        record(not errors, "no script errors", "; ".join(errors)[:300])
        browser.close()
    print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
    return 0 if all(results) else 1


def calls_to(path):
    return [c for c in calls if c[1] == path]


if __name__ == "__main__":
    sys.exit(main())
