"""Style packs: reference-image folders under the styles base path, listed,
scanned, uploaded and registered in Baserow.

Split out of app.py in September 2026 (ADR-031).
"""

from pathlib import Path
from typing import List

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse

from comfyui_client import IMAGE_EXTENSIONS
from config import settings
from mora02_core._common import segment_problem
from mora02_core.db import delete_style_pack, list_style_packs, save_style_pack
from runtime import _upload_too_large

router = APIRouter()


def _scan_image_folder(folder_path: str) -> dict:
    """Scan a folder for image files and return count + first images."""
    p = Path(folder_path)
    if not p.is_dir():
        return {"exists": False, "count": 0, "images": []}
    images = sorted(
        f for f in p.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    )
    return {
        "exists": True,
        "count": len(images),
        "images": [f.name for f in images[:12]],
    }


@router.get("/api/styles")
async def styles_list():
    """List all style packs."""
    packs = await list_style_packs()
    return JSONResponse(content={"results": packs})


@router.post("/api/styles")
async def styles_create(request: Request):
    """Create a new style pack from folder path or upload."""
    body = await request.json()
    name = body.get("name", "").strip()
    if not name:
        return JSONResponse(status_code=400, content={"error": "Name is required"})

    source_type = body.get("source_type", "folder")
    source_path = body.get("source_path", "")
    style_weight = body.get("style_weight", 0.7)
    image_count = 0

    if source_type == "folder":
        # Resolve path: accept relative (to styles_base_path) or absolute
        if not source_path.startswith("/"):
            source_path = f"{settings.styles_base_path}/{source_path}"
        scan = _scan_image_folder(source_path)
        if not scan["exists"]:
            return JSONResponse(status_code=400, content={"error": f"Folder not found: {source_path}"})
        image_count = scan["count"]
        if image_count == 0:
            return JSONResponse(status_code=400, content={"error": "No images found in folder"})

    row = await save_style_pack({
        "name": name,
        "source_type": source_type,
        "source_path": source_path,
        "image_count": image_count,
        "style_weight": style_weight,
    })
    if row:
        return JSONResponse(content=row)
    return JSONResponse(status_code=500, content={"error": "Failed to save style pack"})


@router.get("/api/styles/scan-folder")
async def styles_scan_folder(path: str = ""):
    """Scan a folder for images. Accepts relative (to styles base) or absolute paths."""
    if not path:
        return JSONResponse(status_code=400, content={"error": "path parameter required"})
    if not path.startswith("/"):
        path = f"{settings.styles_base_path}/{path}"
    scan = _scan_image_folder(path)
    return JSONResponse(content=scan)


@router.delete("/api/styles/{row_id}")
async def styles_delete(row_id: int):
    """Delete a style pack."""
    ok = await delete_style_pack(row_id)
    if ok:
        return JSONResponse(content={"success": True})
    return JSONResponse(status_code=500, content={"success": False, "error": "Delete failed"})


@router.post("/api/styles/upload")
async def styles_upload(name: str, files: List[UploadFile] = File(...)):
    """Upload images to create a new style pack.

    Creates folder /data/styles/{name}/, saves all uploaded images,
    then creates a Baserow entry.
    """
    name = name.strip()
    if not name:
        return JSONResponse(status_code=400, content={"error": "Name is required"})

    # Sanitize folder name
    safe_name = "".join(c for c in name if c.isalnum() or c in "-_ ").strip().replace(" ", "_")
    if not safe_name:
        return JSONResponse(status_code=400, content={"error": "Invalid name"})

    target_dir = Path(settings.styles_base_path) / safe_name

    saved = 0
    for f in files:
        if not f.filename:
            continue
        ext = Path(f.filename).suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            continue
        # the part's file name becomes a path: "../x.png" or "/socialmedia/x.png"
        # would leave the pack directory (review 5, A3) - one segment or nothing
        problem = segment_problem(f.filename)
        if problem:
            return JSONResponse(status_code=400, content={"error": f"file name {problem}"})
        too_large = _upload_too_large(f)
        if too_large:
            return too_large
        target_dir.mkdir(parents=True, exist_ok=True)   # only once a file passed every check
        dest = target_dir / f.filename
        content = await f.read()
        dest.write_bytes(content)
        saved += 1

    if saved == 0:
        return JSONResponse(status_code=400, content={"error": "No valid images uploaded"})

    source_path = str(target_dir)
    row = await save_style_pack({
        "name": name,
        "source_type": "upload",
        "source_path": source_path,
        "image_count": saved,
        "style_weight": 0.7,
    })
    if row:
        return JSONResponse(content=row)
    return JSONResponse(status_code=500, content={"error": "Files saved but Baserow entry failed"})


@router.get("/api/styles/list-folders")
async def styles_list_folders():
    """List available subdirectories under the styles base path."""
    base = Path(settings.styles_base_path)
    if not base.is_dir():
        return JSONResponse(content={"folders": [], "base_path": settings.styles_base_path})
    folders = []
    for d in sorted(base.iterdir()):
        if d.is_dir():
            scan = _scan_image_folder(str(d))
            folders.append({"name": d.name, "path": str(d), "image_count": scan["count"]})
    return JSONResponse(content={"folders": folders, "base_path": settings.styles_base_path})
