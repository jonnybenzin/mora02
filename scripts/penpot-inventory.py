#!/usr/bin/env python3
"""Write an inventory of today's Pilot UI as boards onto a Penpot page.

Why this exists: the next Pilot gets a new information architecture, drawn in
Penpot before any code. The raw material for that decision is what the current
Pilot can do. This script lays that out as cards on its own page -- the pages of
the old shell as a tree (the sidebar sections of today), the cross-cutting tools
free-floating beside it -- so the designer can regroup them on the canvas.

Content only, no proposal: every card names what a page does and which backend
it talks to. Nothing on other pages is touched; re-running replaces the whole
inventory page (its boards are deleted first).

Usage:
  penpot-inventory.py FILE            write the page
  penpot-inventory.py FILE --dry-run  print the cards, write nothing
"""

import argparse
import importlib.util
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from penpot_api import ROOT_ID, Penpot, _geometry, add, frame, page_by_name, pages, rect, text  # noqa: E402

# penpot-scaffold.py owns the token → text style resolution; import it by path
# because of the hyphen in its file name.
_spec = importlib.util.spec_from_file_location("penpot_scaffold", os.path.join(HERE, "penpot-scaffold.py"))
_scaffold = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_scaffold)
Styles = _scaffold.Styles

PAGE = "05 inventory"
BEFORE = "99 scratch"          # the inventory page is inserted in front of this one
CARD_W = 300
PAD = 16
GAP = 16                       # vertical gap between cards
INDENT = 40                    # tree indent per level
COL_GAP = 120                  # gap between the tree and the free-floating column
GROUND = "surface.panel"
INK = "ink.primary"
INK_DIM = "ink.muted"
LINE = "ink.muted"

# --- the inventory -----------------------------------------------------------
# (title, what it does, backend). Backend names the services and routes the
# page talks to: Pilot = FastAPI :8098, SR = script-runner behind /sr, nginx =
# static listings on :8092.

HOME = ("Home", "Start screen: hero animation and one input. Text or an attachment is handed to Chat.",
        "no backend; app.js navigates to Chat")

