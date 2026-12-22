"""PUT /pixel/{name} - the SAVE button of the pixel lab.

The lab is a static page behind a read-only nginx mount, so it cannot write;
Pilot has the folder mounted writable (docker-compose.yml, /pixel).
"""

import os

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

import pixel_store
from runtime import log

router = APIRouter()
PIXEL_DIR = os.environ.get("PILOT_PIXEL_DIR", "/pixel")


# No await inside: two saves cannot interleave on the index.
@router.put("/pixel/{name}")
async def save_animation(name: str, data: dict = Body(...)):
    if not pixel_store.name_ok(name):
        return JSONResponse(status_code=400, content={"error": "name: lowercase letters, digits and dashes"})
    wrong = pixel_store.check(data)
    if wrong:
        return JSONResponse(status_code=400, content={"error": "; ".join(wrong)})
    if not os.path.isdir(PIXEL_DIR):
        return JSONResponse(status_code=503, content={"error": f"{PIXEL_DIR} is not mounted into the pilot container"})
    replaced = pixel_store.put(PIXEL_DIR, name, data)
    log.info(f"[pixel] {'replaced' if replaced else 'added'} {name}")
    return {"name": name, "replaced": replaced}
