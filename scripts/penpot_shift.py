"""Move or clone Penpot shape subtrees via the transit API (import as a module).

Penpot stores every coordinate absolutely: x/y, selrect, points, a text's
position-data and a path's binary content (28-byte segments, little-endian:
u16 type, pad, c1x c1y c2x c2y, x y; 1 move, 2 line, 3 curve, 4 close). A
move therefore touches all of them; this module does that in one place.
First used 2026-10-31 to put the comp/* boards in one row and to build
chat-thread.default from copies of the message frames. Transport, snapshots
and the transit helpers live in penpot_api.py.
"""
import base64
import copy
import os
import struct
import sys
import uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import penpot_api as p  # noqa: E402

ROOT = "~u00000000-0000-0000-0000-000000000000"


def load_page(api, fid, page_name):
    """(page_id, {id: body}, {id: record}) of one page from the transit file."""
    tree = api.file_transit(fid)
    data = p.transit_body(p.transit_body(tree)["~:data"])
    for pid, page in data["~:pages-index"].items():
        pg = p.transit_body(page)
        if pg.get("~:name") == page_name:
            recs = pg["~:objects"]
            return pid, {k: p.transit_body(v) for k, v in recs.items()}, recs
    raise SystemExit(f"page {page_name!r} not found")


def descendants(objs, oid):
    out = []
    for ch in objs[oid].get("~:shapes") or []:
        out.append(ch)
        out.extend(descendants(objs, ch))
    return out


def shift_path(b64: str, dx, dy) -> str:
    raw = bytearray(base64.b64decode(b64))
    for i in range(0, len(raw), 28):
        kind = struct.unpack_from("<H", raw, i)[0]
        if kind in (1, 2, 3):
            x, y = struct.unpack_from("<2f", raw, i + 20)
            struct.pack_into("<2f", raw, i + 20, x + dx, y + dy)
        if kind == 3:
            c = struct.unpack_from("<4f", raw, i + 4)
            struct.pack_into("<4f", raw, i + 4, c[0] + dx, c[1] + dy, c[2] + dx, c[3] + dy)
    return base64.b64encode(bytes(raw)).decode()


def shifted(rec: dict, dx, dy) -> dict:
    """{attr: new value} for everything positional in a shape record."""
    out = {}
    for k in ("~:x", "~:y"):
        if isinstance(rec.get(k), (int, float)):
            out[k] = rec[k] + (dx if k == "~:x" else dy)
    sr = rec.get("~:selrect")
    if sr:
        body = dict(p.transit_body(sr))
        for k in ("~:x", "~:x1", "~:x2"):
            if k in body:
                body[k] += dx
        for k in ("~:y", "~:y1", "~:y2"):
            if k in body:
                body[k] += dy
        out["~:selrect"] = ("TAG", "rect", body) if isinstance(sr, tuple) else body
    pts = rec.get("~:points")
    if pts:
        new = []
        for pt in pts:
            body = dict(p.transit_body(pt))
            body["~:x"] += dx
            body["~:y"] += dy
            new.append(("TAG", "point", body) if isinstance(pt, tuple) else body)
        out["~:points"] = new
    pd = rec.get("~:position-data")
    if pd:
        new = []
        for r in pd:
            body = dict(p.transit_body(r))
            body["~:x"] = body.get("~:x", 0) + dx
            body["~:y"] = body.get("~:y", 0) + dy
            new.append(("TAG", "rect", body) if isinstance(r, tuple) else body)
        out["~:position-data"] = new
    content = rec.get("~:content")
    if isinstance(content, tuple) and content[1] == "penpot/path-data":
        out["~:content"] = ("TAG", "penpot/path-data", "~b" + shift_path(content[2][2:], dx, dy))
    return out


def move_ops(objs, root_id, dx, dy, page_id):
    """mod-obj changes that move a subtree by (dx, dy)."""
    changes = []
    for oid in [root_id] + descendants(objs, root_id):
        ops = [{"~:type": "~:set", "~:attr": k, "~:val": v, "~:ignore-touched": True} for k, v in shifted(objs[oid], dx, dy).items()]
        if ops:
            changes.append({"~:type": "~:mod-obj", "~:id": oid, "~:page-id": page_id, "~:operations": ops})
    return changes


def clone_ops(objs, recs, root_id, dx, dy, parent_id, page_id, rename=None):
    """add-obj changes for a copy of a subtree at (dx, dy), under parent_id.

    Parents are added before children; each frame's own `shapes` list is emptied
    and refilled by the add-obj order (Penpot appends), so the original order is
    kept by adding children in their original list order."""
    ids = {oid: f"~u{uuid.uuid4()}" for oid in [root_id] + descendants(objs, root_id)}
    changes = []

    def add2(oid, new_parent, frame_of_parent):
        rec = copy.deepcopy(objs[oid])
        rec.update(shifted(rec, dx, dy))
        rec["~:id"] = ids[oid]
        rec["~:parent-id"] = new_parent
        rec["~:frame-id"] = frame_of_parent
        if oid == root_id and rename:
            rec["~:name"] = rename
        kids = list(rec.get("~:shapes") or [])
        if "~:shapes" in rec:
            rec["~:shapes"] = []
        changes.append({"~:type": "~:add-obj", "~:id": ids[oid], "~:page-id": page_id,
                        "~:frame-id": frame_of_parent, "~:parent-id": new_parent, "~:obj": rec})
        my_frame = ids[oid] if rec.get("~:type") == "~:frame" else frame_of_parent
        for ch in kids:
            add2(ch, ids[oid], my_frame)

    add2(root_id, parent_id, parent_id)
    return changes, ids[root_id]
