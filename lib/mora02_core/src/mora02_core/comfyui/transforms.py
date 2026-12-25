"""Image-transform endpoints: expand (outpaint) and upscale.

Both follow the same shape: take an image URL from the pilot, upload it
to ComfyUI's input dir, run a specialized workflow, return Assets.
"""

import copy
import random
from pathlib import Path
from typing import Optional

import httpx

from mora02_core import costs
from mora02_core._common import get_logger, segment_problem
from mora02_core.assets import Asset
from mora02_core.comfyui._config import COMFYUI_URL
from mora02_core.comfyui.client import (
    extract_filenames,
    poll_completion,
    queue_prompt,
)
from mora02_core.comfyui.builders import stamp_output_prefix
from mora02_core.comfyui.registry import book_images, load_registry, load_workflow, resolve_flow
# ceiling for an image fetched from the asset server on the way into ComfyUI
MAX_SOURCE_IMAGE_BYTES = 50 * 1024 * 1024

_log = get_logger("mora02_core.comfyui.transforms")


def _wip_path(filename: str) -> Path:
    """Map an output filename to its in-container path on the wip mount.

    Container layout: /output/comfyui-wip/<filename> (writable) or
    /images/wip/<filename> (read-only). We return the writable one for
    Asset.path; consumers compute UI URLs from metadata.
    """
    return Path("/output/comfyui-wip") / filename


def _asset_for(filename: str) -> Asset:
    return Asset(
        id=filename,
        type="image",
        path=_wip_path(filename),
        metadata={"url": f"/comfyui/wip/{filename}"},
    )


async def read_source_image(image_url: str) -> tuple[str, bytes]:
    """Bytes of one of the stack's own assets, by its path on the asset server.

    Returns (filename, bytes). Only a leading-``/`` path is accepted: a remote
    URL here was a readable SSRF - the response landed in ComfyUI's input
    directory, viewable via /view (review 5, A5). Local mounts are read
    directly, everything else via the internal nginx-images service.
    """
    if not image_url.startswith("/"):
        raise ValueError("image source must be a path on the asset server, not a URL")
    filename = Path(image_url).name
    problem = segment_problem(filename)
    if problem:
        raise ValueError(f"image name {problem}")
    local_path: Optional[Path] = None
    if "/comfyui/wip/" in image_url:
        local_path = Path("/images/wip") / filename
    elif "/output/" in image_url:
        local_path = Path("/output/comfyui-wip") / filename
    if local_path and local_path.exists():
        return filename, local_path.read_bytes()
    download_url = f"http://nginx-images:80{image_url}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(download_url)
    if resp.status_code != 200:
        raise Exception(f"Failed to download image: {resp.status_code} (tried {download_url})")
    if len(resp.content) > MAX_SOURCE_IMAGE_BYTES:
        raise ValueError("image source larger than the 50 MB ceiling")
    return filename, resp.content


async def upload_image_url_to_comfyui(image_url: str, image_data: Optional[bytes] = None) -> str:
    """POST one of the stack's own images to ComfyUI's /upload/image as a
    deterministic 'expand_' prefixed name. Pass ``image_data`` when the bytes
    were already read (see :func:`read_source_image`) to save the second fetch."""
    if image_data is None:
        filename, image_data = await read_source_image(image_url)
    else:
        filename = Path(image_url).name
    dest_name = f"expand_{filename}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        upload_resp = await client.post(
            f"{COMFYUI_URL}/upload/image",
            files={"image": (dest_name, image_data, "image/png")},
            data={"overwrite": "true"},
        )
        if upload_resp.status_code == 200:
            return upload_resp.json().get("name", dest_name)
    return dest_name


