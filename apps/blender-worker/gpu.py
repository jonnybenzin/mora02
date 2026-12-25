"""The state of the graphics card, read from nvidia-smi.

This worker is the one service of ours that has the card and the driver tools,
so it answers for the whole machine. Processes of other containers are visible
only with `pid: host` in docker-compose.yml; without it the list is None, not
empty, so nobody reads "nothing is running" into it.
"""

import re
import subprocess
import xml.etree.ElementTree as ET

_CONTAINER = re.compile(r"docker[-/]([0-9a-f]{64})")


def _number(node, path):
    """'9776 MiB' -> 9776, '16.71 W' -> 16.71; None for N/A or a missing field."""
    m = re.match(r"\s*(-?\d+(?:\.\d+)?)", node.findtext(path) or "")
    if not m:
        return None
    return float(m.group(1)) if "." in m.group(1) else int(m.group(1))


def _container_of(pid):
    """The docker container id a process belongs to; None for a host process."""
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            m = _CONTAINER.search(f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def sees_host():
    """True with `pid: host`: only then is process 2 the kernel's thread parent."""
    try:
        with open("/proc/2/comm") as f:
            return f.read().strip() == "kthreadd"
    except OSError:
        return False


def parse(xml_text, container_of=_container_of, host_visible=True):
    gpu = ET.fromstring(xml_text).find("gpu")
    if gpu is None:
        raise ValueError("nvidia-smi reports no GPU")
    processes = None
    if host_visible:
        processes = []
        for p in gpu.iterfind("processes/process_info"):
            pid = _number(p, "pid")
            processes.append({
                "pid": pid,
                "command": (p.findtext("process_name") or "").split(" ")[0],   # a browser adds pages of arguments
                "memory_mb": _number(p, "used_memory"),
                "container_id": container_of(pid),
            })
        processes.sort(key=lambda p: -(p["memory_mb"] or 0))
    return {
        "name": gpu.findtext("product_name"),
        "utilization": _number(gpu, "utilization/gpu_util"),
        "memory_used_mb": _number(gpu, "fb_memory_usage/used"),
        "memory_total_mb": _number(gpu, "fb_memory_usage/total"),
        "temperature_c": _number(gpu, "temperature/gpu_temp"),
        "power_w": _number(gpu, "gpu_power_readings/instant_power_draw"),
        "processes": processes,
    }


def read():
    r = subprocess.run(["nvidia-smi", "-q", "-x"], capture_output=True, text=True, timeout=8)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or "nvidia-smi failed")
    return parse(r.stdout, host_visible=sees_host())
