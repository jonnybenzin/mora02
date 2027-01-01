#!/usr/bin/env python3
"""Does everything still work after a ComfyUI update? A snapshot before, a comparison after.

Why: ComfyUI, PyTorch and some twenty custom node packs change independently of one
another. A pack that no longer imports does not stop ComfyUI from starting - its nodes
are just gone, and the first to notice is the flow that needed one, weeks later.
Two layers, the cheap one first:

  nodes   what ComfyUI says it can do (/object_info): which packs and nodes are gone,
          which inputs changed on the nodes the workflows use, and whether every
          workflow file still fits. Seconds, no GPU.
  render  six short runs with fixed seeds that together execute every local custom
          pack the workflows use, plus one clip:
            photo    with a style reference (Efficiency, Comfyroll, IPAdapter)
            photo-up the upscale switch of the same flow (Impact's latent upscaler),
                     on its own: it was broken when this script was written, and a
                     run that breaks hides everything after it
            facefix  Impact and Impact Subpack. Not the facedetail switch of photo:
                     its node hangs on the upscaler's output, and without that
                     ComfyUI leaves it out and says nothing
            upscale  UltimateSDUpscale
            cutout   Essentials (rembg)
            video    WAN text-to-video (core nodes only, but the heaviest on PyTorch)
          The paid models (fal, Nano Banana) are never run, only looked up in `nodes`.

A new PyTorch does not give the same pixels for the same seed, so the pictures are
compared roughly (same size, not flat, alike as a small thumbnail) and laid side by
side for a human. The numbers say where to look, the eye decides.

Usage:
  comfyui-check.py snapshot [--no-render]          before the update
  comfyui-check.py compare [REF] [--no-render]     after it (REF: a snapshot folder,
                                                   default: the last `snapshot`)
  ... --only photo,cutout                          just these runs. All of them take about
                                                   five minutes, the clip alone three. A
                                                   snapshot takes the others over from the
                                                   last one of the same versions.
Exit code of compare: 0 nothing found, 1 something to look at.
Results: output/_default/comfyui-check/<YYMMDD-HHMMSS>-<snapshot|compare>/
Environment: COMFYUI_URL (default http://127.0.0.1:8188)
"""

import argparse
import asyncio
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "_default" / "comfyui-check"
# before the import: mora02_core reads the address once, and its default is the container name
os.environ.setdefault("COMFYUI_URL", "http://127.0.0.1:8188")
sys.path.insert(0, str(ROOT / "lib" / "mora02_core" / "src"))

import httpx  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageStat  # noqa: E402

from mora02_core import comfyui as cu  # noqa: E402

URL = cu.COMFYUI_URL
SEED = 4242
PROMPT = "studio portrait of an elderly fisherman in a yellow raincoat, looking into the camera, plain grey background"
CLIP_PROMPT = "a red paper boat drifting on a calm lake, morning light"
RUNS = ("photo", "photo-up", "facefix", "upscale", "cutout", "video")
ALIKE = 8.0   # mean difference of two thumbnails in percent; above it the pair is marked LOOK


# ---- nodes ---------------------------------------------------------------------------

def input_types(info: dict) -> dict[str, dict[str, str]]:
    """{"required": {name: type}, "optional": {...}}; every kind of choice list is COMBO,
    because its entries are file names and samplers, which are allowed to grow."""
    return {group: {name: "COMBO" if isinstance(spec[0], list) else str(spec[0])
                    for name, spec in (info["input"].get(group) or {}).items()}
            for group in ("required", "optional")}


def workflow_files() -> dict[str, dict]:
    """The workflow files of the library, by file name."""
    return {f.name: json.loads(f.read_text())
            for f in sorted(cu.COMFYUI_WORKFLOWS_DIR.glob("*.json")) if f.name != "_registry.json"}


def nodes_used() -> dict[str, set[str]]:
    """{node class: where it is used}: the workflow files, and the nodes the code adds."""
    used: dict[str, set[str]] = {}
    for name, graph in workflow_files().items():
        for node in graph.values():
            used.setdefault(node["class_type"], set()).add(name)
    for file in Path(cu.__file__).parent.glob("*.py"):
        for cls in re.findall(r'"class_type":\s*"([^"]+)"', file.read_text()):
            used.setdefault(cls, set()).add(file.name)
    return used


