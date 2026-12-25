"""Workflow registry: maps logical flow names → JSON workflow files.

Source-of-truth is the JSON registry at COMFYUI_WORKFLOWS_DIR/_registry.json.
Individual workflow files (concept.json, flux.json, etc.) live alongside it.
The workflow JSONs ship with the library itself under comfyui/workflows/
(see pyproject.toml package-data). Setting the COMFYUI_WORKFLOWS_DIR env
variable still lets a consumer point at a different directory if needed.
"""

import json

from mora02_core import costs
from mora02_core._common import get_logger
from mora02_core.comfyui._config import COMFYUI_WORKFLOWS_DIR

_log = get_logger("mora02_core.comfyui.registry")

_registry_cache: dict | None = None
_workflow_cache: dict[str, dict] = {}


def load_registry(force: bool = False) -> dict:
    global _registry_cache
    if _registry_cache is not None and not force:
        return _registry_cache
    reg_path = COMFYUI_WORKFLOWS_DIR / "_registry.json"
    if not reg_path.exists():
        raise FileNotFoundError(f"Registry not found: {reg_path}")
    with open(reg_path) as f:
        _registry_cache = json.load(f)
    _log.info("loaded registry from %s (%d flows)", reg_path, len(_registry_cache.get("flows", {})))
    return _registry_cache


def load_workflow(flow_key: str) -> dict:
    if flow_key in _workflow_cache:
        return _workflow_cache[flow_key]
    registry = load_registry()
    flow_config = registry["flows"].get(flow_key)
    if not flow_config:
        raise ValueError(f"Unknown flow: {flow_key}")
    wf_path = COMFYUI_WORKFLOWS_DIR / flow_config["file"]
    if not wf_path.exists():
        raise FileNotFoundError(f"Workflow not found: {wf_path}")
    with open(wf_path) as f:
        wf = json.load(f)
    _workflow_cache[flow_key] = wf
    return wf


def resolve_flow(name: str) -> str:
    """Map a user-facing flow name or alias to the canonical registry key."""
    name = name.lower().strip()
    registry = load_registry()
    flows = registry["flows"]
    if name in flows:
        return name
    for key, config in flows.items():
        if name in config.get("aliases", []):
            return key
    return registry.get("default_flow", "photo")


def get_flow_info(flow: str) -> dict:
    flow = resolve_flow(flow)
    registry = load_registry()
    config = registry["flows"][flow]
    return {
        "flow": flow,
        "name": config["name"],
        "max_batch": config.get("max_batch", 4),
        "needs_vram": config.get("needs_vram", False),
    }


def list_flows() -> list[dict]:
    registry = load_registry()
    return [
        {
            "flow": k,
            "name": v["name"],
            "max_batch": v.get("max_batch", 4),
            "needs_vram": v.get("needs_vram", False),
            "aliases": v.get("aliases", []),
        }
        for k, v in registry["flows"].items()
    ]


def reload_flows() -> None:
    global _registry_cache, _workflow_cache
    _registry_cache = None
    _workflow_cache = {}
    load_registry(force=True)


def book_images(flow_config: dict, workflow: dict, count: int) -> dict | None:
    """Book the pictures a paid flow made; None for a flow that runs on this machine.

    Which model and which size were asked for is read from the workflow that ran,
    not from the flow's name: a price belongs to those two.
    """
    api = flow_config.get("api")
    if not api or not count:
        return None
    asked = [n.get("inputs", {}) for n in workflow.values() if isinstance(n, dict)]
    model = next((i["model_name"] for i in asked if isinstance(i.get("model_name"), str)), api["model"])
    size = next((i["image_size"] for i in asked if isinstance(i.get("image_size"), str)), "")
    return costs.book(api["provider"], model, {"image": count}, kind="image", condition=size)
