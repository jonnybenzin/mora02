"""Minimal Penpot RPC client plus shape builders, shared by the penpot-* scripts.

Penpot has no public write API; the editor itself talks to `update-file` with a
list of changes (add-obj, mod-obj, del-obj, add-page, ...). We use the same
channel. Rules that keep this safe:

- every write first takes a file snapshot (visible in Penpot's history panel),
- every write re-reads the file for the current `revn`, so concurrent editing
  is rejected by the server instead of silently clobbered,
- shapes are sent complete (selrect, points, transform), because the backend
  validates them against its schema and does not fill defaults.

Token: PENPOT_ACCESS_TOKEN from the environment or docker/.env. The flag
`enable-access-tokens` must be set on the Penpot backend and frontend.
URL: PENPOT_URL (default http://127.0.0.1:8101).
"""

import json
import math
import os
import sys
import urllib.error
import urllib.request
import uuid

ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docker", ".env")
ROOT_ID = "00000000-0000-0000-0000-000000000000"
IDENTITY = {"a": 1.0, "b": 0.0, "c": 0.0, "d": 1.0, "e": 0.0, "f": 0.0}


def read_token() -> str:
    tok = os.environ.get("PENPOT_ACCESS_TOKEN")
    if not tok and os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            if line.startswith("PENPOT_ACCESS_TOKEN="):
                tok = line.strip().split("=", 1)[1].strip().strip("\"'")
    if not tok:
        sys.exit("PENPOT_ACCESS_TOKEN not set (env or docker/.env)")
    return tok


