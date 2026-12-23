"""GET /assets/titles, PUT /assets/title - the titles beside the machine's file names."""

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

import title_store
from runtime import log

router = APIRouter()


@router.get("/assets/titles")
def titles():
    try:
        return {"titles": title_store.all_titles()}
    except (OSError, ValueError) as e:
        log.warning(f"[titles] not readable: {e}")
        return JSONResponse(status_code=500, content={"error": "the titles could not be read"})


@router.put("/assets/title")
def set_title(data: dict = Body(...)):
    path, title = data.get("path"), data.get("title")
    if not title_store.path_ok(path):
        return JSONResponse(status_code=400, content={"error": "path: not a place assets are served from"})
    if title is not None and not isinstance(title, str):
        return JSONResponse(status_code=400, content={"error": "title: a text"})
    try:
        return {"path": path, "title": title_store.put(path, title or "")}
    except (OSError, ValueError) as e:
        log.warning(f"[titles] not written: {e}")
        return JSONResponse(status_code=500, content={"error": "the title could not be written"})
