#!/usr/bin/env python3
"""Measure the whole gallery and report what changed since the last run.

Why: the compiler has one reading path for every component, so a change made
for one component reaches all of them. The check has to be as wide as the
compiler, not as wide as the attention of whoever made the change. Two layers:

  css      the compiled CSS per component (primitives.css + components.css,
           split at the `/* type */` headers): which components' rules changed,
           and by how many lines
  measure  every component in the live gallery, every state card: width, height
           and the box of each part, from a headless browser

  rules    what must hold whatever was there before: no part sticks out of the
           part that holds it, none is cut off by it, no two parts of a row or a
           column lie over one another, no card measures nothing. Checked on the
           gallery and on the compiled screens, for every part at every depth -
           and on the pages where real data stands in the drawn forms (LIVE): the
           builder's sidebar with every vocabulary's label, and the chat with each
           command's form open. The gallery shows a component with the three short
           names it was drawn with; "Download Stock Photo" in a part fixed at 166 px
           was cut off in the builder for eleven days and no report said so
           (2026-12-19)

css and measure are compared with the snapshot before (a wanted change, a redraw
in Penpot, simply makes the new snapshot the reference). That comparison cannot
see a fault that was there from the start: three pulldowns lay over one another
in the form for weeks, and every report said "no change". The rules are not
compared, they are listed on every run; one that was not there the last time is
marked NEW.

Usage:
  gallery-check.py                 snapshot + report against the previous snapshot
  gallery-check.py snapshot        snapshot only (e.g. before a compiler change)
  gallery-check.py report [A] [B]  compare two snapshot files (default: last two)
  gallery-check.py rules           only the rules, on the pages as they are now
Snapshots: output/_default/gallery/check/<YYMMDD-HHMMSS>.json
"""

import hashlib
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "..", "apps", "pilot", "ui")
OUT = os.path.join(HERE, "..", "output", "_default", "gallery", "check")
URL = os.environ.get("GALLERY_URL", "http://127.0.0.1:8092/pilot/gallery.html")

MEASURE_JS = """
() => {
  const out = {};
  const sections = [...document.querySelectorAll('h2')];
  for (const h2 of sections) {
    const type = h2.textContent.trim();
    if (!type || type === 'Findings' || type === 'icons') continue;
    // everything up to the next h2 belongs to this component; only the page-ground rows
    let el = h2.nextElementSibling; const roots = [];
    while (el && el.tagName !== 'H2') {
      if (el.matches('.row.on-page')) {
        for (const r of el.querySelectorAll('.cell > *, .comp-grid > *')) {
          if (r.classList.contains('cap') || r.classList.contains('comp-grid')) continue;
          roots.push(r);
        }
      }
      el = el.nextElementSibling;
    }
    out[type] = roots.map(r => {
      const b = r.getBoundingClientRect();
      const parts = [...r.querySelectorAll(':scope > *')].map(p => {
        const q = p.getBoundingClientRect();
        const name = (p.className && p.className.baseVal !== undefined ? p.className.baseVal : p.className || p.tagName).toString().split(' ').filter(c => !c.startsWith('typo-') && c !== 'prim-reset')[0] || p.tagName.toLowerCase();
        if (getComputedStyle(p).display === 'none') return {part: name, hidden: true, x: 0, y: 0, w: 0, h: 0};   // no box: the eye is off
        return {part: (p.className && p.className.baseVal !== undefined ? p.className.baseVal : p.className || p.tagName).toString().split(' ').filter(c => !c.startsWith('typo-') && c !== 'prim-reset')[0] || p.tagName.toLowerCase(),
                x: Math.round(q.left - b.left), y: Math.round(q.top - b.top), w: Math.round(q.width), h: Math.round(q.height)};
      });
      return {cls: r.className.toString().replace(/\\s*typo-\\S+/g, '').trim(), w: Math.round(b.width), h: Math.round(b.height), parts};
    });
  }
  return out;
}
"""


