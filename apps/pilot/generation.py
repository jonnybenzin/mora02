"""Generation jobs the UI polls: video (ComfyUI, SSE-less queue/poll pair),
music (ACE-Step via ComfyUI) and the two ComfyUI upload proxies that feed
them reference images and audio. The graphs are built in
mora02_core.comfyui; this module is their HTTP door.

Split out of app.py in September 2026 (ADR-031).
"""

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse

from runtime import _upload_too_large

router = APIRouter()


# ── ComfyUI uploads ──────────────────────────────────────────


@router.post("/upload/comfyui")
async def upload_to_comfyui(image: UploadFile = File(...)):
    """Proxy image upload to ComfyUI (avoids CORS issues from browser)."""
    import httpx
    too_large = _upload_too_large(image)
    if too_large:
        return too_large
    try:
        content = await image.read()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "http://comfyui:8188/upload/image",
                files={"image": (image.filename, content, image.content_type)},
                data={"overwrite": "true"},
            )
            if resp.status_code == 200:
                return resp.json()
            return JSONResponse(status_code=resp.status_code,
                                content={"error": f"ComfyUI upload failed: {resp.text[:200]}"})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/upload/comfyui-audio")
async def upload_audio_to_comfyui(file: UploadFile = File(...)):
    """Proxy audio upload to ComfyUI input directory for reference audio."""
    import httpx
    COMFYUI_URL = "http://comfyui:8188"
    too_large = _upload_too_large(file)
    if too_large:
        return too_large
    try:
        content = await file.read()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{COMFYUI_URL}/upload/image",
                files={"image": (file.filename, content, file.content_type or "audio/mpeg")},
                data={"overwrite": "true"},
            )
            if resp.status_code == 200:
                return resp.json()
            return JSONResponse(status_code=resp.status_code,
                                content={"error": f"ComfyUI upload failed: {resp.text[:200]}"})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# ── Video (queue + poll) ─────────────────────────────────────


@router.post("/vid/generate")
async def vid_generate(request: Request):
    """Queue a video generation job, return prompt_id immediately."""
    # queue_prompt & co. left comfyui_client with the Phase-1 migration
    # (2026-05-20); this route has answered 500 ever since (review 5 probe)
    from comfyui_client import parse_vid_command
    from mora02_core.comfyui import queue_prompt, resolve_flow, get_flow_info
    from mora02_core.comfyui.builders import build_video_workflow
    import random
    try:
        body = await request.json()
        command = body.get("command", "")
        parsed = parse_vid_command(command)
        if not parsed["prompt"]:
            return JSONResponse(status_code=400, content={"error": "No prompt provided"})

        flow = resolve_flow(parsed["flow"])
        flow_info = get_flow_info(flow)
        actual_seed = parsed.get("seed") or random.randint(0, 2**32 - 1)

        workflow = build_video_workflow(
            parsed["prompt"], flow=flow, seed=actual_seed,
            format=parsed.get("format"), steps=parsed.get("steps"),
            length=parsed.get("length"), fps=parsed.get("fps"),
            start_image=parsed.get("start_image"), end_image=parsed.get("end_image"),
        )
        prompt_id = await queue_prompt(workflow)

        return JSONResponse(content={
            "prompt_id": prompt_id,
            "seed": actual_seed,
            "flow": flow,
            "flow_name": flow_info["name"],
            "prompt": parsed["prompt"],
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/vid/status/{prompt_id}")
async def vid_status(prompt_id: str):
    """Simple poll endpoint: check if a ComfyUI job is done."""
    import httpx
    COMFYUI_URL = "http://comfyui:8188"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{COMFYUI_URL}/history/{prompt_id}")
            if r.status_code == 200:
                data = r.json()
                if prompt_id in data:
                    from mora02_core.comfyui import extract_video_filenames
                    fnames = extract_video_filenames(data[prompt_id])
                    if fnames:
                        return {"status": "done", "video_url": f"/comfyui/wip/{fnames[0]}", "filename": fnames[0].split("/")[-1]}
                    status = data[prompt_id].get("status", {})
                    if status.get("status_str") == "error":
                        msgs = status.get("messages", [])
                        err = msgs[-1][-1].get("exception_message", "Error") if msgs else "Error"
                        return {"status": "error", "message": err}
                    return {"status": "error", "message": "No video output"}
            return {"status": "working"}
    except Exception as e:
        # ComfyUI unreachable or a malformed answer polled as "working" forever (review 5, B8)
        return {"status": "error", "message": f"status check failed: {e}"}


# ── Music, ACE-Step 1.5 (queue + poll) ───────────────────────


@router.post("/music/generate")
async def music_generate(request: Request):
    """Queue a music generation job via ComfyUI ACE-Step 1.5, return prompt_id."""
    from mora02_core.comfyui import queue_prompt
    from mora02_core.comfyui.builders import build_music_workflow
    import random

    try:
        body = await request.json()
        tags = body.get("tags", "")
        lyrics = body.get("lyrics", "")
        try:
            duration = int(body.get("duration", 30))
            steps = int(body.get("steps", 8))
            bpm = int(body.get("bpm", 120))
        except (TypeError, ValueError):
            return JSONResponse(status_code=400, content={"error": "duration, steps and bpm must be integers"})
        seed = body.get("seed", -1)
        key = body.get("key", "C major")
        time_sig = body.get("time_signature", "4")
        language = body.get("language", "en")
        ref_audio_filename = body.get("ref_audio_filename", None)

        if not tags and not lyrics:
            return JSONResponse(status_code=400, content={"error": "Provide tags or lyrics"})

        # The ACE-Step graph lives in the library (workflows/ace_music.json +
        # build_music_workflow); a second copy lived here for months and had
        # to be changed twice for every node change (review 5, breadth).
        actual_seed = int(seed) if seed not in (None, -1, "-1") else random.randint(0, 2**31 - 1)
        workflow = build_music_workflow(
            tags, lyrics=lyrics, seed=actual_seed, duration=duration, steps=steps,
            bpm=bpm, key=key, time_signature=time_sig, language=language,
            ref_audio=ref_audio_filename or None,
        )
        prompt_id = await queue_prompt(workflow)

        return JSONResponse(content={
            "prompt_id": prompt_id,
            "seed": actual_seed,
            "tags": tags,
            "duration": duration,
            "bpm": bpm,
            "mode": "reference" if ref_audio_filename else "text2music",
        })
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/music/status/{prompt_id}")
async def music_status(prompt_id: str):
    """Poll endpoint: check if a music generation job is done."""
    import httpx
    from mora02_core.comfyui.client import extract_audio_filenames
    COMFYUI_URL = "http://comfyui:8188"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{COMFYUI_URL}/history/{prompt_id}")
            if r.status_code == 200:
                data = r.json()
                if prompt_id in data:
                    for path in extract_audio_filenames(data[prompt_id]):
                        return {"status": "done", "audio_url": f"/comfyui/wip/{path}",
                                "filename": path.rsplit("/", 1)[-1]}
                    status_info = data[prompt_id].get("status", {})
                    if status_info.get("status_str") == "error":
                        msgs = status_info.get("messages", [])
                        err = msgs[-1][-1].get("exception_message", "Error") if msgs else "Error"
                        return {"status": "error", "message": err}
                    return {"status": "error", "message": "No audio output found"}
            return {"status": "working"}
    except Exception as e:
        # ComfyUI unreachable or a malformed answer polled as "working" forever (review 5, B8)
        return {"status": "error", "message": f"status check failed: {e}"}
