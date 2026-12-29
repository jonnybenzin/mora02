"""GET and PUT /motion - the Save button of the motion studio.

One JSON file with everything set in the studio that differs from today's UI. It is
a work sheet: nothing in the UI reads it. The values reach the UI through the tokens in
Penpot and the compiler. The file lies on the pilot's durable folder, like the titles.
"""

import json
import os
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from runtime import log

router = APIRouter()
LARGEST = 1_000_000  # characters; the studio's sheet is a few thousand
_PATH = Path(os.environ.get("PILOT_MOTION_PATH", "/chathistory/motion-studio.json"))
_lock = Lock()


@router.get("/motion")
async def load_motion():
    with _lock:
        try:
            return json.loads(_PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}


@router.put("/motion")
async def save_motion(data: dict = Body(...)):
    if not isinstance(data.get("over"), dict) or not isinstance(data.get("own"), dict):
        return JSONResponse(status_code=400, content={"error": "needs the objects over and own"})
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if len(text) > LARGEST:
        return JSONResponse(status_code=413, content={"error": "too large for a motion sheet"})
    with _lock:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        aside = _PATH.with_suffix(".tmp")  # never a half-written file
        aside.write_text(text, encoding="utf-8")
        aside.replace(_PATH)
    log.info(f"[motion] saved, {len(text)} characters")
    return {"saved": True}