# What must hold on a compiled page. A part that is taken out of the flow on purpose (a
# tooltip, a floating label, a menu), one that is moved or scaled is left alone: there the
# drawing says so. A part that clips (`overflow` other than visible) may hold more than
# it shows - downwards (a list that scrolls, an expander that folds); what it cuts off
# SIDEWAYS without a way to scroll there is lost to the reader: "is cut off".
# The argument is the page's name, or {page, root}: the one element to check (the last
# one the selector finds) on a page that is prepared before the check.
RULES_JS = r"""
(arg) => {
  const page = typeof arg === 'string' ? arg : arg.page, only = typeof arg === 'string' ? null : arg.root;
  const out = [];
  const name = el => (el.getAttribute('class') || el.tagName.toLowerCase()).split(/\s+/).filter(c => !c.startsWith('typo-') && c !== 'prim-reset')[0] || el.tagName.toLowerCase();
  const where = (el, root) => { const p = []; for (let e = el; e && e !== root.parentElement; e = e.parentElement) p.unshift(name(e)); return p.join(' > '); };
  const clips = cs => ['overflow-x', 'overflow-y'].some(k => cs.getPropertyValue(k) !== 'visible');
  const flows = cs => cs.position === 'static' || cs.position === 'relative';
  const cards = [];   // [type, card number, root]
  for (const h2 of document.querySelectorAll('h2')) {
    const type = h2.textContent.trim();
    if (!type || type === 'Findings' || type === 'icons') continue;
    let el = h2.nextElementSibling, n = 0;
    while (el && el.tagName !== 'H2') {
      if (el.matches('.row.on-page')) for (const r of el.querySelectorAll('.cell > *, .comp-grid > *')) {
        if (!r.classList.contains('cap') && !r.classList.contains('comp-grid')) cards.push([type, n++, r]);
      }
      el = el.nextElementSibling;
    }
  }
  if (only) {
    const found = document.querySelectorAll(only); cards.length = 0;
    if (found.length) cards.push([page, 0, found[found.length - 1]]);
    else out.push({type: page, card: 0, rule: 'was not there to check', at: only, by: 0});   // a stage that did not come up must not pass as "all hold"
  }
  else if (!cards.length) cards.push([page, 0, document.querySelector('body > .page') || document.body]);   // a screen is one card
  for (const [type, card, root] of cards) {
    const rb = root.getBoundingClientRect();
    if (getComputedStyle(root).display !== 'none' && (rb.width < 1 || rb.height < 1)) out.push({type, card, rule: 'measures nothing', at: name(root), by: 0});
    const walk = (parent) => {
      const pcs = getComputedStyle(parent);
      if (pcs.display === 'none' || parent instanceof SVGElement) return;
      const pb = parent.getBoundingClientRect();
      const kids = [...parent.children].filter(k => { const cs = getComputedStyle(k); return cs.display !== 'none' && cs.visibility !== 'hidden' && flows(cs) && cs.transform === 'none'; });
      const boxes = kids.map(k => k.getBoundingClientRect());
      if (!clips(pcs) && pb.width >= 1 && pb.height >= 1) kids.forEach((k, i) => {
        const b = boxes[i]; if (b.width < 1 || b.height < 1) return;
        const over = Math.max(pb.left - b.left, b.right - pb.right, pb.top - b.top, b.bottom - pb.bottom);
        if (over > 1.5) out.push({type, card, rule: 'sticks out', at: where(k, root), by: Math.round(over)});
      });
      // cut off sideways: the part clips there and offers no scrolling, and a child reaches past its edge
      if (pcs.overflowX === 'hidden' && pb.width >= 1 && pb.height >= 1) kids.forEach((k, i) => {
        const b = boxes[i]; if (b.width < 1 || b.height < 1 || b.bottom <= pb.top || b.top >= pb.bottom) return;
        // a text shortened with an ellipsis is cut on purpose, and says so
        if (pcs.textOverflow === 'ellipsis' || getComputedStyle(k).textOverflow === 'ellipsis') return;
        const over = Math.max(pb.left - b.left, b.right - pb.right);
        if (over > 1.5) out.push({type, card, rule: 'is cut off', at: where(k, root), by: Math.round(over)});
      });
      if (/flex|grid/.test(pcs.display)) for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
        const a = boxes[i], b = boxes[j];
        if (a.width < 1 || a.height < 1 || b.width < 1 || b.height < 1) continue;
        const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ox > 1.5 && oy > 1.5) out.push({type, card, rule: 'lies over', at: where(kids[i], root) + ' / ' + name(kids[j]), by: Math.round(Math.min(ox, oy))});
      }
      if (clips(pcs) && (pb.width < 1 || pb.height < 1)) return;   // folded away: nothing below is shown
      kids.forEach(walk);
    };
    walk(root);
  }
  return out;
}
"""
RULE_PAGES = ["gallery.html", "next/chat.html", "next/flows.html"]   # beside URL: the compiled screens
# Pages where the vocabulary fills drawn forms. They ask the pilot for it; the check hands
# them the vocabulary as the code declares it (no pilot, no token needed) and answers every
# other call with nothing.
LIVE_LAB = "vocab-lab.html"      # the builder: the sidebar lists every vocabulary by its label
LIVE_CHAT = "next/chat.html"     # each command of the chat, its form open