async def expand_image(
    image_url: str,
    prompt: str = "",
    target_size: int = 1920,
    seed: Optional[int] = None,
    steps: Optional[int] = None,
    feathering: Optional[int] = None,
    *,
    user_id: str = "default",
) -> dict:
    """Outpaint an image onto a target_size x target_size canvas.

    The padding is computed from the source's REAL size, per axis, so a
    2048 square (flux-ultra), a 1024 square (SDXL) and a 768x1152 portrait
    all end up centred on the same square canvas. It used to assume a 1024
    square: a larger source then got no border at all, a portrait one an
    off-centre canvas (found with the first flux-ultra batch, 2026-09-24).
    Without PIL the old assumption stands. An axis already at or above the
    target gets no padding on that axis.
    Returns a dict with subtype + assets (list[Asset]).
    """
    _log.info("expand user=%s target=%dx%d", user_id, target_size, target_size)
    actual_seed = seed or random.randint(0, 2**31 - 1)
    filename, image_data = await read_source_image(image_url)
    source_w = source_h = 1024
    try:
        from io import BytesIO
        from PIL import Image  # optional: only the size is read
        with Image.open(BytesIO(image_data)) as im:
            source_w, source_h = im.size
    except Exception:  # noqa: BLE001 - no PIL, or an undecodable file: 1024 square
        _log.warning("expand: could not read the source size of %s, assuming 1024x1024", filename)
    comfyui_filename = await upload_image_url_to_comfyui(image_url, image_data)

    pad_x = max(0, (target_size - source_w) // 2)
    pad_y = max(0, (target_size - source_h) // 2)
    _log.info("expand source=%dx%d pad=%d/%d", source_w, source_h, pad_x, pad_y)

    flow = "expand"
    registry = load_registry()
    flow_config = registry["flows"][flow]
    node_map = flow_config.get("node_map", {})
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(flow)))

    if "image" in node_map:
        nm = node_map["image"]
        wf[nm["node"]]["inputs"][nm["field"]] = comfyui_filename
    if "prompt" in node_map:
        nm = node_map["prompt"]
        default_prompt = (
            "extend the background naturally, same style, same lighting, "
            "same scene, seamless continuation, high quality"
        )
        wf[nm["node"]]["inputs"][nm["field"]] = prompt or default_prompt
    if "seed" in node_map:
        nm = node_map["seed"]
        wf[nm["node"]]["inputs"][nm["field"]] = actual_seed
    pads = {"pad_left": pad_x, "pad_right": pad_x, "pad_top": pad_y, "pad_bottom": pad_y}
    for pad_key, pad in pads.items():
        if pad_key in node_map:
            nm = node_map[pad_key]
            wf[nm["node"]]["inputs"][nm["field"]] = pad
    if steps and "steps" in node_map:
        nm = node_map["steps"]
        wf[nm["node"]]["inputs"][nm["field"]] = steps
    if feathering is not None and "feathering" in node_map:
        nm = node_map["feathering"]
        wf[nm["node"]]["inputs"][nm["field"]] = feathering

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=300, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]

    return {
        "subtype": "expand_result",
        "source_image": image_url,
        "prompt": prompt,
        "seed": actual_seed,
        "source_size": f"{source_w}x{source_h}",
        "target": f"{target_size}x{target_size}",
        "prompt_id": prompt_id,
        "assets": assets,
        "count": len(assets),
    }


