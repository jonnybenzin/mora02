#!/usr/bin/env python3
"""Let Penpot lay a file out again after a script wrote to it.

Why: the server stores what `update-file` sends and computes nothing. A list whose row was
hidden, a text that got longer, a new gap: the frame keeps its old size until an open editor
touches it, and the designer finds broken lists (reproduced 2026-12-29: 278 px stored, 276
after a touch). This opens the file in a headless editor, runs the same `recalculate` as the
button in the plugin (apps/penpot-doctor/plugin.js) on every page asked for, and lets the
editor save.

    penpot-recalc.py FILE                      every page, tell what would change, save nothing
    penpot-recalc.py FILE --write              and save (a snapshot is taken first)
    penpot-recalc.py FILE --pages 01,02        only pages whose name starts like this
    penpot-recalc.py FILE --shots DIR          a picture of each page afterwards

The file's tab must be closed. Needs Playwright with full Chromium and the graphics card: the
editor lays out in WebGL. Setup and auth: see penpot_api.py.
"""
import argparse
import concurrent.futures
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import ROOT_ID, Penpot, read_token  # noqa: E402

PLUGIN = os.path.join(HERE, "..", "apps", "penpot-doctor", "plugin.js")
GPU = ["--enable-gpu", "--use-gl=angle", "--use-angle=gl-egl", "--ignore-gpu-blocklist"]
CTX = "window['\u0275context']"   # the plugin interface as the editor itself holds it
SIZES = f"() => Object.fromEntries({CTX}.currentPage.findShapes({{}}).map(s => [s.id, [s.name, s.type, s.width, s.height]]))"


def recalc_page(base: str, token: str, team: str, fid: str, page: dict, write: bool, shots: str | None) -> str:
    from playwright.sync_api import sync_playwright
    code = re.search(r"/\* recalculate:begin \*/(.*?)/\* recalculate:end \*/", open(PLUGIN, encoding="utf-8").read(), re.S).group(1)
    saves = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium", args=GPU)
        ctx = browser.new_context(viewport={"width": 1900, "height": 1300})

        def pass_on(route):
            url = route.request.url
            if "update-file" in url and not write:
                return route.abort()
            route.continue_(headers={**route.request.headers, "authorization": f"Token {token}"})
        for pattern in ("**/api/**", "**/assets/**"):
            ctx.route(pattern, pass_on)
        tab = ctx.new_page()
        tab.on("response", lambda r: saves.append(r.status) if "update-file" in r.url else None)
        tab.goto(f"{base}/#/workspace?team-id={team}&file-id={fid}&page-id={page['id']}")
        tab.wait_for_function(f"{CTX} && {CTX}.currentPage && {CTX}.currentPage.id === '{page['id']}'", timeout=60000)
        tab.wait_for_timeout(5000)      # fonts, then the editor measures the texts
        before, t = tab.evaluate(SIZES), time.time()
        result = tab.evaluate(f"async () => {{ {code}; return recalculate({CTX}, false) }}")
        tab.wait_for_timeout(2000)
        after = tab.evaluate(SIZES)
        while True:                     # until nothing moves any more
            tab.wait_for_timeout(1500)
            now = tab.evaluate(SIZES)
            if now == after or time.time() - t > 60:
                break
            after = now
        took = time.time() - t
        if write:
            tab.wait_for_timeout(4000)  # the editor saves by itself, a moment after the last change
        if shots:
            tab.screenshot(path=os.path.join(shots, f"recalc-{page['name'][:2]}.png"))
        browser.close()
    if write and (not saves or any(s >= 400 for s in saves)) and before != after:
        sys.exit(f"{page['name']}: the editor did not save ({saves})")
    moved = [(b[0], b[2:], after[i][2:]) for i, b in before.items() if i in after and max(abs(p - q) for p, q in zip(b[2:], after[i][2:])) > 0.5]
    lines = [f"{page['name']}: {result['count']} layouts, {len(moved)} sizes changed, {took:.0f} s" + (f", saved {len(saves)}x" if write else "")]
    lines += [f"    left alone: {z['name']} ({len(z['traps'])}x a frame on Fit whose content is all Fill: {', '.join(sorted(set(z['traps'])))})" for z in result["skipped"]]
    lines += [f"    {n}: {b[0]:.0f} x {b[1]:.0f} -> {a[0]:.0f} x {a[1]:.0f}" for n, b, a in moved[:15]]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--pages", default="")
    ap.add_argument("--shots")
    ap.add_argument("--base", default=os.environ.get("PENPOT_VIEWER_URL", "http://localhost:8101"),
                    help="must be Penpot's public URI, or its API calls fail CORS")
    args = ap.parse_args()
    api = Penpot()
    fid = api.resolve_file(args.file)
    f = api.file(fid)
    index = f["data"]["pagesIndex"]
    want = [z.strip() for z in args.pages.split(",") if z.strip()]
    todo = [index[p] for p in f["data"]["pages"] if len(index[p]["objects"]) > 1 and (not want or index[p]["name"].startswith(tuple(want)))]
    assert all(ROOT_ID in p["objects"] for p in todo)
    if args.write:
        api.snapshot(fid, "before recalculate")
    # one page after the other when saving (each save raises the revision), a few at once when only looking
    with concurrent.futures.ProcessPoolExecutor(1 if args.write else 3) as pool:
        for line in pool.map(recalc_page, *zip(*[(args.base.rstrip("/"), read_token(), f["teamId"], fid, p, args.write, args.shots) for p in todo])):
            print(line, flush=True)


if __name__ == "__main__":
    main()
