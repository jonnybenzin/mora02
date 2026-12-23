#!/usr/bin/env python3
"""Where a made file comes from: what the run logs and the file itself say. Offline.

    python3 tests/pipeline/test_origin.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))
TMP = Path(tempfile.mkdtemp(prefix="origin-"))
for name in ("wip", "logs", "specs", "local"):
    (TMP / name).mkdir()
os.environ.update(MORA02_ASSET_STORE_COMFYUI=str(TMP / "wip"), MORA02_PIPELINE_LOG_DIR=str(TMP / "logs"),
                  MORA02_PIPELINE_SPECS_DIR=str(TMP / "specs"), MORA02_PIPELINE_SPECS_LOCAL_DIR=str(TMP / "local"))

from mora02_core import assets  # noqa: E402
from mora02_core.comfyui import registry  # noqa: E402
from mora02_core.pipeline import runlog  # noqa: E402
from mora02_core.pipeline.origin import origin  # noqa: E402

FAILED = 0


def check(what: str, ok: bool, more: object = "") -> None:
    global FAILED
    FAILED += 0 if ok else 1
    print(("  ok    " if ok else "  FAIL  ") + what + ("" if ok else f"  -> {more}"))


def made(name: str, graph: dict | None = None, pad: int = 0) -> str:
    body = b"\x89PNG\r\n" + b"\0" * pad + (b"tEXtprompt\0" + json.dumps(graph).encode() if graph else b"") + b"\0\xff" * 50
    (TMP / "wip" / name).write_bytes(body)
    return f"asset://comfyui/{name}"


def step(run: str, op: str, out: str, **more) -> None:
    runlog.log_event(run, "step", step_id="s", op=op, out=out, status="ok", **more)


(TMP / "specs" / "my-flow.json").write_text(json.dumps({"name": "my-flow", "steps": []}))
a, b = made("a.png"), made("b.png")
runlog.log_event("r1", "run_start", pipeline="my-flow")
step("r1", "image.generate", f"{a}\n{b}", flow="nanban", model="Nano", cost_usd=0.08, inputs=[])
d = origin(a)
check("run, flow and model from the log", (d.get("run_id"), d.get("pipeline"), d.get("saved"), d.get("model")) == ("r1", "my-flow", True, "Nano"), d)
check("an API, and the price of one picture of two", d.get("where") == "api" and d.get("cost_usd") == 0.04 and "cost_listed" not in d, d)

runlog.log_event("r2", "run_start", pipeline="chat-gif")
step("r2", "source.file", a, inputs=[])
step("r2", "notify.image", a, inputs=[{"ref": a}])
step("r2", "gif.create", made("g.gif"), inputs=[{"ref": a}])
check("a step that hands a file on did not make it", origin(a).get("run_id") == "r1", origin(a))
d = origin("asset://comfyui/g.gif")
check("from the chat, no model, no price", d.get("chat") is True and d.get("saved") is False and "model" not in d and "where" not in d and "cost_usd" not in d, d)

for key, op_in in (("photo", False), ("upscale", True), ("epic", False), ("wan-t2v", False), ("nanban", False)):
    d = origin(made(f"{key}.png", registry.load_workflow(key)))
    name = registry.load_registry()["flows"][key]["name"]
    check(f"the file itself says: {key}", d.get("model") == name and "run_id" not in d, d)
check("a price nobody wrote down is called a list price", origin("asset://comfyui/nanban.png").get("cost_listed") is True)
old = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors"}},
       "2": {"class_type": "SaveImage", "inputs": {}}}
d = origin(made("old.png", old))
check("an old picture is not taken for an upscale", d.get("model") == "Juggernaut XL (Photo)" and d.get("where") == "local", d)
d = origin(made("new.png", {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "brandnew_v1.safetensors"}}}))
check("a model the registry does not know keeps its own name", d.get("model") == "brandnew_v1", d)
check("found at the end of a large file too", origin(made("late.mp4", registry.load_workflow("wan-t2v"), pad=1_500_000)).get("where") == "local")
check("a file nobody here made: nothing", origin(made("mine.png")) == {}, origin("asset://comfyui/mine.png"))

step("r1", "image.upscale", made("late.png"), inputs=[], model="M")
check("a log that grew is read again", origin("asset://comfyui/late.png").get("run_id") == "r1")
(TMP / "logs" / "r1.jsonl").unlink()
check("a log that is gone is forgotten", "run_id" not in origin(a), origin(a))
check("path and ref lead to each other", assets.ref_for_url_path("/comfyui/wip/video/x y.mp4") == "asset://comfyui/video/x y.mp4"
      and assets.ref_for_url_path("/elsewhere/x.png") is None and assets.ref_for_url_path("/comfyui/wip/") is None)

print("all passed" if not FAILED else f"{FAILED} failed")
sys.exit(1 if FAILED else 0)