async def upscale_image(
    image_url: str,
    factor: float = 2.0,
    prompt: str = "",
    denoise: Optional[float] = None,
    seed: Optional[int] = None,
    steps: Optional[int] = None,
    cfg: Optional[float] = None,
    *,
    user_id: str = "default",
) -> dict:
    """Hybrid SDXL-Tile upscaler (Juggernaut + 4x-UltraSharp + UltimateSDUpscale).

    factor: 1.5–4.0; denoise: 0.05–0.5 (default 0.2 sweet-spot).
    """
    _log.info("upscale user=%s factor=%s", user_id, factor)
    actual_seed = seed or random.randint(0, 2**31 - 1)
    factor = max(1.5, min(4.0, float(factor)))
    comfyui_filename = await upload_image_url_to_comfyui(image_url)

    flow = "upscale"
    registry = load_registry()
    flow_config = registry["flows"][flow]
    node_map = flow_config.get("node_map", {})
    suffix = flow_config.get("prompt_suffix", "")
    default_negative = flow_config.get("negative", "")
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(flow)))

    if "image" in node_map:
        nm = node_map["image"]
        wf[nm["node"]]["inputs"][nm["field"]] = comfyui_filename
    if "prompt" in node_map:
        nm = node_map["prompt"]
        user_part = (prompt or "").strip()
        full_prompt = (user_part + suffix) if user_part else suffix.lstrip(", ")
        wf[nm["node"]]["inputs"][nm["field"]] = full_prompt
    if "negative" in node_map:
        nm = node_map["negative"]
        wf[nm["node"]]["inputs"][nm["field"]] = default_negative
    if "seed" in node_map:
        nm = node_map["seed"]
        wf[nm["node"]]["inputs"][nm["field"]] = actual_seed
    if "factor" in node_map:
        nm = node_map["factor"]
        wf[nm["node"]]["inputs"][nm["field"]] = float(factor)
    if denoise is not None and "denoise" in node_map:
        nm = node_map["denoise"]
        wf[nm["node"]]["inputs"][nm["field"]] = max(0.05, min(0.5, float(denoise)))
    if steps is not None and "steps" in node_map:
        nm = node_map["steps"]
        wf[nm["node"]]["inputs"][nm["field"]] = max(8, min(40, int(steps)))
    if cfg is not None and "cfg" in node_map:
        nm = node_map["cfg"]
        wf[nm["node"]]["inputs"][nm["field"]] = max(1.0, min(12.0, float(cfg)))

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=600, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]

    return {
        "subtype": "upscale_result",
        "source_image": image_url,
        "prompt": prompt,
        "seed": actual_seed,
        "factor": factor,
        "denoise": denoise if denoise is not None else 0.2,
        "prompt_id": prompt_id,
        "assets": assets,
        "count": len(assets),
    }


def _format_for_size(width: int, height: int) -> str:
    """portrait / landscape / square from a sketch's own proportions."""
    if width <= 0 or height <= 0:
        return "square"
    ratio = width / height
    if ratio < 0.85:
        return "portrait"
    if ratio > 1.18:
        return "landscape"
    return "square"


