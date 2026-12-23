"""What Pilot forwards or reaches into on the UI's behalf: the catch-all
passthrough to script-runner (the one service the browser cannot reach)
and the deletion of generated assets from the shared output mounts.

Split out of app.py in September 2026 (ADR-031).
"""

import os
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

import title_store

router = APIRouter()


# ── File deletion ────────────────────────────────────────────────
FILE_PATH_MAP = {
    "/comfyui/wip/": "/output/comfyui-wip/",
    "/tool-assets/gifer/": "/output/gifer/",
    "/tool-assets/clipper/": "/output/clipper/",
    "/tool-assets/typer/": "/output/typer/",
    "/tool-assets/tts/": "/output/tts/",
    "/tool-assets/uploads/": "/uploads/",
}

@router.delete("/api/files/delete")
async def delete_file(request: Request):
    """Delete a generated asset from the filesystem."""
    body = await request.json()
    url = body.get("url", "")

    # Extract path portion from the full URL (strip http://host:port)
    from urllib.parse import urlparse
    parsed = urlparse(url)
    url_path = parsed.path  # e.g. /comfyui/wip/image.png

    # Map URL path to container filesystem path
    local_path = None
    for prefix, mount in FILE_PATH_MAP.items():
        if url_path.startswith(prefix):
            relative = url_path[len(prefix):]
            local_path = os.path.join(mount, relative)
            break

    if not local_path:
        return JSONResponse(status_code=400, content={"success": False, "error": "Unknown file location"})

    # Resolve and validate against path traversal
    resolved = Path(local_path).resolve()
    allowed = [Path(m).resolve() for m in FILE_PATH_MAP.values()]
    # is_relative_to, not a string prefix: "/output/gifer-backup" starts with
    # "/output/gifer" as text but is not inside it (review 5, A2)
    if not any(resolved == a or resolved.is_relative_to(a) for a in allowed):
        return JSONResponse(status_code=403, content={"success": False, "error": "Access denied"})

    if not resolved.exists():
        return JSONResponse(status_code=404, content={"success": False, "error": "File not found"})
    # This route deletes one generated asset. A directory here means the url
    # named a mount root ("/comfyui/wip/") - refusing is the only safe answer.
    if resolved.is_dir():
        return JSONResponse(status_code=400, content={"success": False, "error": "Not a file"})

    try:
        resolved.unlink()
        try:   # its title goes with it; the file is gone either way
            title_store.put(url_path, "")
        except (OSError, ValueError):
            pass
        return JSONResponse(content={"success": True})
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})


# script-runner passthrough
#
# script-runner publishes its port on 127.0.0.1 only, while the UI runs in a
# browser somewhere on the LAN — so the browser cannot call it directly. Pilot
# is the one service exposed to the network, so it forwards. Catch-all by
# design: a path allowlist would silently break every endpoint added later.
#
# This carries no authentication, because neither service has any today. It
# buys one front door instead of two, and gives auth a single place to land
# when it gets built. It is not itself a security boundary.
SCRIPT_RUNNER_URL = os.environ.get("SCRIPT_RUNNER_URL", "http://script-runner:8096")


@router.api_route("/sr/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def script_runner_proxy(path: str, request: Request):
    """Forward /sr/<path> to script-runner verbatim (method, query, body)."""
    import httpx as _httpx

    body = await request.body()
    # Only content negotiation is relayed. Host and hop-by-hop headers would
    # confuse the upstream; auth headers do not exist on either side.
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() in ("content-type", "accept", "accept-language")
    }
    # Media steps run for minutes — only the connect phase should fail fast.
    timeout = _httpx.Timeout(connect=5.0, read=900.0, write=120.0, pool=5.0)
    try:
        async with _httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(
                request.method,
                f"{SCRIPT_RUNNER_URL}/{path}",
                params=request.url.query or None,
                content=body or None,
                headers=headers,
            )
    except _httpx.RequestError as e:
        return JSONResponse(
            {"detail": f"script-runner unreachable: {e!r}"}, status_code=502
        )
    # content-disposition survives, so an archive download keeps its file name (review 5, C8)
    passthrough = {k: v for k, v in resp.headers.items()
                   if k.lower() in ("content-disposition", "cache-control")}
    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type"),
        headers=passthrough,
    )