def in_use(graph: dict, info: dict) -> list[str]:
    """The nodes a save node depends on. ComfyUI looks at no others, and the exported
    files do hold leftovers that nothing is wired to."""
    todo = [nid for nid, node in graph.items() if info.get(node["class_type"], {"output_node": True})["output_node"]]
    seen: list[str] = []
    while todo:
        nid = todo.pop()
        if nid in seen or nid not in graph:
            continue
        seen.append(nid)
        todo += [v[0] for v in graph[nid]["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)]
    return sorted(seen)


def misfits(info: dict) -> list[str]:
    """What this ComfyUI would refuse in the workflow files as they are."""
    found = []
    for name, graph in workflow_files().items():
        for nid in in_use(graph, info):
            node = graph[nid]
            cls, given = node["class_type"], node["inputs"]
            if cls not in info:
                found.append(f"{name}: node {nid} {cls} does not exist")
                continue
            for field, spec in (info[cls]["input"].get("required") or {}).items():
                if field not in given:
                    found.append(f"{name}: node {nid} {cls} has no value for {field}")
                    continue
                value = given[field]
                choices = spec[0] if isinstance(spec[0], list) else None
                if spec[0] == "COMBO" and len(spec) > 1:
                    choices = spec[1].get("options")
                # a LoadImage names a file that every run replaces
                if choices and not isinstance(value, list) and value not in choices and cls != "LoadImage":
                    found.append(f"{name}: node {nid} {cls}.{field} = {value!r} is no longer a choice")
    return found


def read_nodes(client: httpx.Client) -> dict:
    info = client.get("/object_info").json()
    system = client.get("/system_stats").json()["system"]
    return {
        "comfyui": system["comfyui_version"], "pytorch": system["pytorch_version"],
        "nodes": {name: {"module": n["python_module"], "in": input_types(n), "out": [str(o) if not isinstance(o, list) else "COMBO" for o in n["output"]]}
                  for name, n in info.items()},
        "misfits": misfits(info),
    }


def compare_nodes(old: dict, new: dict) -> tuple[list[str], list[str]]:
    """(what to look at, what is only worth knowing)"""
    look, note = [], []
    used = nodes_used()

    def packs(snap: dict) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for name, node in snap["nodes"].items():
            if node["module"].startswith("custom_nodes."):
                out.setdefault(node["module"].split(".", 1)[1], set()).add(name)
        return out

    before, after = packs(old), packs(new)
    for pack in sorted(before.keys() - after.keys()):
        needed = sorted(before[pack] & used.keys())
        (look if needed else note).append(
            f"pack gone: {pack}" + (f" - the workflows need {', '.join(needed)}" if needed else " (no workflow uses it)"))
    for name in sorted(old["nodes"].keys() - new["nodes"].keys()):
        if name in used:
            look.append(f"node gone: {name}, used in {', '.join(sorted(used[name]))}")
    lost = len(old["nodes"].keys() - new["nodes"].keys())
    note.append(f"{lost} nodes gone and {len(new['nodes'].keys() - old['nodes'].keys())} new in total")
    for name in sorted(used.keys() & old["nodes"].keys() & new["nodes"].keys()):
        a, b = old["nodes"][name], new["nodes"][name]
        was, now = {**a["in"]["required"], **a["in"]["optional"]}, {**b["in"]["required"], **b["in"]["optional"]}
        for field in sorted(was.keys() - now.keys()):
            look.append(f"{name}: input {field} is gone")
        for field in sorted(b["in"]["required"].keys() - was.keys()):
            look.append(f"{name}: new required input {field}")
        for field in sorted(was.keys() & now.keys()):
            if was[field] != now[field]:
                look.append(f"{name}: input {field} was {was[field]}, is {now[field]}")
        if a["out"] != b["out"][:len(a["out"])]:
            look.append(f"{name}: outputs were {a['out']}, are {b['out']}")
    look += [f"workflow no longer fits: {m}" for m in new["misfits"] if m not in old["misfits"]]
    note += [f"did not fit before either: {m}" for m in new["misfits"] if m in old["misfits"]]
    return look, note


# ---- render --------------------------------------------------------------------------

def upload(client: httpx.Client, file: Path) -> str:
    """Hand a picture to ComfyUI's input folder; the name it is known by there."""
    with file.open("rb") as f:
        resp = client.post("/upload/image", files={"image": (f"comfyui-check-{file.name}", f, "image/png")},
                           data={"overwrite": "true"})
    resp.raise_for_status()
    return resp.json()["name"]


def style_reference(folder: Path, index: int) -> Path:
    """A drawn picture as style reference: the same on every machine and every run."""
    file = folder / f"style-{index}.png"
    img = Image.new("RGB", (512, 512), ((24, 40, 90), (120, 30, 40))[index])
    draw = ImageDraw.Draw(img)
    for i in range(12):
        box = (i * 40, (i * 97) % 400, i * 40 + 120, (i * 97) % 400 + 120)
        draw.ellipse(box, fill=((240, 170, 40), (40, 180, 170))[(i + index) % 2])
    img.save(file)
    return file


def filled(flow: str, **values) -> dict:
    """A flow's workflow file with values put where its node_map says."""
    graph, at = copy.deepcopy(cu.load_workflow(flow)), cu.load_registry()["flows"][flow]["node_map"]
    for setting, value in values.items():
        graph[at[setting]["node"]]["inputs"][at[setting]["field"]] = value
    return graph


def run(client: httpx.Client, name: str, graph: dict, folder: Path, timeout: int) -> dict:
    """Queue one graph, wait for it, fetch its files as <name>-<n>.<ext>."""
    print(f"  {name} ...", end=" ", flush=True)
    for node in graph.values():
        if "filename_prefix" in node["inputs"]:   # out of the way of the real pictures in wip/
            node["inputs"]["filename_prefix"] = f"comfyui-check/{folder.name}/{name}"
    began = time.monotonic()
    try:
        prompt_id = asyncio.run(cu.queue_prompt(graph))
        history = asyncio.run(cu.poll_completion(prompt_id, timeout=timeout))
    except Exception as exc:   # one broken flow must not keep the others from being tested
        print("FAILED")
        return {"error": str(exc)[:800], "files": []}
    result = {"seconds": round(time.monotonic() - began, 1), "files": [], "error": cu.extract_error(history)}
    outputs = history.get("outputs", {})
    saved = [item for nid in sorted(outputs) for item in outputs[nid].get("images", []) if item.get("type") == "output"]
    for n, item in enumerate(saved, 1):
        data = client.get("/view", params={k: item.get(k, "") for k in ("filename", "subfolder", "type")})
        data.raise_for_status()
        file = folder / f"{name}-{n}{Path(item['filename']).suffix}"
        file.write_bytes(data.content)
        result["files"].append(file.name)
    if not saved and not result["error"]:
        result["error"] = "finished without a file"
    print("FAILED" if result["error"] else "ok", f"{result['seconds']} s, {len(saved)} file(s)")
    return result


def render(client: httpx.Client, folder: Path, source: Path | None, only: list[str]) -> dict:
    """The runs named in `only`. `source`: the picture facefix, upscale and cutout work on - the
    reference snapshot's own, so that a changed photo does not make their comparison
    worthless. It is kept as source.png beside the results."""
    runs = {}
    if "photo" in only:
        styles = [upload(client, style_reference(folder, i)) for i in (0, 1)]
        runs["photo"] = run(client, "photo", cu.build_workflow(
            PROMPT, flow="photo", seed=SEED, batch_size=1, testrun=True,
            style_images=styles, style_weight=0.5), folder, 600)
    if "photo-up" in only:
        runs["photo-up"] = run(client, "photo-up", cu.build_workflow(
            PROMPT, flow="photo", seed=SEED, batch_size=1, testrun=True, upscale=True), folder, 600)
    if source is None and runs.get("photo", {}).get("files"):
        source = folder / runs["photo"]["files"][0]
    if source:
        shutil.copyfile(source, folder / "source.png")
    for name, timeout, values in (("facefix", 300, {"seed": SEED}), ("upscale", 600, {"seed": SEED, "factor": 1.5}), ("cutout", 300, {})):
        if name in only and source is None:
            runs[name] = {"error": "no source picture: the photo run failed or was left out", "files": []}
        elif name in only:
            runs[name] = run(client, name, filled(name, image=upload(client, source), **values), folder, timeout)
    if "video" in only:
        runs["video"] = run(client, "video", cu.build_video_workflow(
            CLIP_PROMPT, flow="wan-t2v", seed=SEED, format="480x480", length=17, fps=16), folder, 1200)
    return runs


def take_over(last: Path, nodes: dict, runs: dict, folder: Path) -> dict:
    """The runs a partial snapshot left out, from the last one - if it was of the same versions."""
    old = json.loads((last / "report.json").read_text())
    if any(old["nodes"][k] != nodes[k] for k in ("comfyui", "pytorch")):
        return runs
    for name in RUNS:
        if name not in runs and name in old["render"]:
            runs[name] = old["render"][name]
            for file in runs[name]["files"]:
                shutil.copyfile(last / file, folder / file)
    return runs


def still(file: Path) -> Image.Image:
    """The picture itself, or the middle frame of a clip."""
    if file.suffix.lower() in (".mp4", ".webm", ".mkv"):
        png = file.with_suffix(".frame.png")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.5", "-i", str(file), "-frames:v", "1", str(png)],
                       check=True)
        file = png
    return Image.open(file).convert("RGBA")


def on_grey(img: Image.Image) -> Image.Image:
    ground = Image.new("RGBA", img.size, (128, 128, 128, 255))
    return Image.alpha_composite(ground, img).convert("RGB")


def compare_render(old: dict, new: dict, ref: Path, folder: Path) -> tuple[list[str], list[str]]:
    look, note = [], []
    for name, was in old.items():
        if name not in new:
            note.append(f"{name}: not run this time")
            continue
        now = new[name]
        if now["error"]:
            (note if was["error"] else look).append(f"{name}: {now['error']}" + (" (failed before too)" if was["error"] else ""))
            continue
        if was["error"]:
            note.append(f"{name}: works now, failed before")
            continue
        note.append(f"{name}: {was['seconds']} s before, {now['seconds']} s now")
        if len(was["files"]) != len(now["files"]):
            look.append(f"{name}: {len(was['files'])} file(s) before, {len(now['files'])} now")
        for a, b in zip(was["files"], now["files"]):
            one, two = still(ref / a), still(folder / b)
            if one.size != two.size:
                look.append(f"{b}: was {one.size}, is {two.size}")
            if one.getchannel("A").getextrema() != two.getchannel("A").getextrema():
                look.append(f"{b}: transparency was {one.getchannel('A').getextrema()}, is {two.getchannel('A').getextrema()}")
            left, right = on_grey(one), on_grey(two)
            if max(ImageStat.Stat(right.convert("L")).stddev) < 3:
                look.append(f"{b}: the picture is flat (one colour)")
            small = [i.resize((64, 64), Image.Resampling.BOX) for i in (left, right)]
            diff = sum(ImageStat.Stat(ImageChops.difference(*small)).mean) / 3 / 2.55
            (look if diff > ALIKE else note).append(f"{b}: {diff:.1f} % different from before")
            pair = Image.new("RGB", (1220, 600), "white")
            for x, img in ((0, left), (620, right)):
                img.thumbnail((600, 600))
                pair.paste(img, (x, 0))
            pair.save(folder / f"pair-{Path(b).stem}.png")
    return look, note


# ---- commands ------------------------------------------------------------------------

def last_snapshot() -> Path:
    done = sorted(f.parent for f in OUT.glob("*-snapshot/report.json"))
    if not done:
        sys.exit("no snapshot to compare with - run `comfyui-check.py snapshot` before the update")
    return done[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("snapshot", "compare"))
    parser.add_argument("ref", nargs="?", type=Path, help="compare: the snapshot folder to hold against")
    parser.add_argument("--no-render", action="store_true", help="only the node lists, no GPU")
    parser.add_argument("--only", default=",".join(RUNS), help=f"these runs only, of {', '.join(RUNS)}")
    args = parser.parse_args()
    only = args.only.split(",")
    if set(only) - set(RUNS):
        parser.error(f"--only knows {', '.join(RUNS)}")

    ref = (args.ref or last_snapshot()) if args.command == "compare" else None
    old = json.loads((ref / "report.json").read_text()) if ref else None
    folder = OUT / f"{time.strftime('%y%m%d-%H%M%S')}-{args.command}"
    with httpx.Client(base_url=URL, timeout=120) as client:
        try:
            nodes = read_nodes(client)
        except httpx.HTTPError as exc:
            sys.exit(f"ComfyUI does not answer at {URL}: {exc}")
        folder.mkdir(parents=True)
        print(f"ComfyUI {nodes['comfyui']}, PyTorch {nodes['pytorch']}, {len(nodes['nodes'])} nodes")
        runs = {}
        if not args.no_render:
            done = sorted(f.parent for f in OUT.glob("*-snapshot/source.png"))
            last = ref or (done[-1] if done and len(only) < len(RUNS) else None)
            source = last / "source.png" if last and (last / "source.png").exists() else None
            runs = render(client, folder, source, only)
            if last and not ref:
                runs = take_over(last, nodes, runs, folder)
    (folder / "report.json").write_text(json.dumps({"nodes": nodes, "render": runs}, indent=1))

    if not old:
        for m in nodes["misfits"]:
            print("  does not fit already:", m)
        for name, r in runs.items():
            if r["error"]:
                print(f"  {name} failed already:", r["error"])
        print("snapshot:", folder)
        return 0

    look, note = compare_nodes(old["nodes"], nodes)
    if runs and old["render"]:
        more = compare_render(old["render"], runs, ref, folder)
        look, note = look + more[0], note + more[1]
    elif not args.no_render:
        note.append("the snapshot has no pictures, so none were compared")
    print(f"\nbefore: ComfyUI {old['nodes']['comfyui']}, PyTorch {old['nodes']['pytorch']} ({ref.name})")
    for line in note:
        print("  ", line)
    print(f"\nLOOK AT ({len(look)}):" if look else "\nnothing to look at")
    for line in look:
        print("  !", line)
    print("results:", folder)
    return 1 if look else 0


if __name__ == "__main__":
    sys.exit(main())