class Penpot:
    def __init__(self):
        self.base = os.environ.get("PENPOT_URL", "http://127.0.0.1:8101").rstrip("/")
        self.token = read_token()

    # -- transport ---------------------------------------------------------

    def rpc(self, command: str, params: dict | None = None):
        req = urllib.request.Request(
            f"{self.base}/api/rpc/command/{command}",
            data=json.dumps(params or {}).encode(),
            headers={
                "Authorization": f"Token {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = resp.read()
                return json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            sys.exit(f"{command}: HTTP {exc.code} {exc.read()[:600]!r}")

    # -- reading -----------------------------------------------------------

    def files(self) -> list[dict]:
        """Every file in every project of every team, flattened."""
        out = []
        for team in self.rpc("get-teams"):
            for project in self.rpc("get-projects", {"team-id": team["id"]}):
                for f in self.rpc("get-project-files", {"project-id": project["id"]}):
                    out.append({"id": f["id"], "name": f["name"], "team_id": team["id"],
                                "project": project["name"], "team": team["name"],
                                "revn": f.get("revn"), "modifiedAt": f.get("modifiedAt")})
        return out

    def resolve_file(self, ref: str) -> str:
        """Accept a file id or a (case-insensitive) file name."""
        if len(ref) == 36 and ref.count("-") == 4:
            return ref
        hits = [f for f in self.files() if f["name"].lower() == ref.lower()]
        if len(hits) != 1:
            sys.exit(f"file {ref!r}: {len(hits)} matches")
        return hits[0]["id"]

    def file(self, ref: str) -> dict:
        return self.rpc("get-file", {"id": self.resolve_file(ref)})

    def font_ids(self, team_id: str) -> dict[str, str]:
        """family name -> font id, for the fonts uploaded to the team.

        The API returns the bare id; shapes reference uploaded fonts as
        `custom-<id>`. Without the prefix the editor silently falls back to its
        default font (that cost an afternoon)."""
        return {v["fontFamily"]: f"custom-{v['fontId']}" for v in self.rpc("get-font-variants", {"team-id": team_id})}

    # -- writing -----------------------------------------------------------

    def snapshot(self, file_id: str, label: str) -> None:
        self.rpc("create-file-snapshot", {"file-id": file_id, "label": label})

    def update(self, file_id: str, changes: list[dict]) -> int:
        """Apply changes to the file; returns the new revision number."""
        if not changes:
            return -1
        f = self.rpc("get-file", {"id": file_id})
        res = self.rpc("update-file", {
            "id": file_id, "sessionId": str(uuid.uuid4()),
            "revn": f["revn"], "vern": f.get("vern", 0), "features": f["features"],
            "changes": changes,
        })
        return res["lagged"][0]["revn"] if res.get("lagged") else res.get("revn", -1)


# --- helpers for reading ---------------------------------------------------

def pages(file: dict) -> list[dict]:
    index = file["data"]["pagesIndex"]
    return [index[pid] for pid in file["data"]["pages"] if pid in index]


def page_by_name(file: dict, name: str) -> dict | None:
    for p in pages(file):
        if p["name"].lower() == name.lower() or p["id"] == name:
            return p
    return None


def text_of(node) -> str:
    """Flatten Penpot's text content tree to a string."""
    if isinstance(node, dict):
        if "text" in node:
            return node["text"]
        return "".join(text_of(c) for c in node.get("children", []))
    return ""


def children_index(objs: dict) -> dict:
    """parent id -> child ids, in the parent's own `shapes` order."""
    return {oid: [s for s in o["shapes"] if s in objs] for oid, o in objs.items() if "shapes" in o}


def token_names(file: dict) -> set[str]:
    """Every token defined in the file's library, as dotted paths."""
    names = set()

    def walk(node, path):
        if isinstance(node, dict):
            if "$value" in node:
                names.add(".".join(path))
                return
            for k, v in node.items():
                if not k.startswith("$"):
                    walk(v, path + [k])

    for set_name, body in (file["data"].get("tokensLib") or {}).items():
        if not set_name.startswith("$"):
            walk(body, [])
    return names


def token_lookup(file: dict, sets: list[str] | None = None) -> dict[str, dict]:
    """dotted name -> token dict ($value/$type/$description).

    Only the active sets are read by default (the active theme decides, e.g.
    `theme/dark` vs `theme/light` both define `ink.primary`), so references
    resolve the way Penpot resolves them. Pass `sets` to choose explicitly."""
    lib = file["data"].get("tokensLib") or {}
    if sets is None:
        sets = (lib.get("$metadata") or {}).get("activeSets") or [n for n in lib if not n.startswith("$")]
    out = {}

    def walk(node, path):
        if isinstance(node, dict):
            if "$value" in node:
                out[".".join(path)] = node
                return
            for k, v in node.items():
                if not k.startswith("$"):
                    walk(v, path + [k])

    for set_name in (lib.get("$metadata") or {}).get("tokenSetOrder") or list(lib):
        if set_name in sets and set_name in lib:
            walk(lib[set_name], [])
    return out


def resolve(value, lookup: dict):
    """Follow `{a.b.c}` references until a literal remains."""
    while isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        value = lookup[value[1:-1]]["$value"]
    return value


# --- shape builders --------------------------------------------------------

def _geometry(x, y, w, h) -> dict:
    return {
        "x": x, "y": y, "width": w, "height": h, "rotation": 0,
        "selrect": {"x": x, "y": y, "width": w, "height": h, "x1": x, "y1": y, "x2": x + w, "y2": y + h},
        "points": [{"x": x, "y": y}, {"x": x + w, "y": y}, {"x": x + w, "y": y + h}, {"x": x, "y": y + h}],
        "transform": dict(IDENTITY), "transformInverse": dict(IDENTITY),
    }


def frame(name, x, y, w, h, *, parent=ROOT_ID, fill="#FFFFFF", tokens=None) -> dict:
    """A board. Children are attached by naming it as their parent/frame."""
    return {
        "id": str(uuid.uuid4()), "name": name, "type": "frame", **_geometry(x, y, w, h),
        "parentId": parent, "frameId": parent,
        "hideFillOnExport": False, "hideInViewer": False,
        "r1": 0, "r2": 0, "r3": 0, "r4": 0, "proportionLock": False, "proportion": w / h if h else 1,
        "strokes": [], "fills": [{"fillColor": fill, "fillOpacity": 1}], "shapes": [],
        "appliedTokens": tokens or {},
    }


def rect(name, x, y, w, h, *, parent, fill="#FFFFFF", radius=0, tokens=None) -> dict:
    return {
        "id": str(uuid.uuid4()), "name": name, "type": "rect", **_geometry(x, y, w, h),
        "parentId": parent, "frameId": parent,
        "r1": radius, "r2": radius, "r3": radius, "r4": radius,
        "proportionLock": False, "proportion": w / h if h else 1,
        "strokes": [], "fills": [{"fillColor": fill, "fillOpacity": 1}],
        "appliedTokens": tokens or {},
    }


def text(name, x, y, w, content: str, *, parent, style: dict, tokens=None) -> dict:
    """A text box. `style` = resolved typography: family, font_id, size, weight,
    italic, line_height, letter_spacing, transform, fill. Height is estimated;
    Penpot re-measures when the text is first edited."""
    size = float(style["size"])
    chars_per_line = max(1, int(w / (size * 0.55)))
    lines = max(1, math.ceil(len(content) / chars_per_line))
    h = math.ceil(lines * size * float(style["line_height"]))
    weight = str(style["weight"])
    font_style = "italic" if style.get("italic") else "normal"
    run = {
        "fontId": style["font_id"], "fontFamily": style["family"], "fontVariantId": f"{font_style}-{weight}",
        "fontSize": str(int(size)), "fontWeight": weight, "fontStyle": font_style, "weight": weight,
        "lineHeight": float(style["line_height"]), "letterSpacing": str(style.get("letter_spacing", "0")),
        "textTransform": style.get("transform", "none"), "textDecoration": "none",
        "textAlign": "left", "textDirection": "ltr",
        "fills": [{"fillColor": style.get("fill", "#000000"), "fillOpacity": 1}],
    }
    paragraph = {k: v for k, v in run.items() if k not in ("textAlign", "textDirection", "textDecoration", "fills")}
    return {
        "id": str(uuid.uuid4()), "name": name, "type": "text", **_geometry(x, y, w, h),
        "parentId": parent, "frameId": parent, "growType": "auto-height",
        "constraintsH": "left", "constraintsV": "top", "hideInViewer": False,
        "strokes": [], "fills": [],
        "content": {"type": "root", "children": [{"type": "paragraph-set", "children": [
            {"type": "paragraph", "key": uuid.uuid4().hex[:5], **paragraph,
             "children": [{**run, "text": content}]}]}]},
        "appliedTokens": tokens or {},
    }


def add(obj: dict, page_id: str) -> dict:
    """Wrap a built shape as an add-obj change."""
    return {"type": "add-obj", "id": obj["id"], "pageId": page_id,
            "frameId": obj["frameId"], "parentId": obj["parentId"], "obj": obj}
