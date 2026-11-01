#!/usr/bin/env python3
"""Render a Penpot board the way Penpot draws it: a PNG from the shared viewer.

Why: the gallery compiler is our own translation of the file, so it cannot
prove what Penpot shows. API writes need a look at Penpot itself; this is
that look without a human at the screen. The viewer is opened headless with a
share link (view access, no login), zoom 100 %, and the board is cropped out.

Setup: create a share link in Penpot (viewer -> Share, all pages) and put its
share-id into docker/.env as PENPOT_SHARE_ID, next to PENPOT_ACCESS_TOKEN.
Playwright with Chromium must be installed for the host python.

Usage:
  penpot-view.py BOARD [--page PAGE] [--out DIR] [--share ID] [--scale N]
  penpot-view.py "comp/setting" --page "02 components"
Output: <out>/<board>_<YYMMDD-HHMM>.png (default output/_default/gallery).
"""

import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from penpot_api import ENV_FILE, Penpot, pages  # noqa: E402

ROOT = "00000000-0000-0000-0000-000000000000"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output", "_default", "gallery")


def read_share_id() -> str | None:
    sid = os.environ.get("PENPOT_SHARE_ID")
    if not sid and os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            if line.startswith("PENPOT_SHARE_ID="):
                sid = line.strip().split("=", 1)[1].strip().strip("\"'")
    # the whole viewer link pasted instead of the id: take its share-id parameter
    if sid and "share-id=" in sid:
        sid = re.search(r"share-id=([0-9a-f-]{36})", sid).group(1)
    return sid or None


def norm(name: str) -> str:
    return re.sub(r"\s*/\s*", "/", name or "").strip()


def find_board(api: Penpot, file_ref: str, board: str, page_name: str | None):
    """(file_id, page, board shape) for a board named like `comp/setting` on any page."""
    fid = api.resolve_file(file_ref)
    f = api.file(fid)
    for pg in pages(f):
        if page_name and pg["name"] != page_name:
            continue
        for o in pg["objects"].values():
            if o.get("parentId") == ROOT and o["type"] == "frame" and norm(o.get("name", "")) == norm(board):
                return fid, pg, o
    sys.exit(f"board {board!r} not found" + (f" on page {page_name!r}" if page_name else ""))


def render(fid: str, page: dict, board: dict, share_id: str, out_dir: str, scale: float, base: str) -> str:
    from PIL import Image
    from playwright.sync_api import sync_playwright
    w, h = int(board["width"] * scale) + 160, int(board["height"] * scale) + 200
    w, h = min(w, 6000), min(h, 6000)
    os.makedirs(out_dir, exist_ok=True)
    stamp = time.strftime("%y%m%d-%H%M")
    slug = re.sub(r"[^a-z0-9]+", "-", norm(board["name"]).lower()).strip("-")
    path = os.path.join(out_dir, f"{slug}_{stamp}.png")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        pg = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
        # the viewer takes the board directly by frame-id; the breadcrumb must name it,
        # otherwise the share link does not cover this page and the viewer shows a login
        url = (f"{base}/#/view?file-id={fid}&page-id={page['id']}&section=interactions"
               f"&share-id={share_id}&frame-id={board['id']}")
        pg.goto(url, wait_until="networkidle")
        pg.wait_for_timeout(1500)
        text = norm(pg.locator("body").inner_text())
        if norm(board["name"]) not in text:
            sys.exit("the viewer does not show the board: does the share link cover this page? "
                     f"(header: {text[:120]!r})")
        pg.wait_for_timeout(2500)   # fonts and images
        pg.screenshot(path=path)
        browser.close()
    # crop to the board: everything that is not the viewer's background
    im = Image.open(path).convert("RGB")
    bg = im.getpixel((5, im.height // 2))
    px = im.load()
    xs, ys = [], []
    step = 4
    for y in range(60, im.height - 60, step):       # skip the viewer's header and footer bars
        for x in range(0, im.width, step):
            if max(abs(px[x, y][i] - bg[i]) for i in range(3)) > 6:
                xs.append(x)
                ys.append(y)
    if xs:
        im.crop((max(min(xs) - 8, 0), max(min(ys) - 8, 0), min(max(xs) + 8, im.width), min(max(ys) + 8, im.height))).save(path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("--file", default="mora02_UI")
    ap.add_argument("--page")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--share", default=None, help="share-id, or the whole viewer link (default: PENPOT_SHARE_ID from env or docker/.env)")
    ap.add_argument("--scale", type=float, default=1.0, help="device scale factor (2 = retina)")
    ap.add_argument("--base", default=os.environ.get("PENPOT_VIEWER_URL", "http://localhost:8101"),
                    help="the viewer must be loaded under Penpot's public URI, or its API calls fail CORS")
    args = ap.parse_args()
    share = args.share or read_share_id()
    if not share:
        sys.exit("no share id: pass --share or set PENPOT_SHARE_ID in docker/.env")
    api = Penpot()
    fid, page, board = find_board(api, args.file, args.board, args.page)
    path = render(fid, page, board, share, os.path.abspath(args.out), args.scale, args.base.rstrip("/"))
    print(path)


if __name__ == "__main__":
    main()
