#!/usr/bin/env python3
"""Draw pixel icons into Penpot from their records, in whole multiples.

Why: a pixel icon is a record, the grid in its original size (pixel/<name>.json, see
pixel_icon.py). Penpot needs something to place, so that a drawing can say where the icon
stands and how large: five components, `ico / <name> / 1x` to `4x` and `10x`
(a large grid without the 10x: up to 200 px), a pixel of the grid
1 to 4 or 10 px wide, so it can be as thick as the strokes around it. 5x to 9x were never
placed and went on 2026-12-29. This script is the only one that
draws them. Do not edit them in Penpot: paint in the pixel lab, save, draw again.

    penpot-pix.py FILE NAME...            compare the drawing with the record, change nothing
    penpot-pix.py FILE NAME... --write    draw what is missing, redraw what differs
    penpot-pix.py FILE NAME... --probe    the same as --write on a new copy of FILE

NAME is the icon's name; the path of a record outside the UI works too (tests).

A redraw keeps the components and their layers and changes them in place, so a copy that
is placed stays linked. It does not write into copies: Penpot may show those with the
picture they had until it syncs them. The page is not affected, it plays the record; the
script says how many copies there are. The lab's SAVE TO PENPOT runs this with --write
(penpot-doctor-server.py).
Exit code: 0 the drawing is the record, 1 it is not (or a write did not arrive).
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pixel_icon  # noqa: E402
from penpot_api import ROOT_ID, Penpot, resolve, t_add, t_geom, t_set, t_uuid, token_lookup, transit_body  # noqa: E402

PAGE = "04 icons"
SIZES = (1, 2, 3, 4, 10)
LARGEST = 200   # px: a grid of its own size (a QR code) at 10x would be hundreds of layers nobody places
SPARE = "unused"   # a layer an earlier picture needed: hidden, taken again by the next one that does
ROOT = f"~u{ROOT_ID}"


def read(api: Penpot, fid: str) -> tuple[str, dict, dict, list]:
    """(id of the icon page, its shapes, {(icon, k): main frame id}, shapes of all pages), in transit."""
    data = transit_body(transit_body(api.file_transit(fid))["~:data"])
    pages = {pid: transit_body(p) for pid, p in transit_body(data["~:pages-index"]).items()}
    pid, page = next((i, p) for i, p in pages.items() if p["~:name"] == PAGE)
    mains = {}
    for c in map(transit_body, transit_body(data["~:components"]).values()):
        m = pixel_icon.SIZE_NAME.fullmatch(pixel_icon.norm(f"{c.get('~:path') or ''}/{c['~:name']}"))
        if m and not c.get("~:deleted"):
            mains[m[1], int(m[2])] = c["~:main-instance-id"]
    every = [transit_body(o) for p in pages.values() for o in transit_body(p["~:objects"]).values()]
    return pid[2:], {i: transit_body(o) for i, o in transit_body(page["~:objects"]).items()}, mains, every


def drawn(objs: dict, frame: dict, k: int, inks: list) -> tuple[tuple, dict]:
    """(grid, cells) of a drawn size, in pixels of the grid; a layer without a known ink counts as ink -1."""
    tokens = [t for t, _ in inks]
    pieces = []
    for o in (objs[i] for i in frame["~:shapes"]):
        if o.get("~:hidden"):
            continue
        token = transit_body(o.get("~:applied-tokens") or {}).get("~:fill")
        pieces.append((round((o["~:x"] - frame["~:x"]) / k), round((o["~:y"] - frame["~:y"]) / k), round(o["~:width"] / k),
                       tokens.index(token) if token in tokens else -1))
    return (round(frame["~:width"] / k), round(frame["~:height"] / k)), pixel_icon.cells(pieces)


def inks_of(record: dict, lookup: dict) -> list[tuple[str, str]]:
    """(token, hex) for every ink: the record names the custom property, Penpot wants the token."""
    by_css = {"--" + re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-"): t for t in lookup}
    out = []
    for prop in record.get("inks") or ["--ink-primary"]:
        if prop == "currentColor":  # pixels without a colour of their own: drawn as a picture without inks is
            prop = "--ink-primary"
        if prop not in by_css:
            sys.exit(f"{record['name']}: {prop} is no token of the Penpot file")
        out.append((by_css[prop], str(resolve(lookup[by_css[prop]]["$value"], lookup))))
    return out


def layer(run: tuple, k: int, x: float, y: float, inks: list) -> dict:
    """What a run of pixels says about its layer: where it lies and its ink."""
    rx, ry, n, ink = run
    token, colour = inks[ink]
    return {"~:name": "pixels", "~:hidden": False, **t_geom(x + rx * k, y + ry * k, n * k, k), "~:proportion": n,
            "~:fills": [{"~:fill-color": colour, "~:fill-opacity": 1}], "~:applied-tokens": {"~:fill": token}}


def new_layer(run: tuple, k: int, frame: dict, inks: list) -> dict:
    return {"~:id": t_uuid(), "~:type": "~:rect", "~:parent-id": frame["~:id"], "~:frame-id": frame["~:id"], "~:proportion-lock": False,
            "~:strokes": [], "~:r1": 0, "~:r2": 0, "~:r3": 0, "~:r4": 0, "~:grow-type": "~:fixed", "~:hide-in-viewer": False,
            "~:constraints-h": "~:scale", "~:constraints-v": "~:scale", **layer(run, k, frame["~:x"], frame["~:y"], inks)}


def create(record: dict, k: int, inks: list, x: float, y: float, pid: str, fid: str) -> list[dict]:
    w, h = pixel_icon.grid(record)
    comp = t_uuid()
    # component-file: without it the editor does not list the component (probe 2026-11-28)
    frame = {"~:id": t_uuid(), "~:name": f"ico / {record['name']} / {k}x", "~:type": "~:frame", **t_geom(x, y, w * k, h * k),
             "~:parent-id": ROOT, "~:frame-id": ROOT, "~:hide-fill-on-export": True, "~:hide-in-viewer": False,
             "~:proportion-lock": True, "~:proportion": w / h, "~:strokes": [], "~:fills": [],
             "~:r1": 0, "~:r2": 0, "~:r3": 0, "~:r4": 0, "~:applied-tokens": {},
             "~:component-id": comp, "~:component-file": f"~u{fid}", "~:component-root": True, "~:main-instance": True}
    shapes = [new_layer(r, k, frame, inks) for r in pixel_icon.runs(record)]
    frame["~:shapes"] = [s["~:id"] for s in shapes]
    return t_add([frame] + shapes, pid) + [
        {"~:type": "~:add-component", "~:id": comp, "~:name": f"{k}x", "~:path": f"ico / {record['name']}",
         "~:main-instance-id": frame["~:id"], "~:main-instance-page": f"~u{pid}"}]


def redraw(record: dict, k: int, inks: list, frame: dict, pid: str) -> list[dict]:
    """The same frame and layers with the picture of the record. No layer is deleted: a
    placed copy points at it, and a copy pointing at nothing is a broken file."""
    def mod(sid, attrs):
        return {"~:type": "~:mod-obj", "~:id": sid, "~:page-id": f"~u{pid}",
                "~:operations": [{"~:type": "~:set", "~:attr": a, "~:val": v} for a, v in attrs.items()]}
    w, h = pixel_icon.grid(record)
    changes = [mod(frame["~:id"], {**t_geom(frame["~:x"], frame["~:y"], w * k, h * k), "~:proportion": w / h})]
    runs, have = pixel_icon.runs(record), frame["~:shapes"]
    changes += [mod(sid, layer(r, k, frame["~:x"], frame["~:y"], inks)) for sid, r in zip(have, runs)]
    changes += [t_set(sid, pid, hidden=True, name=SPARE) for sid in have[len(runs):]]
    return changes + t_add([new_layer(r, k, frame, inks) for r in runs[len(have):]], pid)


def sizes_of(record: dict) -> list[int]:
    return [k for k in SIZES if k <= 4 or max(pixel_icon.grid(record)) * k <= LARGEST]


def differs(objs: dict, mains: dict, record: dict, k: int, inks: list) -> str | None:
    """None when the drawn size is the record, else what is wrong with it."""
    frame = objs.get(mains.get((record["name"], k)))
    if frame is None:
        return "not drawn"
    size, picture = drawn(objs, frame, k, inks)
    if size != pixel_icon.grid(record):
        return "drawn on a {} x {} grid, the record has {} x {}".format(*size, *pixel_icon.grid(record))
    return None if picture == pixel_icon.cells(pixel_icon.runs(record)) else "another picture than the record"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("names", nargs="+", metavar="NAME")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    records = []
    for n in args.names:
        records.append(pixel_icon.load(n) or sys.exit(f"{n}: no record in {os.path.normpath(pixel_icon.PIXEL)}"))
    api = Penpot()
    fid = api.resolve_file(args.file)
    if args.probe:
        copy = api.rpc("duplicate-file", {"file-id": fid, "name": f"{args.file} pix-probe {t_uuid()[2:6]}"})
        fid = copy["id"]
        print(f"probe: {copy['name']!r}, id {fid}")
    lookup = token_lookup(api.rpc("get-file", {"id": fid}))
    inks = {r["name"]: inks_of(r, lookup) for r in records}
    pid, objs, mains, every = read(api, fid)

    # below everything on the page, at its left edge
    roots = [o for o in objs.values() if o.get("~:parent-id") == ROOT and o["~:id"] != ROOT and o.get("~:height") and o.get("~:y") is not None]
    x0 = min((o["~:x"] for o in roots), default=40)
    y = max((o["~:y"] + o["~:height"] for o in roots), default=0) + 40
    by_hand = {pixel_icon.norm(o["~:name"])[4:] for o in roots if pixel_icon.norm(o["~:name"]).startswith("ico/")}
    for r in records:
        if r["name"] in by_hand:   # two pictures under one name would be two truths
            sys.exit(f"{r['name']}: Penpot has an icon of that name drawn by hand (ico / {r['name']}); give the record another name, or rename the drawn one")
    changes, wrong = [], 0
    for r in records:
        x, made = x0, False
        for k in sizes_of(r):
            what = differs(objs, mains, r, k, inks[r["name"]])
            main_id = mains.get((r["name"], k))
            copies = sum(1 for o in every if main_id and o.get("~:shape-ref") == main_id)
            print(f"  {r['name']} / {k}x: {what or 'is the record'}" + (f", {copies} placed cop(ies)" if copies else ""))
            if not what:
                continue
            wrong += 1
            if main_id in objs:
                changes += redraw(r, k, inks[r["name"]], objs[main_id], pid)
            else:
                changes += create(r, k, inks[r["name"]], x, y, pid, fid)
                x, made = x + pixel_icon.grid(r)[0] * k + 40, True
        if made:
            y += pixel_icon.grid(r)[1] * sizes_of(r)[-1] + 40
    if not wrong:
        return 0
    if not (args.write or args.probe):
        print(f"{wrong} size(s) to draw; --write draws them (close the file's tab first)")
        return 1
    api.snapshot(fid, "before pixel icons")
    revn = api.update_transit(fid, changes)
    _, objs, mains, _ = read(api, fid)   # read back in transit what Penpot stored
    left = [f"{r['name']} / {k}x: {w}" for r in records for k in sizes_of(r) if (w := differs(objs, mains, r, k, inks[r["name"]]))]
    print(f"written, revision {revn}; read back: " + ("every size is the record" if not left else "NOT as written: " + "; ".join(left)))
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
