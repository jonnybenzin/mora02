"""Content that lives in Baserow: social-media posts and their media
uploads, feedback reports, saved buckets. Three small domains with the same
shape - CRUD against one table each - kept together until one of them grows.

Split out of app.py in September 2026 (ADR-031).
"""

import json
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse

from config import settings
from mora02_core.db import (
    create_post, delete_bucket, list_buckets, save_bucket, update_post, write_feedback,
)
from runtime import _bh, _upload_too_large

router = APIRouter()

POST_MEDIA_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov"}

# ── Source material (the uploads store) ──────────────────────
# /uploads is the one store nothing in the system writes: material a human
# brings in (assets.py). Until now the only way in was a file copied onto the
# host. This door exists for the iPad: a sketch drawn in Procreate, dropped
# here over the VPN, picked up by `source.file store=uploads pick=latest`.
# Flat on purpose - pick=latest walks the whole store including subfolders,
# so a folder would not separate anything. Style references go to the style
# packs (/api/styles/upload), which have their own store.
UPLOADS_DIR = "/uploads"
SOURCE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}   # what ComfyUI's LoadImage reads
# What a command of the chat is handed besides images: the videos of a clip and its
# soundtrack. They go through the same door into the same store; the upload page's
# tiles and `pick=latest` keep looking at images only.
SOURCE_MEDIA_EXTENSIONS = {".mp4", ".mov", ".webm", ".mp3", ".wav", ".m4a", ".flac", ".ogg"}
SOURCE_URL_PREFIX = "/tool-assets/uploads"               # nginx-images serves the store here


@router.post("/upload/source")
async def upload_source(file: UploadFile = File(...)):
    """Drop one image, video or sound into the uploads store, named by time so the newest is the latest."""
    too_large = _upload_too_large(file)
    if too_large:
        return too_large
    original = file.filename or ""
    ext = os.path.splitext(original)[1].lower()
    if ext not in SOURCE_EXTENSIONS | SOURCE_MEDIA_EXTENSIONS:
        hint = " - export as PNG or JPEG first" if ext in (".heic", ".heif") else ""
        return JSONResponse(status_code=400, content={"success": False,
                            "error": f"Unsupported file type '{ext or 'none'}'{hint}"})
    if not os.path.isdir(UPLOADS_DIR):
        return JSONResponse(status_code=503, content={"success": False,
                            "error": "uploads store is not mounted in this container"})
    # the original name survives as a slug, the timestamp guarantees order and uniqueness
    stem = os.path.splitext(os.path.basename(original))[0]
    slug = "".join(c if c.isalnum() or c in "-_" else "-" for c in stem).strip("-")[:40] or "sketch"
    ts = datetime.now().strftime("%y%m%d-%H%M%S")
    filename = f"{ts}_{slug}{ext}"
    dest = os.path.join(UPLOADS_DIR, filename)
    try:
        content = await file.read()
        with open(dest, "wb") as f:
            f.write(content)
        # The container runs as root; hand the file to the host user so it can
        # be moved or deleted there (uid/gid 1000, like every other output).
        os.chmod(dest, 0o664)
        try:
            os.chown(dest, 1000, 1000)
        except OSError:
            pass
    except Exception as e:
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})
    return {"success": True, "filename": filename, "url": f"{SOURCE_URL_PREFIX}/{filename}",
            "bytes": len(content)}


@router.get("/upload/source/recent")
async def upload_source_recent(limit: int = 8):
    """The newest files in the uploads store, for the upload page's tiles."""
    if not os.path.isdir(UPLOADS_DIR):
        return {"files": [], "mounted": False}
    entries = []
    for name in os.listdir(UPLOADS_DIR):
        path = os.path.join(UPLOADS_DIR, name)
        if os.path.isfile(path) and os.path.splitext(name)[1].lower() in SOURCE_EXTENSIONS:
            st = os.stat(path)
            entries.append({"filename": name, "url": f"{SOURCE_URL_PREFIX}/{name}",
                            "bytes": st.st_size,
                            "modified": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()})
    entries.sort(key=lambda e: e["modified"], reverse=True)
    return {"files": entries[:max(1, min(limit, 50))], "mounted": True}


# ── Posts (sm_content) ───────────────────────────────────────


@router.post("/upload/post-media")
async def upload_post_media(file: UploadFile = File(...)):
    """Upload media file for social media posts."""
    from datetime import datetime
    too_large = _upload_too_large(file)
    if too_large:
        return too_large
    # /socialmedia is served by nginx-images from the same origin as the Pilot
    # UI, with directory listing on. An uploaded .html would run as the UI's
    # own script (review 5, A4) - only the media types a post can carry.
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in POST_MEDIA_EXTENSIONS:
        return JSONResponse(status_code=400, content={"success": False, "error": f"Unsupported media type '{ext}'"})
    try:
        # seconds plus a short random tail: two uploads in one minute must not
        # overwrite each other (review 5, C4)
        ts = datetime.now().strftime("%y%m%d%H%M%S")
        filename = f"{ts}_{uuid.uuid4().hex[:6]}_post{ext}"
        dest = f"/socialmedia/{filename}"
        content = await file.read()
        with open(dest, "wb") as f:
            f.write(content)
        return {"success": True, "filename": filename, "path": dest}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/posts/list")