SECTIONS = [
    ("LLMs", "Sidebar section, filled from the model registry. Pick the model of the session; switch the local llama.cpp profile.",
     "Pilot /models, /session/{sid}/model · SR /llm/profiles, /llm/switch", [
        ("Chat", "Streamed dialog with Claude or local Qwen. Markdown, code blocks, image lightbox, attach image, "
                 "message text to bucket. Slash commands are routed by prefix (no LLM): tools, search, context, "
                 "agents (/<agent> stays in the conversation until /exit). Inline widgets for music, voice, post.",
         "Pilot POST /chat/{sid} (SSE or JSON), /session/*, /costs/monthly · SR /agent/{id}/message, /agents/roster"),
     ]),
    ("HITL Inbox", "Section: the pipeline layer (flows, runs, decisions) and the agents.", "", [
        ("Inbox", "Human-in-the-loop decisions of paused pipeline runs: resolve or refile. Demo run button.",
         "Pilot /inbox, /inbox/{id}/resolve, /inbox/refile, /pipeline/run"),
        ("Runs", "Log of pipeline runs with per-run detail (steps, outputs, cost).",
         "SR /pipeline/runs, /pipeline/run/{id}"),
        ("Flows", "List of saved flows: open, save, delete, run. Library view of the vocabulary (ops + usage stats).",
         "SR /pipeline/flows, /pipeline/flow/{name}, /pipeline/run, /pipeline/ops, /pipeline/vocab-stats"),
        ("Flow Builder", "Compose a flow step by step from the ops vocabulary (separate page, reached from Flows).",
         "SR /pipeline/ops, /pipeline/flow/{name}, /pipeline/run"),
        ("Agents", "Roster of local agents: detail, edit, new, deploy, drift check. Skills, tools, models, roots, limits.",
         "SR /agents/*, /agents/deploy, /agents/drift"),
    ]),
    ("Apps", "Section: one page per generator or media tool. Most have download, create new, add to bucket.", "", [
        ("Image Gen", "Prompt to image via ComfyUI, variants, revise, download, bucket. Style packs: list, scan folder, upload, save.",
         "Pilot /chat (/img), /api/styles/*"),
        ("Expander", "Outpaint an uploaded image. Download, bucket, new.", "Pilot /upload/comfyui, /chat (/expand)"),
        ("Upscaler", "Upscale an uploaded image. Download, bucket, new.", "Pilot /upload/comfyui, /chat (/upscale)"),
        ("Gifer", "Images to GIF: upload, arrange, per-frame duration, result, redo, download, bucket.",
         "SR /session/create, /upload/{sid}, /run/gifer, /preview, /finalize-session"),
        ("Clipper", "Images and videos to one clip: upload, arrange, durations, download, bucket.",
         "SR /run/clipper (same session flow as Gifer)"),
        ("Typer", "Text rendered onto an image: arrange, edit, download.", "SR /run/typer"),
        ("Pixeltext", "3D pixel-cube typography, single or multi word, templates and preview.",
         "blender-worker :8097 /templates, /preview, /render · nginx /pixeltext"),
        ("Excalidraw", "Embedded whiteboard (iframe of the external service).", "Excalidraw :8102"),
        ("Video Gen", "Video from prompt or start image, status polling, download, bucket, last frame to bucket.",
         "Pilot /vid/generate, /vid/status/{id}, /upload/comfyui"),
        ("TTS Gen", "Text to speech with a voice library, upload own voice, engine status.",
         "SR /tts/generate, /tts/voices, /tts/voices/upload, /tts/chatterbox/status"),
        ("Music Gen", "Music from prompt, optional audio upload, status polling, download.",
         "Pilot /music/generate, /music/status/{id}, /upload/comfyui-audio"),
        ("Post Editor", "Social posts as drafts: new, save, media upload; filter all/draft/ready/published. "
                        "A host timer publishes 'ready' posts.", "Pilot /posts, /posts/{id}, /upload/post-media"),
        ("Penpot (link)", "External link, opens the design tool.", "Penpot :8101"),
    ]),
    ("Library", "Section: what the machine has written or produced.", "", [
        ("Wiki", "Reads the kompendium: Atlas, Glossar, Bash, ADR tabs, search, wiki links, back history. "
                 "Also Vocabulary table and X-Ray tab.", "nginx /wiki/*.md"),
        ("Files", "Browse generated output: images, video, music, TTS, tool assets. Sort, filter, lightbox, delete.",
         "nginx listings /comfyui/wip/*, /tool-assets/* · Pilot DELETE /api/files/delete"),
        ("Upload", "Upload source material into a target folder or style pack; recent uploads.",
         "Pilot /upload/source, /upload/source/recent, /api/styles/upload"),
    ]),
    ("Machine Room", "Section: the state of the machine and links into the other services.", "", [
        ("Dashboard", "Service status grid (llama.cpp, Pilot, Baserow, SR, SearXNG, ComfyUI, Penpot, Excalidraw, nginx), "
                      "FREE GPU MEMORY, TTS engine start/stop, refresh.", "pings each service · SR /vram/free, /tts/chatterbox/*"),
        ("X Ray", "Repository scans as HTML (bubbles or grid view), run a new scan.", "nginx /xray/<date>/"),
        ("Style Guide", "Colours and type of the old UI, generated from design-tokens.css.", "static"),
        ("Baserow (link)", "External link to the data layer.", "Baserow :8085"),
        ("ComfyUI (link)", "External link to the image backend.", "ComfyUI :8188"),
        ("Dify / Active Pieces (dead links)", "Both services were retired in the container audit; the menu entries remain.", "none"),
    ]),
    ("Settings", "Footer entry. Page says 'coming soon'; settings.js holds a slider and a prompt field without a page.",
     "Pilot /session/{sid}/system-prompt (unused)", []),
]

