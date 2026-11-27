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

Both are written to one snapshot; the report compares the newest snapshot with
the one before and groups by component. A wanted change (a redraw in Penpot)
simply makes the new snapshot the reference.

Usage:
  gallery-check.py                 snapshot + report against the previous snapshot
  gallery-check.py snapshot        snapshot only (e.g. before a compiler change)
  gallery-check.py report [A] [B]  compare two snapshot files (default: last two)
Snapshots: output/_default/gallery/check/<YYMMDD-HHMMSS>.json
"""

import hashlib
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


def snapshot() -> str:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(500)
        measure = page.evaluate(MEASURE_JS)
        browser.close()
    css = css_blocks()
    snap = {"stamp": time.strftime("%y%m%d-%H%M%S"), "url": URL, "errors": errors,
            "css": {k: {"lines": v["lines"], "sha": v["sha"]} for k, v in css.items()},
            "css_body": {k: v["body"] for k, v in css.items()}, "measure": measure}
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
    return changed


def main():
    args = sys.argv[1:]
    mode = args[0] if args else "check"
    if mode == "snapshot":
        print(snapshot())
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