async def list_posts():
    """Return posts from Baserow for the post picker."""
    import httpx as _httpx
    posts = []
    page = 1
    async with _httpx.AsyncClient(timeout=10.0) as client:
        while True:
            resp = await client.get(
                f"{settings.baserow_url}/api/database/rows/table/557/?user_field_names=true&size=50&page={page}",
                headers=_bh())
            if resp.status_code != 200:
                break
            data = resp.json()
            for r in data.get("results", []):
                status_val = r.get("status")
                if isinstance(status_val, dict):
                    status_val = status_val.get("value", "")
                posts.append({
                    "id": r["id"],
                    "title": r.get("title") or "",
                    "caption": (r.get("caption_master") or "")[:100],
                    "status": status_val or "",
                })
            if not data.get("next"):
                break
            page += 1
    return {"posts": posts}


@router.get("/posts")
async def get_posts():
    return {"results": (await list_posts()).get("posts", []), "next": None}


@router.post("/posts")
async def create_post_endpoint(request: Request):
    body = await request.json()
    row = await create_post(body)
    if not row:
        return JSONResponse(status_code=500, content={"error": "Failed to create post"})
    return row


@router.patch("/posts/{post_id}")
async def update_post_endpoint(post_id: int, request: Request):
    body = await request.json()
    row = await update_post(post_id, body)
    if not row:
        return JSONResponse(status_code=500, content={"error": "Failed to update post"})
    return row


# ── Feedback / Bug Reporting ─────────────────────────────────

@router.post("/feedback")
async def submit_feedback(request: Request):
    """Save a feedback/bug report to Baserow."""
    body = await request.json()
    description = (body.get("description") or "").strip()
    if not description:
        return JSONResponse(status_code=400, content={"error": "Description is required"})

    fb_type = body.get("type", "bug")
    severity = body.get("severity", "medium")
    page = body.get("page", "")
    now = datetime.now(timezone.utc).isoformat()

    row_data = {
        "Name": f"[{fb_type.upper()}] {page or 'general'} — {now[:16]}",
        "Type": fb_type,
        "Severity": severity,
        "Description": description,
        "Page": page,
        "Session_ID": body.get("session_id", ""),
        "Model": body.get("model", ""),
        "Status": "new",
        "created_at": now,
    }

    # Screenshot: stored as base64 data URL or external URL
    screenshot = body.get("screenshot")
    if screenshot:
        row_data["Screenshot"] = screenshot

    result = await write_feedback(row_data)
    if result:
        return JSONResponse(content={"success": True, "id": result.get("id")})
    return JSONResponse(status_code=500, content={"success": False, "error": "Failed to save feedback"})


# ── Bucket Persistence ───────────────────────────────────────

@router.post("/bucket/save")
async def bucket_save(request: Request):
    """Save the current bucket with a name."""
    body = await request.json()
    name = (body.get("name") or "").strip()
    items = body.get("items", [])
    if not name:
        return JSONResponse(status_code=400, content={"error": "Name is required"})
    if not items:
        return JSONResponse(status_code=400, content={"error": "Bucket is empty"})
    result = await save_bucket(name, items)
    if result:
        return JSONResponse(content={"success": True, "id": result.get("id")})
    return JSONResponse(status_code=500, content={"success": False, "error": "Failed to save bucket"})


@router.get("/bucket/list")
async def bucket_list():
    """List all saved buckets."""
    buckets = await list_buckets()
    return {"buckets": [
        {"id": b["id"], "name": b.get("Name", ""), "item_count": b.get("item_count", 0),
         "created_at": b.get("created_at", "")}
        for b in buckets
    ]}


@router.get("/bucket/{row_id}")
async def bucket_get(row_id: int):
    """Get a single bucket with its items."""
    import httpx as _httpx
    async with _httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{settings.baserow_url}/api/database/rows/table/{settings.baserow_table_buckets}/{row_id}/?user_field_names=true",
            headers=_bh())
        if resp.status_code == 200:
            row = resp.json()
            items = []
            try:
                items = json.loads(row.get("Items", "[]"))
            except (json.JSONDecodeError, TypeError):
                pass
            return {"id": row["id"], "name": row.get("Name", ""), "items": items,
                    "item_count": row.get("item_count", 0), "created_at": row.get("created_at", "")}
    return JSONResponse(status_code=404, content={"error": "Bucket not found"})


@router.delete("/bucket/{row_id}")
async def bucket_delete(row_id: int):
    """Delete a saved bucket."""
    ok = await delete_bucket(row_id)
    if ok:
        return JSONResponse(content={"success": True})
    return JSONResponse(status_code=500, content={"success": False, "error": "Delete failed"})
