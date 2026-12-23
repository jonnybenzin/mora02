"""Where a made file comes from: which run, which flow, which model, at what cost.

Two witnesses, neither complete. The run logs know the run, the flow and the
price, but only since runs are logged and only for what ran as a pipeline. The
file itself knows its model: ComfyUI writes the graph it ran into every picture,
film and sound it saves. The log speaks first, the file fills in what is left.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from mora02_core import assets
from mora02_core._common import get_logger
from mora02_core.pipeline import runlog, spec

_log = get_logger("mora02_core.pipeline.origin")

_REF = re.compile(r"asset://[^\s\"',\]]+")
# Steps that hand on a file somebody else made.
_PASSING = ("source.", "notify", "data.")

# One entry per log file, read again only when the file has changed.
_seen: dict[str, tuple[tuple[int, int], dict[str, dict]]] = {}
_lock = threading.Lock()


def _made_in(path: Path) -> dict[str, dict]:
    """ref -> what the log says about it, for one run."""
    events = runlog.read_events(path.stem)
    start = runlog.start_of(events) or {}
    out: dict[str, dict] = {}
    for e in events:
        op = str(e.get("op") or "")
        if e.get("kind") != "step" or not op or op.startswith(_PASSING):
            continue
        refs = _REF.findall(str(e.get("out") or ""))
        given = {i.get("ref") for i in e.get("inputs") or [] if isinstance(i, dict)}
        for ref in refs:
            if ref in given or ref in out:
                continue
            cost = e.get("cost_usd")
            out[ref] = {
                "run_id": path.stem, "ts": start.get("ts") or e.get("ts"), "pipeline": start.get("pipeline"),
                "op": op, "flow_key": e.get("flow"), "model": e.get("model"),
                # logged for the step, which may have made several
                "cost_usd": round(cost / len(refs), 6) if isinstance(cost, (int, float)) else None,
            }
    return out


def _from_logs(ref: str) -> dict | None:
    """The first run that made this file. A later one with the same ref overwrote it, so the last wins."""
    hit = None
    with _lock:
        try:
            paths = sorted(Path(runlog.log_dir()).glob("*.jsonl"))
        except OSError:
            return None
        for gone in _seen.keys() - {p.name for p in paths}:
            del _seen[gone]
        for p in paths:
            try:
                st = p.stat()
            except OSError:
                continue
            stamp = (st.st_mtime_ns, st.st_size)
            if p.name not in _seen or _seen[p.name][0] != stamp:
                _seen[p.name] = (stamp, _made_in(p))
            found = _seen[p.name][1].get(ref)
            if found and (hit is None or str(found["ts"]) >= str(hit["ts"])):
                hit = found
    return dict(hit) if hit else None


def _graph(path: Path) -> dict:
    """The ComfyUI graph a file carries, or {}. PNG, MP4, MP3 and FLAC all hold it as plain JSON."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            parts = [fh.read(400_000)]
            if size > 400_000:   # a film may keep its notes at the end
                fh.seek(max(400_000, size - 400_000))
                parts.append(fh.read())
    except OSError:
        return {}
    for raw in parts:
        text = raw.decode("utf-8", "replace")
        for m in list(re.finditer(r'\{\s*"[^"\\]{1,12}":\s*\{\s*"(?:inputs|class_type|_meta)"', text))[:3]:
            try:
                graph, _ = json.JSONDecoder().raw_decode(text, m.start())
            except ValueError:
                continue
            if isinstance(graph, dict):
                return graph
    return {}


def _marks(graph: dict) -> tuple[set, set]:
    """What a graph computes with (weights, or an API's node) and all kinds of nodes in it."""
    weights, kinds = set(), set()
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        kind, given = str(node.get("class_type") or ""), node.get("inputs") or {}
        kinds.add(kind)
        for key in ("ckpt_name", "unet_name", "base_ckpt_name"):
            if isinstance(given.get(key), str) and given[key].lower() != "none":
                weights.add(given[key])
        if kind.startswith("NanoBanana") or kind.endswith("_fal"):
            weights.add(f"{kind}:{given.get('model_name') or ''}")
    return weights, kinds


def _registry() -> tuple[dict, dict]:
    """(flows, marks of each flow's workflow). Imported late: the comfyui package brings its client."""
    from mora02_core.comfyui import registry
    flows = registry.load_registry().get("flows", {})
    marks = {}
    for key in flows:
        try:
            marks[key] = _marks(registry.load_workflow(key))
        except (OSError, ValueError):
            continue
    return flows, marks


def _from_file(path: Path, flows: dict, marks: dict) -> dict:
    weights, kinds = _marks(_graph(path))
    if not weights:
        return {}
    # One model serves several workflows (Juggernaut draws and upscales). Whether a picture went
    # in tells drawing from working on one. The same weights at best, else a workflow that has
    # them among others; of those left, the one built most alike.
    alike = {k: w for k, (w, ks) in marks.items() if ("LoadImage" in ks) == ("LoadImage" in kinds)}
    same = [k for k, w in alike.items() if w == weights] or [k for k, w in alike.items() if weights < w]
    if same:
        best = min(same, key=lambda k: len(marks[k][1] ^ kinds))
        return {"flow_key": best, "model": flows[best].get("name")}
    names = sorted(re.sub(r"\.(safetensors|ckpt|gguf)$", "", w.split(":")[-1] or w.split(":")[0]) for w in weights)
    api = any(":" in w for w in weights)
    return {"flow_key": None, "model": ", ".join(names), "where": "api" if api else "local"}


def origin(ref: str) -> dict[str, Any]:
    """What is known about one file. Only what is known is in it; {} for a file nobody here made.

    run_id, ts      the run, when it still has a log
    pipeline        its name; ``saved`` says whether a flow of that name can be opened,
                    ``chat`` that a command in the chat started it
    op, model       the step and the model; ``where`` is "local" or "api"
    cost_usd        for an API: what the run was charged, or with ``cost_listed``
                    today's list price, because nobody wrote down the charge
    """
    out = _from_logs(ref) or {}
    flows, marks = _registry()
    if not out.get("model") or not out.get("flow_key"):
        inside = _from_file(assets.resolve_ref(ref), flows, marks)
        out.update({k: v for k, v in inside.items() if v and not out.get(k)})
    entry = flows.get(out.pop("flow_key", None) or "", {})
    out["model"] = out.get("model") or entry.get("name")
    price = entry.get("cost_per_image") or 0
    if out["model"]:
        out["where"] = "api" if price or out.get("cost_usd") else out.get("where") or "local"
    if out.get("where") == "api":
        if not out.get("cost_usd") and price:
            out.update(cost_usd=price, cost_listed=True)
    else:
        out.pop("cost_usd", None)
    name = out.get("pipeline")
    if name:
        out["chat"] = str(name).startswith("chat-")
        out["saved"] = not out["chat"] and spec.resolve_spec_path(str(name)) is not None
    return {k: v for k, v in out.items() if v is not None}