def vocabulary() -> "str | None":
    """The vocabulary as GET /pipeline/ops serves it, from the code in this checkout."""
    sys.path.insert(0, os.path.join(HERE, "..", "lib", "mora02_core", "src"))
    try:
        from mora02_core.pipeline import vocab
        return json.dumps(vocab.to_dict())
    except Exception as e:   # the check still runs its other layers
        print(f"  live pages skipped: the vocabulary could not be read ({type(e).__name__}: {e})")
        return None


def chat_commands() -> list:
    """The commands the chat opens as a form (`var COMMANDS = {...}` in screen-chat.js)."""
    try:
        text = open(os.path.join(UI, "js", "screen-chat.js")).read()
    except OSError:
        return []
    m = re.search(r"var COMMANDS = \{(.*?)\};", text, re.S)
    return re.findall(r"'(/[a-z]+)'\s*:", m.group(1)) if m else []


def live_rules(browser, base: str, errors: list) -> list:
    """The rules on the pages that show real data in the drawn forms."""
    ops = vocabulary()
    if ops is None:
        return []
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept(""))   # the token prompt: nothing here needs one

    def answer(route):
        url = route.request.url
        route.fulfill(status=200, content_type="application/json", body=ops if "/pipeline/ops" in url else "{}")
    page.route(lambda url: ":8098/" in url, answer)
    out = []
    page.goto(base + "/" + LIVE_LAB, wait_until="networkidle")
    page.wait_for_timeout(1500)
    out += page.evaluate(RULES_JS, {"page": "live: builder sidebar", "root": ".sidebar-vocab:not(.sidebar-vocab--closed)"})
    page.goto(base + "/" + LIVE_CHAT, wait_until="networkidle")
    page.wait_for_timeout(1000)
    for cmd in chat_commands():
        page.evaluate("cmd => document.querySelector('.chat-composer').dispatchEvent(new CustomEvent('composer-submit', {bubbles: true, detail: {text: '', command: cmd}}))", cmd)
        page.wait_for_timeout(600)
        out += page.evaluate(RULES_JS, {"page": f"live: chat {cmd}", "root": ".chat-thread .vocab--command"})
    page.close()
    return out


def rule_key(r: dict) -> tuple:
    return (r["type"], r["card"], r["rule"], r["at"])


def print_rules(rules: list, before=None) -> None:
    """Every broken rule, one line each; NEW where the snapshot before did not have it."""
    known = {rule_key(r) for r in before} if before is not None else None
    if not rules:
        print("  rules: all hold")
    for r in rules:
        new = "NEW " if known is not None and rule_key(r) not in known else ""
        by = f" by {r['by']}px" if r["by"] else ""
        print(f"  {new}rule: {r['type']} #{r['card']}: {r['at']} {r['rule']}{by}")


def css_blocks() -> dict:
    """{type: {"lines": n, "sha": hash}} from the generated stylesheets."""
    out = {}
    for name in ("primitives.css", "components.css"):
        path = os.path.join(UI, "css", name)
        if not os.path.exists(path):
            continue
        text = open(path).read()
        # a type's header is one word (`/* gate */`); `/* from gate.busy.large */` names a board inside it
        for m in re.finditer(r"^/\* ([\w-]+) \*/\n(.*?)(?=^/\* [\w-]+ \*/\n|\Z)", text, re.S | re.M):
            key, body = m.group(1).strip(), m.group(2).strip()
            if key.startswith("GENERATED"):
                continue
            prev = out.get(key)
            body = (prev["body"] + "\n" + body) if prev else body
            out[key] = {"lines": body.count("\n") + 1, "sha": hashlib.sha1(body.encode()).hexdigest()[:10], "body": body}
    return out


def own_browser() -> None:
    """Playwright is installed per user. The compile button runs as somebody else, who had
    none, and so never got a before/after: then this script goes on in the shared
    environment (python3 -m venv venv/ui-check; venv/ui-check/bin/pip install playwright httpx)."""
    if importlib.util.find_spec("playwright"):
        return
    shared = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "venv", "ui-check", "bin", "python")
    if not os.path.exists(shared) or os.path.abspath(sys.executable) == os.path.abspath(shared):
        raise SystemExit("gallery-check.py needs Playwright: make venv/ui-check, see own_browser() in this script")
    sys.stdout.flush()
    os.execv(shared, [shared, os.path.abspath(__file__), *sys.argv[1:]])


def launch(pw):
    """Playwright's own Chromium, or the installed Chrome where that was never downloaded."""
    if os.path.exists(pw.chromium.executable_path):
        return pw.chromium.launch()
    return pw.chromium.launch(channel="chrome")