def _is_placeholder_image(path: Path) -> bool:
    """True for the 64x64 all-black square the Nano Banana node emits on API errors."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            if max(im.size) > 64:
                return False
            lo, hi = im.convert("L").getextrema()
            return hi == 0
    except Exception:  # noqa: BLE001 - no PIL or unreadable: not our call to make
        return False


async def edit_image(
    image_url: str,
    prompt: str,
    *,
    flow: str = "nanban",
    image_format: Optional[str] = None,
    temperature: Optional[float] = None,
    user_id: str = "default",
) -> dict:
    """Edit an existing image from an instruction ("put a blue hat on the rabbit").

    Not a diffusion img2img: the Gemini image models take the source picture plus
    an instruction and answer with a new picture. So there is no denoise strength
    and no seed to fix — the dials a diffusion flow would offer do not exist here,
    and pretending otherwise would only produce parameters that are silently
    ignored.

    ``flow`` is the user-facing generate flow ("nanban" / "nanban-pro"); the
    matching ``-edit`` variant is what actually runs. Keeping them as separate
    registry entries means the generate flows are untouched by editing.
    """
    edit_flow = flow if flow.endswith("-edit") else f"{flow}-edit"
    registry = load_registry()
    flow_config = registry["flows"].get(edit_flow)
    if flow_config is None:
        available = sorted(
            k[: -len("-edit")] for k in registry["flows"] if k.endswith("-edit")
        )
        raise ValueError(
            f"no editing flow for {flow!r} — available: {', '.join(available)}"
        )

    _log.info("edit user=%s flow=%s src=%s", user_id, edit_flow, image_url)
    filename, image_data = await read_source_image(image_url)
    comfyui_filename = await upload_image_url_to_comfyui(image_url, image_data)

    node_map = flow_config.get("node_map", {})
    # No format given = keep the source's shape. The workflow file says 1:1,
    # so a landscape render came back as a square crop (sketch flow, 2026-09-10).
    if image_format is None and "aspect_ratio" in node_map:
        try:
            from io import BytesIO
            from PIL import Image
            with Image.open(BytesIO(image_data)) as im:
                image_format = _format_for_size(*im.size)
        except Exception:  # noqa: BLE001 - no PIL or undecodable: the file's default stays
            pass
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(edit_flow)))

    nm = node_map["image"]
    wf[nm["node"]]["inputs"][nm["field"]] = comfyui_filename
    nm = node_map["prompt"]
    wf[nm["node"]]["inputs"][nm["field"]] = prompt
    if image_format and "aspect_ratio" in node_map:
        aspect = flow_config.get("format_to_aspect", {}).get(image_format)
        if aspect:
            nm = node_map["aspect_ratio"]
            wf[nm["node"]]["inputs"][nm["field"]] = aspect
    if temperature is not None and "cfg" in node_map:
        # The registry maps "cfg" onto the node's temperature field for these flows.
        cap = float(flow_config.get("cfg_max", 2.0))
        nm = node_map["cfg"]
        wf[nm["node"]]["inputs"][nm["field"]] = max(0.0, min(cap, float(temperature)))

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=300, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]
    # The Gemini node reports success and writes a 64x64 black square when
    # the API refused (quota, billing, safety). Found 2026-09-10: the key had
    # moved to a project without billing and every edit "succeeded" as a
    # black image on Signal. A placeholder is a failure with a reason.
    for a in assets:
        if _is_placeholder_image(a.path):
            raise RuntimeError(
                f"{edit_flow}: the Gemini node returned its placeholder image - the API "
                "refused the request (quota or billing on the GOOGLE_API_KEY project, or a "
                "safety block); the ComfyUI log has the response"
            )

    return {
        "subtype": "edit_result",
        "source_image": image_url,
        "flow": edit_flow,
        "flow_name": flow_config.get("name"),
        "prompt": prompt,
        "cost_usd": costs.usd_of(book_images(flow_config, wf, len(assets))),
        "assets": assets,
    }


# Human-facing matting model names -> what the rembg node expects. The node's own
# labels carry a description after the colon ("u2net: general purpose"), which is
# not something a pipeline author should have to type.
_CUTOUT_MODELS = {
    "isnet": "isnet-general-use: general purpose",
    "u2net": "u2net: general purpose",
    "human": "u2net_human_seg: human segmentation",
    "anime": "isnet-anime: anime illustrations",
    "silueta": "silueta: very small u2net",
}


# The one ControlNet the sketch path uses: xinsir's Union for SDXL (promax),
# scribble/lineart/canny/depth in a single file. Lives in the ComfyUI
# controlnet folder; the name is what the CR stack node lists.
SKETCH_CONTROLNET = "controlnet-union-sdxl-1.0-promax.safetensors"
# The Union model wants to be told which of its heads to use; ComfyUI's
# SetUnionControlNetType names them in groups. Our words map onto those.
SKETCH_CONTROL_TYPES = {
    "scribble": "hed/pidi/scribble/ted",
    "lineart": "canny/lineart/anime_lineart/mlsd",
    "canny": "canny/lineart/anime_lineart/mlsd",
    "auto": "auto",
}
# Node ids this function adds; the SDXL graphs use 300-539, nothing above.
_SKETCH_NODES = {"load": "950", "cnet": "951", "union": "952", "apply": "953"}
_STACK_APPLY_CLASS = "Apply ControlNet Stack"   # the (switched-off) stack every SDXL graph carries


def prepare_control_image(image_data: bytes) -> bytes:
    """A sketch as the control model wants it: white lines on black, full contrast.

    A drawing exported from Procreate is dark lines on grey or white; the
    scribble and lineart heads of the Union model were trained on the
    inverse. Autocontrast first, then invert when the page is lighter than
    the lines. Returns PNG bytes; without PIL the bytes pass through untouched.
    """
    try:
        from io import BytesIO
        from PIL import Image, ImageOps
    except ImportError:
        return image_data
    with Image.open(BytesIO(image_data)) as im:
        grey = ImageOps.autocontrast(im.convert("L"), cutoff=1)
        # mean above mid-grey = light page with dark lines -> invert
        hist = grey.histogram()
        mean = sum(i * n for i, n in enumerate(hist)) / max(1, sum(hist))
        if mean > 127:
            grey = ImageOps.invert(grey)
        out = BytesIO()
        grey.convert("RGB").save(out, format="PNG")
        return out.getvalue()


async def render_sketch(
    image_url: str,
    prompt: str,
    *,
    flow: str = "concept",
    strength: float = 0.7,
    end_percent: float = 0.7,
    control: str = "scribble",
    prepare: bool = True,
    image_format: Optional[str] = None,
    seed: Optional[int] = None,
    steps: Optional[int] = None,
    cfg: Optional[float] = None,
    style_images: Optional[list[str]] = None,
    style_weight: float = 0.7,
    user_id: str = "default",
) -> dict:
    """Work a sketch up into a finished image: the lines stay, the prompt decides the look.

    Not img2img (which would keep colours and blur the drawing) and not
    image.edit (which keeps the picture and changes one thing): the sketch is
    a *constraint* fed through ControlNet, the picture is drawn from scratch
    against it. Any SDXL flow with the CR ControlNet stack works - concept,
    photo, epic - so the checkpoint is a look, chosen by ``flow``.

    ``strength`` is how firmly the model holds on to the lines (0-1),
    ``end_percent`` the point in the denoising after which it may let go,
    ``control`` which head of the Union model reads the drawing (scribble
    for loose strokes, lineart for clean lines, canny for edges). With
    ``prepare`` the sketch is turned into white lines on black first, which
    is what those heads expect; switch it off for a control map you made
    yourself. Without ``image_format`` the canvas follows the sketch's own
    proportions.

    The graph's own CR ControlNet stack is not used: it loads the model by
    name inside the node, so the Union type could not be set. Instead the
    core chain ControlNetLoader -> SetUnionControlNetType ->
    ControlNetApplyAdvanced is spliced in where the stack sat.
    """
    from mora02_core.comfyui.builders import build_workflow

    flow_key = resolve_flow(flow)
    union_type = SKETCH_CONTROL_TYPES.get(control)
    if union_type is None:
        raise ValueError(f"unknown control {control!r}; one of {sorted(SKETCH_CONTROL_TYPES)}")
    filename, image_data = await read_source_image(image_url)
    if image_format is None:
        try:
            from io import BytesIO
            from PIL import Image  # optional: only the size is read
            with Image.open(BytesIO(image_data)) as im:
                image_format = _format_for_size(*im.size)
        except Exception:  # noqa: BLE001 - no PIL, or an undecodable file: square
            image_format = "square"
    if prepare:
        image_data = prepare_control_image(image_data)
    comfyui_filename = await upload_image_url_to_comfyui(image_url, image_data)

    wf = build_workflow(
        prompt, flow=flow_key, seed=seed, batch_size=1, format=image_format,
        cfg=cfg, steps=steps, style_images=style_images, style_weight=style_weight,
    )
    # Where the stack sat: its positive/negative sources become ours, and
    # whoever consumed its outputs now consumes the new apply node.
    apply_ids = [nid for nid, n in wf.items() if n.get("class_type") == _STACK_APPLY_CLASS]
    if not apply_ids:
        raise ValueError(f"flow {flow_key!r} has no ControlNet stack - use photo, epic or concept")
    old_apply = apply_ids[0]
    pos_src = wf[old_apply]["inputs"]["positive"]
    neg_src = wf[old_apply]["inputs"]["negative"]
    stack_src = wf[old_apply]["inputs"].get("cnet_stack")
    n = _SKETCH_NODES
    for node in wf.values():
        for key, val in list(node.get("inputs", {}).items()):
            if isinstance(val, list) and len(val) == 2 and val[0] == old_apply:
                node["inputs"][key] = [n["apply"], val[1]]
    del wf[old_apply]
    if isinstance(stack_src, list) and stack_src and stack_src[0] in wf:
        del wf[stack_src[0]]
    wf[n["load"]] = {"class_type": "LoadImage",
                     "inputs": {"image": comfyui_filename, "upload": "image"},
                     "_meta": {"title": "Sketch (control image)"}}
    wf[n["cnet"]] = {"class_type": "ControlNetLoader",
                     "inputs": {"control_net_name": SKETCH_CONTROLNET},
                     "_meta": {"title": "ControlNet Union SDXL"}}
    wf[n["union"]] = {"class_type": "SetUnionControlNetType",
                      "inputs": {"control_net": [n["cnet"], 0], "type": union_type},
                      "_meta": {"title": f"Union head: {control}"}}
    wf[n["apply"]] = {"class_type": "ControlNetApplyAdvanced",
                      "inputs": {"positive": pos_src, "negative": neg_src,
                                 "control_net": [n["union"], 0], "image": [n["load"], 0],
                                 "strength": max(0.0, min(1.0, float(strength))),
                                 "start_percent": 0.0,
                                 "end_percent": max(0.0, min(1.0, float(end_percent)))},
                      "_meta": {"title": "Apply sketch"}}
    _log.info("render_sketch user=%s flow=%s src=%s control=%s strength=%s end=%s format=%s styles=%d",
              user_id, flow_key, image_url, control, strength, end_percent, image_format,
              len(style_images or ()))

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=600, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]
    flow_config = load_registry()["flows"][flow_key]
    return {
        "subtype": "render_result",
        "source_image": image_url,
        "flow": flow_key,
        "flow_name": flow_config.get("name"),
        "prompt": prompt,
        "strength": strength,
        "end_percent": end_percent,
        "control": control,
        "format": image_format,
        "assets": assets,
    }


async def cutout_image(
    image_url: str,
    *,
    model: str = "isnet",
    device: str = "CUDA",
    user_id: str = "default",
) -> dict:
    """Cut the subject out of an image and return a PNG with a real alpha channel.

    Two things decide whether the result has the grey halo that makes a cutout
    look pasted on. The matte comes from the matting model, but the COLOUR must
    come from the untouched original: the remover hands back premultiplied
    pixels, and storing those as a straight-alpha PNG makes every viewer darken
    the soft edge a second time. The workflow therefore joins the original image
    with the matte rather than saving the remover's own output.

    What remains after that is not fixable here: a pixel that is half subject and
    half background genuinely contains both colours. That residue is why a
    cutout against a strongly coloured background keeps a faint tint.

    ``model`` picks the matting model; ``"inspyrenet"`` switches to the finer
    (and slower) InSPyReNet flow, which needs the ``transparent-background``
    package in the ComfyUI image.
    """
    pro = model == "inspyrenet"
    flow = "cutout-pro" if pro else "cutout"
    if not pro and model not in _CUTOUT_MODELS:
        raise ValueError(
            f"unknown cutout model {model!r} — available: "
            + ", ".join(sorted(_CUTOUT_MODELS)) + ", inspyrenet"
        )

    registry = load_registry()
    flow_config = registry["flows"][flow]
    node_map = flow_config.get("node_map", {})
    _log.info("cutout user=%s flow=%s model=%s src=%s", user_id, flow, model, image_url)

    comfyui_filename = await upload_image_url_to_comfyui(image_url)
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(flow)))
    nm = node_map["image"]
    wf[nm["node"]]["inputs"][nm["field"]] = comfyui_filename
    if not pro:
        nm = node_map["model"]
        wf[nm["node"]]["inputs"][nm["field"]] = _CUTOUT_MODELS[model]
        nm = node_map["device"]
        wf[nm["node"]]["inputs"][nm["field"]] = device

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=300, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]

    return {
        "subtype": "cutout_result",
        "source_image": image_url,
        "flow": flow,
        "flow_name": flow_config.get("name"),
        "model": model,
        "assets": assets,
    }


async def erase_image(
    image_url: str,
    *,
    prompt: str = "",
    model: str = "isnet",
    grow: int = 90,
    seed: int | None = None,
    steps: int | None = None,
    user_id: str = "default",
) -> dict:
    """Remove the subject from an image and paint the scene back in behind it.

    The mirror image of :func:`cutout_image`: the same matte, used the other way
    round. There it decided what to KEEP, here it marks what to REPLACE — so the
    two together split one picture into a foreground layer with alpha and a
    complete background, which is what a parallax animation needs.

    The matte is deliberately grown before filling. One that stops exactly at the
    fur leaves a rim of subject pixels standing, and a fill model will happily
    build them into the new background — a ghost outline that is far more
    noticeable than a slightly larger hole.
    """
    flow = "erase"
    registry = load_registry()
    flow_config = registry["flows"][flow]
    node_map = flow_config.get("node_map", {})
    actual_seed = seed if seed is not None else random.randint(0, 2**31 - 1)
    _log.info("erase user=%s model=%s grow=%d src=%s", user_id, model, grow, image_url)

    comfyui_filename = await upload_image_url_to_comfyui(image_url)
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(flow)))

    def put(key, value):
        nm = node_map.get(key)
        if nm and nm["node"] in wf:
            wf[nm["node"]]["inputs"][nm["field"]] = value

    put("image", comfyui_filename)
    put("seed", actual_seed)
    put("grow", int(grow))
    if model not in _CUTOUT_MODELS:
        raise ValueError(
            f"unknown matting model {model!r} — available: "
            + ", ".join(sorted(_CUTOUT_MODELS))
        )
    put("model", _CUTOUT_MODELS[model])
    if prompt:
        put("prompt", prompt)
    if steps:
        put("steps", int(steps))

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=600, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]

    return {
        "subtype": "erase_result",
        "source_image": image_url,
        "flow": flow,
        "flow_name": flow_config.get("name"),
        "seed": actual_seed,
        "grow": grow,
        "assets": assets,
    }


async def facefix_image(
    image_url: str,
    *,
    prompt: str = "",
    denoise: float | None = None,
    seed: int | None = None,
    steps: int | None = None,
    user_id: str = "default",
) -> dict:
    """Re-render the faces in an image at higher detail, leaving the rest alone.

    A detector finds each face, and only those crops are sampled again — which is
    why small faces in a wide shot come out sharp without touching the
    composition. Deliberately its own flow rather than a switch inside the image
    flows: there the branch hangs off the upscale chain, so it silently does
    nothing whenever upscaling is off.

    ``denoise`` is the dial that matters. Low values refine, high values invent —
    past roughly 0.6 the face stops being the same person.
    """
    flow = "facefix"
    registry = load_registry()
    flow_config = registry["flows"][flow]
    node_map = flow_config.get("node_map", {})
    actual_seed = seed if seed is not None else random.randint(0, 2**31 - 1)
    _log.info("facefix user=%s src=%s", user_id, image_url)

    comfyui_filename = await upload_image_url_to_comfyui(image_url)
    wf = stamp_output_prefix(copy.deepcopy(load_workflow(flow)))

    def put(key, value):
        nm = node_map.get(key)
        if nm and nm["node"] in wf:
            wf[nm["node"]]["inputs"][nm["field"]] = value

    put("image", comfyui_filename)
    put("seed", actual_seed)
    if prompt:
        put("prompt", prompt)
    if denoise is not None:
        put("denoise", float(denoise))
    if steps:
        put("steps", int(steps))

    prompt_id = await queue_prompt(wf, user_id=user_id)
    history = await poll_completion(prompt_id, timeout=600, user_id=user_id)
    filenames = extract_filenames(history)
    assets = [_asset_for(f) for f in filenames]

    return {
        "subtype": "facefix_result",
        "source_image": image_url,
        "flow": flow,
        "flow_name": flow_config.get("name"),
        "seed": actual_seed,
        "assets": assets,
    }
