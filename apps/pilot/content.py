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
