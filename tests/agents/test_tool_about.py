#!/usr/bin/env python3
"""What a person reads about the tools, and the record of their calls, offline.

    bash tests/agents/run-all.sh
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))
sys.path.insert(0, str(REPO / "apps" / "script-runner" / "app"))

TMP = Path(tempfile.mkdtemp(prefix="tool-about-"))
os.environ["MORA02_AGENTS_DIR"] = str(REPO / "agents")
os.environ["MORA02_AGENTS_LOCAL_DIR"] = str(TMP)

import agents as A  # noqa: E402
import mcp_tools as M  # noqa: E402
from mora02_core.agents import calls  # noqa: E402

FAILED = 0


def check(what: str, ok: bool, more: object = "") -> None:
    global FAILED
    FAILED += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + what + ("" if ok else f"  -> {more}"))


def call(name: str, args: dict) -> dict:
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    return asyncio.run(M._dispatch(msg))


about = json.loads((REPO / "agents" / "about.json").read_text(encoding="utf-8"))
tools = A.get_tools()["tools"]
bare = [t for t in tools if not t.get("about")]
check("every tool has a text for people", not bare, [t["id"] for t in bare])
check("the text for people stands on the card", all(t["what"] == t["about"]["does"] for t in tools if t.get("about")))
check("what the model reads is untouched",
      all(t["description"] == next(m for m in M.TOOLS if t["id"].endswith("__" + m["name"]))["description"]
          for t in tools if t["source"] == "mcp"))
known = {m["name"] for m in M.TOOLS} | {t["id"] for t in tools} | {"gateway:" + t["id"] for t in tools}
check("no text without its tool", not set(about["tools"]) - known, set(about["tools"]) - known)
paths = {c.split(" · ")[0] for a in about["tools"].values() for c in a["code"]} - {"OpenClaw"}
check("every file named exists", all((REPO / p).is_file() for p in paths), [p for p in paths if not (REPO / p).is_file()])
names = {(c.split(" · ")[0], n.strip()) for a in about["tools"].values() for c in a["code"] if " · " in c
         for n in c.split(" · ")[1].split(",") if n.strip() not in {m["name"] for m in M.TOOLS}}
lost = [(p, n) for p, n in names if f"def {n}(" not in (REPO / p).read_text(encoding="utf-8")]
check("every function named exists", not lost, lost)
skills = A.get_skills()["skills"]
check("every skill has a text for people", all(s["does"] for s in skills), [s["name"] for s in skills if not s["does"]])

M.begin_turn(None, session="s", agent="recherche")
call("note", {"notes": [{"claim": "The first finding", "source": "https://example.org"}, {"claim": "The second"}]})
call("run_status", {"run_id": "no-such-run"})
M.end_turn()
call("notes_review", {})
M.end_turn()
r = A.get_tool_calls("mora02__note")
c = (r["calls"] or [{}])[0]
check("a call is kept with agent, question and answer",
      r["count"] == 1 and c.get("agent") == "recherche" and c.get("asked") == "The first finding | The second"
      and c.get("got") == "2 noted" and c.get("ok") is True, r)
c = (A.get_tool_calls("mora02__run_status")["calls"] or [{}])[0]
check("a failed call says so", c.get("ok") is False and "no-such-run" in c.get("got", ""), c)
c = (A.get_tool_calls("mora02__notes_review")["calls"] or [{}])[0]
check("a call outside a turn names no agent", c.get("agent") == "", c)
check("a tool never used has no calls", A.get_tool_calls("exec") == {"calls": [], "count": 0})
calls.record("gateway:web_search", agent="x")
check("the two web_search do not mix",
      A.get_tool_calls("web_search")["count"] == 1 and A.get_tool_calls("mora02__web_search")["count"] == 0)
for i in range(30):
    calls.record("flow_ops", what=f"n{i}", ok=True)
r = A.get_tool_calls("mora02__flow_ops", limit=5)
check("newest first, and no more than asked for",
      [x["asked"] for x in r["calls"]] == ["n29", "n28", "n27", "n26", "n25"] and r["count"] == 30, r)
with open(next((TMP / "log").glob("*.jsonl")), "a", encoding="utf-8") as fh:
    fh.write('{"tool": "flow_o\n')
check("a broken line costs only itself", A.get_tool_calls("mora02__flow_ops")["count"] == 30)
os.environ["MORA02_SCRIPT_RUNNER_DATA"] = str(TMP / "data")
import outputs as O  # noqa: E402
M._POEMS = TMP
M.begin_turn(None, session="s", agent="poet")
call("poem_publish", {"title": "One", "poem": "I"})
call("poem_publish", {"title": "", "poem": "x" * 50})
M.end_turn()
calls.record("flow_run", agent="poet", what="harbour", made=calls.made("flow_run", {"run_id": "r1"}))


async def detail(run_id):
    return {"steps": [{"step_id": "a", "url": "http://h/comfyui/wip/a.png", "urls": ["http://h/comfyui/wip/a.png", "http://h/comfyui/wip/b.png"], "out": "asset://comfyui/a.png"},
                      {"step_id": "b", "out": "A text"}, {"step_id": "c", "out": None}]}
O.pipelines.pipeline_run_detail = detail
r = asyncio.run(O.get_outputs("poet"))
check("what an agent made: the files and texts of its runs, its poems, not what was sent back",
      [x.get("url", x.get("text")) for x in r["outputs"]] == ["http://h/comfyui/wip/a.png", "http://h/comfyui/wip/b.png", "A text", "One\n\nI\n"] and r["next"] is None, r)
check("and nobody else's", asyncio.run(O.get_outputs("recherche"))["outputs"] == [])
old = TMP / "log" / "tool-calls-2026-01.jsonl"   # many months back: what was made then still counts
old.write_text('{"ts": "2026-01-02T00:00:00+00:00", "tool": "flow_run", "agent": "poet", "asked": "old", "made": {"kind": "run", "id": "r0"}}\n', encoding="utf-8")
for m in ("2026-02", "2026-03"):
    (TMP / "log" / f"tool-calls-{m}.jsonl").write_text("", encoding="utf-8")
check("the record goes back to its beginning", len(asyncio.run(O.get_outputs("poet"))["outputs"]) == 7)
r = asyncio.run(O.get_all_outputs(limit=1))
check("all agents, in pages, each with its maker", r["outputs"][0]["agent"] == "poet" and r["next"] == 1, r)
r = [x for x in asyncio.run(O.get_all_outputs())["outputs"] if x.get("poem")]
check("a poem comes without its lines there", len(r) == 1 and "text" not in r[0] and r[0]["title"] == "One", r)
check("and with them when it is asked for", asyncio.run(O.get_poem(r[0]["poem"]))["text"] == "One\n\nI\n")
for bad in ("../secret", "nope"):
    try:
        asyncio.run(O.get_poem(bad))
        check("no poem by that name", False, bad)
    except O.HTTPException as e:
        check("no poem by that name", e.status_code == 404)
del os.environ["MORA02_AGENTS_LOCAL_DIR"]
calls.record("flow_ops")
check("without a local root nothing is written", calls.recent("flow_ops") == {"calls": [], "count": 0})
odd = [(m["name"], a) for m in M.TOOLS for a in ({}, {"queries": 3, "urls": "x", "notes": [1, None], "args": [], "spec": "s"})]
check("odd arguments never break the record", all(isinstance(calls.asked(n, a), str) and isinstance(calls.got(n, {}), str) for n, a in odd))

print("all passed" if not FAILED else f"{FAILED} failed")
sys.exit(1 if FAILED else 0)
