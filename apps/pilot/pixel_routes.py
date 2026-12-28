"""PUT and DELETE /pixel/{name} - the Save and Delete buttons of the pixel studio.

The studio is a static page behind a read-only nginx mount, so it cannot write;
Pilot has the folder mounted writable (docker-compose.yml, /pixel).
"""

import os

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

import pixel_store
from runtime import log

router = APIRouter()
PIXEL_DIR = os.environ.get("PILOT_PIXEL_DIR", "/pixel")


# No await inside, here and in the delete: two writes cannot interleave on the index.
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


# The file goes to pixel/.trash, so a slip can be undone by hand.
@router.delete("/pixel/{name}")
async def delete_animation(name: str):
    if not pixel_store.name_ok(name):
        return JSONResponse(status_code=400, content={"error": "name: lowercase letters, digits and dashes"})
    if not os.path.isfile(os.path.join(PIXEL_DIR, name + ".json")):
        return JSONResponse(status_code=404, content={"error": f"there is no {name}"})
    # the index would go on naming it: the part has to let go of it first (scripts/pixel-add.py --unuse)
    if pixel_store.plays_on(PIXEL_DIR, name):
        return JSONResponse(status_code=409, content={"error": f"{name} is built into the UI"})
    kept = pixel_store.remove(PIXEL_DIR, name)
    log.info(f"[pixel] deleted {name}, kept as {pixel_store.TRASH}/{kept}")
    return {"name": name, "trash": kept}