FLOATING = [
    ("Bucket", "Collects images, text and video from any tool into a side panel; float button on the left edge; "
               "save, load, clear. Items attach to chat or tools.", "Pilot /bucket/save, /bucket/list, /bucket/{id}"),
    ("Feedback", "Float button: type, severity, page, text, screenshot. Lands in the Baserow feedback table.",
     "Pilot /feedback"),
    ("Slash commands", "/img /vid /expand /upscale (ComfyUI) · /gif /typ /clip /stock (SR) · /music /voice (widgets) "
                       "· /pix · /search (SearXNG) · /ctx (sessions, costs, known issues) · /post · /done · /<agent>",
     "classifier.py, prefix match"),
    ("Session & costs", "One session per page load (model, system prompt, status, end). Every answer books its cost "
                        "to Baserow; weekly and monthly summary.", "Pilot /session/*, /costs/monthly · Baserow bot_sessions, bot_costs"),
    ("Auth", "Shared token, asked once in the browser; fetch wrapper adds it to every call.", "auth.js, token middleware"),
    ("Mobile menu", "Hamburger and overlay menu; collapsed sidebar shows icon flyouts per section.", "app.js"),
    ("Page loader", "Pages are HTML fragments fetched into one content container; each has an init function.",
     "pages/*.html, js/*.js"),
]


# --- building ------------------------------------------------------------------

def card(st: Styles, name: str, x: float, y: float, title: str, what: str, backend: str, *, role="h3") -> list[dict]:
    """One board with title, description and backend line. Returns [board, texts...]."""
    board = frame(f"inv/{name}", x, y, CARD_W, 10, fill=st.color(GROUND), tokens={"fill": GROUND})
    objs = [board]
    cy = y + PAD
    t = text("title", x + PAD, cy, CARD_W - 2 * PAD, title, parent=board["id"],
             style=st.typo(role, INK), tokens={"typography": f"typo.{role}", "fill": INK})
    objs.append(t)
    cy += t["height"] + 6
    if what:
        w = text("what", x + PAD, cy, CARD_W - 2 * PAD, what, parent=board["id"],
                 style=st.typo("small", INK), tokens={"typography": "typo.small", "fill": INK})
        objs.append(w)
        cy += w["height"] + 6
    if backend:
        b = text("backend", x + PAD, cy, CARD_W - 2 * PAD, backend, parent=board["id"],
                 style=st.typo("meta", INK_DIM), tokens={"typography": "typo.meta", "fill": INK_DIM})
        objs.append(b)
        cy += b["height"]
    h = cy - y + PAD
    board.update(_geometry(x, y, CARD_W, h))
    board["proportion"] = CARD_W / h
    return objs


def line(name, x, y, w, h, color) -> dict:
    return rect(name, x, y, w, h, parent=ROOT_ID, fill=color, tokens={"fill": LINE})


