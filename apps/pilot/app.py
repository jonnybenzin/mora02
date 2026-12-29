"""Pilot Bot - the entry point.

The FastAPI app, the shared-token middleware, CORS, the boot-time checks in
the lifespan, and the two routes that belong to the service as a whole
(/health, /models). Everything else is a router this module includes:

    sessions.py         /session/*  - create, model switch, settings, end
    chat.py             /chat/{sid} - the classifier and every backend branch
    content.py          posts, feedback, buckets (CRUD against Baserow)
    styles.py           /api/styles* - style packs
    generation.py       /vid/*, /music/*, ComfyUI uploads
    costs.py            /costs/monthly for the pages that show costs
    pipeline_routes.py  /pipeline/run, /inbox* - the HITL inbox
    pixel_routes.py     PUT, DELETE /pixel/{name} - the pixel studio's Save and Delete
    motion_routes.py    GET, PUT /motion - the motion studio's Save
    proxy.py            /sr/{path} passthrough, /api/files/delete
    runtime.py          logger, boot drift checks, upload ceiling

Process state (session store, session settings) is owned by
session_manager.py. Same shape as script-runner's main.py (ADR-031); the
file keeps its name because `uvicorn app:app` is what Dockerfile and
compose start.
"""

import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agent_turns import router as agent_router
from asset_routes import router as asset_router
from chat import router as chat_router
from config import MODELS, settings
from content import router as content_router
from costs import router as costs_router
from generation import router as generation_router
from motion_routes import router as motion_router
from pipeline_routes import router as pipeline_router
from pixel_routes import router as pixel_router
from proxy import router as proxy_router
from runtime import _check_profile_label_drift, log
from sessions import router as sessions_router
from styles import router as styles_router


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # The checks write reminders into Baserow; a 400 from there (a missing
    # field, a rotated token) must not stop Pilot from serving chat
    # (review 5, B7). Reads inside them were guarded, the writes were not.
    for check in (_check_profile_label_drift,):
        try:
            await check()
        except Exception as e:
            log.warning(f"[boot] {check.__name__} failed, continuing: {e}")
    yield


app = FastAPI(title="Pilot Bot", version="0.1.0", lifespan=_lifespan)


# ── Auth stage 1: one shared token ──────────────────────────────
# Pilot is the single front door to the stack (it proxies /sr/* to the
# script-runner, which holds the Docker socket). Until today anyone on the
# LAN could start pipelines, publish posts or spend Claude credits through
# it. Stage 1 is deliberately small: one token from docker/.env, sent as
# a bearer header by the UI (stored once in localStorage) and by the
# script-runner for its callbacks. No users, no login form - that is
# stage 3, the multi-user step. /health stays open for the compose
# healthcheck; CORS preflights carry no token by design.
PILOT_TOKEN = os.environ.get("MORA02_PILOT_TOKEN", "").strip()
AUTH_EXEMPT_PATHS = {"/health"}


def _token_from(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-pilot-token", "").strip()


@app.middleware("http")
async def _require_token(request: Request, call_next):
    if request.method == "OPTIONS" or request.url.path in AUTH_EXEMPT_PATHS:
        return await call_next(request)
    if not PILOT_TOKEN:
        # fail closed: an unset token must not mean an open door
        return JSONResponse(status_code=503, content={"error": "MORA02_PILOT_TOKEN is not set on the server"})
    if not secrets.compare_digest(_token_from(request), PILOT_TOKEN):
        return JSONResponse(status_code=401, content={"error": "unauthorized"},
                            headers={"WWW-Authenticate": "Bearer"})
    return await call_next(request)


# A wildcard here would let any web page in the user's browser call every
# route below (review 5, A1). Since auth stage 1 the token is the boundary -
# another origin never holds it - so CORS only has to admit the UI wherever
# it is loaded from: mora02.local in the LAN, the LAN IP through the VPN
# tunnel (mDNS does not cross it), localhost at the desk. Any host, but only
# plain http on the two ports the UI is served from.
ALLOWED_ORIGINS = [
    "http://mora02.local:8092", "http://mora02.local:8098",
    "http://localhost:8092", "http://localhost:8098",
    "http://127.0.0.1:8092", "http://127.0.0.1:8098",
]
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                   allow_origin_regex=r"^http://[A-Za-z0-9.\-]+:(8092|8098)$",
                   allow_methods=["*"], allow_headers=["*"])


# Route registration order is match order; only /bucket/list against
# /bucket/{row_id} depends on it, and both sit in content.py in that order.
for _r in (sessions_router, agent_router, chat_router, content_router, styles_router,
           generation_router, costs_router, pipeline_router, pixel_router, asset_router,
           motion_router, proxy_router):
    app.include_router(_r)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "pilot", "port": settings.port}


@app.get("/models")
async def list_models():
    # Ordered list. Iteration order = UI dropdown order.
    return [
        {
            "key": k,
            "name": m["name"],
            "label": m["label"],
            "color": m["color"],
            "tier": m["tier"],
            "icon": m["icon"],
            "supports_vision": m["supports_vision"],
            "cost_input_per_1m": m["cost_input_per_1m"],
            "cost_output_per_1m": m["cost_output_per_1m"],
        }
        for k, m in MODELS.items()
    ]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.host, port=settings.port)
