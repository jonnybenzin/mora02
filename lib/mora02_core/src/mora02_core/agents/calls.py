"""What agents did with their tools, call by call.

A turn's registers in script-runner answer "what happened in this turn" and are
gone with the next restart. This is the record a person looks at later, on the
page of a tool: who called it, with what, what came back.

One JSON line per call, one file per month, under ``<local root>/log/``. It holds
what an agent asked for, so it stays on this machine, in the folder git ignores.
Writing never raises: a full disk costs the record, not the agent's answer.

Without MORA02_AGENTS_LOCAL_DIR in the environment nothing is written, so a test
that imports the tools cannot fill the real record.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ASKED_MAX = 400
GOT_MAX = 240


def _dir() -> Path | None:
    root = os.environ.get("MORA02_AGENTS_LOCAL_DIR", "").strip()
    return Path(root) / "log" if root else None


def _short(text: object, cap: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= cap else s[: cap - 1].rstrip() + "…"


def _names(value: object, key: str) -> str:
    """A list of strings, or of objects with a `key`, as one line."""
    if not isinstance(value, list):
        return ""
    parts = [v.get(key) if isinstance(v, dict) else v for v in value]
    return " | ".join(str(p) for p in parts if p)


def asked(name: str, args: dict) -> str:
    """The one line that says what the agent wanted."""
    if name == "web_search":
        return _names(args.get("queries"), "")
    if name == "web_read":
        return _names(args.get("urls"), "")
    if name in ("note", "verify"):
        return _names(args.get("notes" if name == "note" else "checks"), "claim") or str(args.get("claim") or "")
    if name == "flow_run":
        given = args.get("args")
        extra = ", ".join(f"{k}: {v}" for k, v in given.items()) if isinstance(given, dict) else ""
        return f"{args.get('flow') or ''}" + (f" ({extra})" if extra else "")
    if name == "flow_ops":
        return f"what can follow {args['after']}" if args.get("after") else ""
    if name == "flow_check":
        spec = args.get("spec")
        return str(spec.get("name") or "") if isinstance(spec, dict) else ""
    if name == "poem_brief":
        return ", ".join(f"{k}: {args[k]}" for k in ("topic", "form", "language", "style", "only_today") if k in args)
    if name == "poem_publish":
        return str(args.get("title") or "")
    return str(args.get("name") or args.get("run_id") or "")


def got(name: str, res: dict) -> str:
    """The one line that says what came back."""
    def n(key: str) -> int:
        v = res.get(key)
        return len(v) if isinstance(v, (list, dict)) else int(v or 0)

    def many(count: int, word: str) -> str:
        return f"{count} {word}" + ("" if count == 1 else "s")

    if res.get("error"):
        return str(res["error"])
    if name == "web_search":
        return many(n("unique_urls"), "page") + " found"
    if name == "web_read":
        return many(n("read"), "page") + " read" + (f", {n('failed')} failed" if n("failed") else "")
    if name == "note":
        return f"{n('noted')} noted" + (f", {n('checked')} checked" if n("checked") else "")
    if name == "notes_review":
        return many(n("count") or n("notes"), "note") + (f", {n('open')} open" if n("open") else "")
    if name == "verify":
        return f"{n('checked')} checked" + (f", {n('rejected')} refused" if n("rejected") else "")
    if name == "flows_list":
        return many(n("count"), "flow")
    if name == "flow_ops":
        return many(n("count"), "step")
    if name == "flow_check":
        return "in order" if res.get("ok") else many(n("problems"), "problem")
    if name == "flow_run":
        state = "waits for you in the inbox" if res.get("waiting_for_human") else str(res.get("status") or "")
        return f"{state} · run {res['run_id']}" if res.get("run_id") else state
    if name == "run_status":
        return str(res.get("result") or "")
    if name == "flow_save":
        return "saved"
    if name == "poem_brief":
        return "changed: " + ", ".join(res["changed"]) if res.get("changed") else "read"
    if name == "poem_publish":
        return "published" if res.get("published") else "sent back: " + "; ".join(map(str, res.get("problems") or []))
    return ""


def record(tool: str, *, agent: str = "", what: str = "", result: str = "",
           ok: bool = True, ms: int | None = None, made: dict | None = None) -> None:
    """Append one call. Never raises. `made`: what came of it that a person may open."""
    folder = _dir()
    if folder is None:
        return
    now = datetime.now(timezone.utc)
    line = {"ts": now.isoformat(timespec="seconds"), "tool": tool, "agent": agent,
            "asked": _short(what, ASKED_MAX), "got": _short(result, GOT_MAX), "ok": bool(ok), "ms": ms, **({"made": made} if made else {})}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"tool-calls-{now:%Y-%m}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except (OSError, ValueError):
        pass


def made(name: str, res: dict) -> dict | None:
    """What a call has made, as a pointer: the thing itself stays where it lies, and may be gone."""
    if name == "poem_publish" and res.get("published"):
        return {"kind": "poem", "id": str(res["name"])}
    if name == "flow_run" and res.get("run_id"):
        return {"kind": "run", "id": str(res["run_id"])}
    return None


def outputs(agent: str = "") -> list[dict]:
    """All calls that made something, newest first, over every month there is; of one agent, or of any."""
    return [c for c in _lines(months=None, holding='"made"')
            if isinstance(c.get("made"), dict) and (c.get("agent") == agent if agent else c.get("agent"))][::-1]


def _lines(months: int | None = 2, holding: str = "") -> list[dict]:
    """The calls of the last months (None: of all). `holding`: only lines with these characters are parsed."""
    folder = _dir()
    out: list[dict] = []
    files = sorted(folder.glob("tool-calls-*.jsonl")) if folder else []
    for path in files[-months:] if months else files:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for raw in lines:
            if holding not in raw:
                continue
            try:
                c = json.loads(raw)
            except ValueError:
                continue   # a line cut off by a crash costs itself, not the rest
            if isinstance(c, dict):
                out.append(c)
    return out


def recent(tool: str, limit: int = 12) -> dict:
    """The newest calls of one tool, newest first, and how many there were in
    the files looked at (this month and the one before)."""
    out = [c for c in _lines() if c.get("tool") == tool]
    return {"calls": out[::-1][:max(1, limit)], "count": len(out)}
