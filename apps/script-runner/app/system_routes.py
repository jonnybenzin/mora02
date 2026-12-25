"""The state of the machine, for the dashboard.

    GET /system/gpu       load, memory and processes of the card, by container name
    GET /system/services  the services people open, plus every container that is down

The card is read by blender-worker (the service that has it); container names come
from the docker socket this service holds.
"""

import json
import os

import httpx
from fastapi import APIRouter, HTTPException

from mora02_core._common import get_logger
from runtime import _docker_cli

log = get_logger("script_runner.system")
router = APIRouter()
BLENDER_WORKER_URL = os.environ.get("BLENDER_WORKER_URL", "http://blender-worker:8097")

# The services that always have a card: container, label, port. Every other
# container appears only when it is down.
SERVICES = [
    ("llama-server", "llama", 8080),
    ("pilot", "Pilot Bot", 8098),
    ("baserow", "Baserow", 8085),
    ("script-runner", "Script Runner", 8096),
    ("searxng", "SearXNG", 8094),
    ("comfyui", "ComfyUI", 8188),
    ("penpot-frontend", "Penpot", 8101),
    ("excalidraw", "Excalidraw", 8102),
    ("nginx-images", "nginx", 8092),
]


async def _containers() -> list[dict]:
    """`docker inspect` of every container compose made, running or not."""
    ids = await _docker_cli("docker", "ps", "-aq", "--no-trunc",
                            "--filter", "label=com.docker.compose.service", timeout=10)
    if ids.returncode != 0:
        raise RuntimeError(ids.stderr.strip()[:300] or "docker ps failed")
    if not ids.stdout.split():
        return []
    # A container removed between the two calls makes inspect return 1 and still
    # print the others, so the output decides, not the exit code.
    found = await _docker_cli("docker", "inspect", *ids.stdout.split(), timeout=15)
    try:
        listed = json.loads(found.stdout)
    except ValueError:
        raise RuntimeError(found.stderr.strip()[:300] or "docker inspect failed")
    return [c for c in listed
            if (c["Config"].get("Labels") or {}).get("com.docker.compose.oneoff") != "True"]


def _state(container: dict) -> tuple[str, str]:
    """(ok | starting | down, the reason in words)."""
    s = container["State"]
    if s["Status"] != "running":
        code = f" (exit code {s['ExitCode']})" if s["Status"] == "exited" else ""
        return "down", s["Status"] + code
    health = (s.get("Health") or {}).get("Status")
    if health == "unhealthy":
        return "down", "unhealthy"
    return ("starting", "starting") if health == "starting" else ("ok", "running")


def _on_demand(container: dict) -> bool:
    """Started by hand when needed (chatterbox): stopped is its normal state."""
    return container["HostConfig"]["RestartPolicy"]["Name"] in ("", "no")


def _services(containers: list[dict]) -> list[dict]:
    by_name = {c["Name"].lstrip("/"): c for c in containers}
    out = []
    for name, label, port in SERVICES:
        c = by_name.pop(name, None)
        state, detail = _state(c) if c else ("down", "no container")
        out.append({"container": name, "label": label, "port": port, "state": state, "detail": detail})
    for name, c in sorted(by_name.items()):
        state, detail = _state(c)
        if state == "down" and not (_on_demand(c) and c["State"]["Status"] != "running"):
            out.append({"container": name, "label": name, "port": None, "state": state, "detail": detail})
    return out


def _process_name(process: dict, names: dict) -> str:
    cid = process.get("container_id")
    if cid:
        return names.get(cid, cid[:12])
    command = (process.get("command") or "").split()
    return command[0].rsplit("/", 1)[-1] if command else "unknown"


@router.get("/system/services")
async def system_services():
    try:
        return {"services": _services(await _containers())}
    except Exception as e:  # noqa: BLE001 - socket away, timeout: said, not a bare 500
        log.warning("containers not read: %s", e)
        raise HTTPException(status_code=502, detail=f"containers not read: {e}")


@router.get("/system/gpu")
async def system_gpu():
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{BLENDER_WORKER_URL}/gpu")
        r.raise_for_status()
        state = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(status_code=502, detail=f"GPU not read: {type(e).__name__}: {e}")
    names = {}
    if state.get("processes"):
        try:
            names = {c["Id"]: c["Name"].lstrip("/") for c in await _containers()}
        except Exception as e:  # noqa: BLE001 - the numbers are worth showing without names
            log.warning("GPU processes without container names: %s", e)
        for p in state["processes"]:
            p["name"] = _process_name(p, names)
    return state