def build(st: Styles, page_id: str) -> list[dict]:
    objs = []
    ink_line = st.color(LINE)
    x0, y0 = 0, 0

    intro = text("intro", x0, y0, 2 * CARD_W + COL_GAP,
                 "Inventory of the Pilot as it runs today (2026-11-05). Content only, no proposal: the tree is the "
                 "sidebar of the old shell, the column on the right holds what works across pages. Each card says "
                 "what a page does and which backend it talks to. Regroup freely.",
                 parent=ROOT_ID, style=st.typo("body", INK), tokens={"typography": "typo.body", "fill": INK})
    objs.append(intro)
    y = y0 + intro["height"] + 2 * GAP

    # root
    root = card(st, "root", x0, y, "Pilot today", "Shell: sidebar with sections, collapsible; one content area.",
                "apps/pilot/ui/index.html", role="h2")
    objs += root
    y += root[0]["height"] + GAP
    home = card(st, "home", x0 + INDENT, y, *HOME)
    objs += home
    spine_top = root[0]["y"] + root[0]["height"]
    objs.append(line("stub home", x0 + INDENT // 2, home[0]["y"] + 20, INDENT // 2, 2, ink_line))
    y += home[0]["height"] + GAP

    for sec_title, sec_what, sec_backend, children in SECTIONS:
        sec = card(st, f"section {sec_title.lower()}", x0 + INDENT, y, sec_title, sec_what, sec_backend)
        objs += sec
        objs.append(line(f"stub {sec_title.lower()}", x0 + INDENT // 2, sec[0]["y"] + 20, INDENT // 2, 2, ink_line))
        y += sec[0]["height"] + GAP
        for title, what, backend in children:
            c = card(st, title.lower(), x0 + 2 * INDENT, y, title, what, backend)
            objs += c
            objs.append(line(f"stub {title.lower()}", x0 + INDENT + INDENT // 2, c[0]["y"] + 20, INDENT // 2, 2, ink_line))
            y += c[0]["height"] + GAP
        if children:
            last_stub_y = objs[-1]["y"]
            objs.append(line(f"spine {sec_title.lower()}", x0 + INDENT + INDENT // 2,
                             sec[0]["y"] + sec[0]["height"], 2, last_stub_y - (sec[0]["y"] + sec[0]["height"]) + 2, ink_line))
    # the main spine, from the root down to the last section's stub
    last_section_stub = max(o["y"] for o in objs if o["name"].startswith("stub ") and o["x"] == x0 + INDENT // 2)
    objs.append(line("spine root", x0 + INDENT // 2, spine_top, 2, last_section_stub - spine_top + 2, ink_line))

    # free-floating column
    fx = x0 + 2 * INDENT + CARD_W + COL_GAP
    fy = y0 + intro["height"] + 2 * GAP
    head = card(st, "floating", fx, fy, "Across pages", "Not a page: reachable from everywhere or working underneath.",
                "", role="h2")
    objs += head
    fy += head[0]["height"] + GAP
    for title, what, backend in FLOATING:
        c = card(st, f"float {title.lower()}", fx, fy, title, what, backend)
        objs += c
        fy += c[0]["height"] + GAP
    return objs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    api = Penpot()
    file_id = api.resolve_file(args.file)
    file = api.rpc("get-file", {"id": file_id})
    st = Styles(file, api.font_ids(file["teamId"]))
    changes = []

    page = page_by_name(file, PAGE)
    if page is None:
        page_id = str(uuid.uuid4())
        changes.append({"type": "add-page", "id": page_id, "name": PAGE})
        names = [p["name"] for p in pages(file)]
        index = names.index(BEFORE) if BEFORE in names else len(names)
        changes.append({"type": "mov-page", "id": page_id, "index": index})
        bg = next((p.get("background") for p in pages(file) if p.get("background")), None)
        if bg:
            changes.append({"type": "mod-page", "id": page_id, "background": bg})
    else:
        page_id = page["id"]
        # Replace the previous inventory: only root-level shapes of this page, nothing else.
        for oid, o in page["objects"].items():
            if oid != ROOT_ID and o.get("parentId") == ROOT_ID:
                changes.append({"type": "del-obj", "id": oid, "pageId": page_id})

    objs = build(st, page_id)
    changes += [add(o, page_id) for o in objs]
    boards = [o for o in objs if o["type"] == "frame"]
    print(f"{len(boards)} boards, {len(objs)} shapes, {len(changes)} changes")
    if args.dry_run:
        for b in boards:
            print(f"  {b['name']:<42} {b['x']:>5.0f} {b['y']:>5.0f} {b['width']:>4.0f}x{b['height']:.0f}")
        return
    api.snapshot(file_id, "inventory: pilot today")
    print("revn", api.update(file_id, changes))
    after = page_by_name(api.rpc("get-file", {"id": file_id}), PAGE)
    kinds = {}
    for o in after["objects"].values():
        kinds[o["type"]] = kinds.get(o["type"], 0) + 1
    print("on page", PAGE, kinds)


if __name__ == "__main__":
    main()