def snapshot() -> str:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(500)
        measure = page.evaluate(MEASURE_JS)
        rules = page.evaluate(RULES_JS, "gallery")
        for name in RULE_PAGES[1:]:
            page.goto(URL.rsplit("/", 1)[0] + "/" + name, wait_until="networkidle")
            page.wait_for_timeout(500)
            rules += page.evaluate(RULES_JS, name)
        rules += live_rules(browser, URL.rsplit("/", 1)[0], errors)
        browser.close()
    css = css_blocks()
    snap = {"stamp": time.strftime("%y%m%d-%H%M%S"), "url": URL, "errors": errors,
            "css": {k: {"lines": v["lines"], "sha": v["sha"]} for k, v in css.items()},
            "css_body": {k: v["body"] for k, v in css.items()}, "measure": measure, "rules": rules}
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{snap['stamp']}.json")
    json.dump(snap, open(path, "w"), indent=0)
    return path


def load(path):
    return json.load(open(path))


def report(a: dict, b: dict) -> int:
    """Print what changed from a to b, grouped by component; return the number of changed components."""
    changed = 0
    types = sorted(set(a["css"]) | set(b["css"]) | set(a["measure"]) | set(b["measure"]))
    print(f"{a['stamp']} -> {b['stamp']}")
    if b.get("errors"):
        print("  PAGE ERRORS:", b["errors"][:3])
    for t in types:
        notes = []
        ca, cb = a["css"].get(t), b["css"].get(t)
        if ca is None and cb is not None:
            notes.append(f"css new ({cb['lines']} lines)")
        elif cb is None and ca is not None:
            notes.append(f"css GONE ({ca['lines']} lines)")
        elif ca and cb and ca["sha"] != cb["sha"]:
            la, lb = a["css_body"][t].splitlines(), b["css_body"][t].splitlines()
            plus, minus = len(set(lb) - set(la)), len(set(la) - set(lb))
            notes.append(f"css ~ ({ca['lines']} -> {cb['lines']} lines, +{plus} -{minus})")
        ma, mb = a["measure"].get(t, []), b["measure"].get(t, [])
        if len(ma) != len(mb):
            notes.append(f"cards {len(ma)} -> {len(mb)}")
        diffs = []
        for i, (x, y) in enumerate(zip(ma, mb)):
            for k in ("w", "h"):
                if abs(x[k] - y[k]) > 1:
                    diffs.append(f"#{i} {k} {x[k]}->{y[k]}")
            for px, py in zip(x["parts"], y["parts"]):
                if px.get("hidden") != py.get("hidden"):
                    diffs.append(f"#{i}/{px['part']} {'shown' if px.get('hidden') else 'hidden'}")
                    continue
                for k in ("x", "y", "w", "h"):
                    if abs(px[k] - py[k]) > 1:
                        diffs.append(f"#{i}/{px['part']} {k} {px[k]}->{py[k]}")
            if len(x["parts"]) != len(y["parts"]):
                diffs.append(f"#{i} parts {len(x['parts'])}->{len(y['parts'])}")
        if diffs:
            notes.append(f"measure {len(diffs)} values: " + ", ".join(diffs[:4]) + (" ..." if len(diffs) > 4 else ""))
        if notes:
            changed += 1
            print(f"  {t:22} " + " | ".join(notes))
    if not changed:
        print("  no change")
    print_rules(b.get("rules", []), a.get("rules"))
    return changed


def main():
    own_browser()
    args = sys.argv[1:]
    mode = args[0] if args else "check"
    if mode == "snapshot":
        print(snapshot())
        return
    if mode == "rules":
        path = snapshot()
        print("snapshot", path)
        print_rules(load(path)["rules"])
        return
    if mode == "report":
        files = sorted(f for f in os.listdir(OUT) if f.endswith(".json")) if os.path.isdir(OUT) else []
        a = args[1] if len(args) > 1 else (os.path.join(OUT, files[-2]) if len(files) > 1 else None)
        b = args[2] if len(args) > 2 else (os.path.join(OUT, files[-1]) if files else None)
        if not a or not b:
            sys.exit("need two snapshots")
        sys.exit(1 if report(load(a), load(b)) else 0)
    # check: snapshot, then compare with the previous one
    before = sorted(f for f in os.listdir(OUT) if f.endswith(".json")) if os.path.isdir(OUT) else []
    path = snapshot()
    print("snapshot", path)
    if before:
        sys.exit(1 if report(load(os.path.join(OUT, before[-1])), load(path)) else 0)
    print("first snapshot: the reference")


if __name__ == "__main__":
    main()
