#!/usr/bin/env python3
"""The dashboard's view of the machine: GPU state and services. Offline."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["MORA02_SCRIPT_RUNNER_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(ROOT / "apps/blender-worker"))
sys.path.insert(0, str(ROOT / "apps/script-runner/app"))
sys.path.insert(0, str(ROOT / "lib/mora02_core/src"))

import gpu  # noqa: E402
import system_routes as sr  # noqa: E402

failed = passed = 0


def record(ok, what, detail=""):
    global failed, passed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else f"  {detail}"))


A, B = "a" * 64, "b" * 64
XML = """<nvidia_smi_log><gpu><product_name>RTX</product_name>
<fb_memory_usage><total>32607 MiB</total><used>15717 MiB</used></fb_memory_usage>
<utilization><gpu_util>53 %</gpu_util></utilization><temperature><gpu_temp>45 C</gpu_temp></temperature>
<gpu_power_readings><instant_power_draw>N/A</instant_power_draw></gpu_power_readings><processes>
<process_info><pid>7</pid><process_name>/usr/lib/xorg/Xorg</process_name><used_memory>180 MiB</used_memory></process_info>
<process_info><pid>8</pid><process_name>/app/llama-server</process_name><used_memory>9776 MiB</used_memory></process_info>
</processes></gpu></nvidia_smi_log>"""

g = gpu.parse(XML, container_of={7: None, 8: A}.get)
record((g["utilization"], g["memory_used_mb"], g["memory_total_mb"]) == (53, 15717, 32607), "numbers without units", g)
record(g["power_w"] is None, "N/A is None, not 0", g)
record([p["pid"] for p in g["processes"]] == [8, 7], "largest process first", g)
record(gpu.parse(XML, host_visible=False)["processes"] is None, "processes that cannot be seen are None, not an empty list")
for line in (f"0::/system.slice/docker-{A}.scope", f"0::/../docker-{A}.scope", f"12:cpu:/docker/{A}"):
    m = gpu._CONTAINER.search(line)
    record(m and m.group(1) == A, f"container id from {line[:28]}...")

record(sr._process_name({"container_id": A}, {A: "llama-server"}) == "llama-server", "a container process gets the container name")
record(sr._process_name({"container_id": B}, {}) == B[:12], "an unknown container shows its short id")
record(sr._process_name({"container_id": None, "command": "/opt/chrome --type=gpu --x=/a/b"}, {}) == "chrome", "a host process shows its program, without arguments")


def box(name, status="running", health=None, restart="unless-stopped", code=0, oneoff="False"):
    state = {"Status": status, "ExitCode": code}
    if health:
        state["Health"] = {"Status": health}
    return {"Id": name, "Name": "/" + name, "State": state, "HostConfig": {"RestartPolicy": {"Name": restart}},
            "Config": {"Labels": {"com.docker.compose.oneoff": oneoff}}}


boxes = [box(n) for n, _, _ in sr.SERVICES if n not in ("searxng", "comfyui", "pilot")]
boxes += [box("comfyui", health="starting"), box("pilot", health="unhealthy"),
          box("redis"), box("penpot-backend", "exited", code=137), box("piper-tts", health="unhealthy"),
          box("chatterbox-tts", "exited", restart="no")]
s = {x["container"]: x for x in sr._services(boxes)}
record([x["container"] for x in sr._services(boxes)][:9] == [n for n, _, _ in sr.SERVICES], "the nine keep their order")
record(s["searxng"]["state"] == "down" and s["searxng"]["detail"] == "no container", "one of the nine without a container is down")
record(s["comfyui"]["state"] == "starting" and s["pilot"]["state"] == "down", "health decides between ok, starting and down")
record("redis" not in s, "a healthy container outside the nine is not listed")
record(s["penpot-backend"]["detail"] == "exited (exit code 137)" and "piper-tts" in s, "a failed one is, with the reason")
record("chatterbox-tts" not in s, "a stopped on-demand container is not a failure")
record("chatterbox-tts" in {x["container"] for x in sr._services([box("chatterbox-tts", health="unhealthy", restart="no")])},
       "but a running, unhealthy one is")


def docker(*answers):
    queue = list(answers)

    async def call(*argv, timeout):
        code, out = queue.pop(0)
        return subprocess.CompletedProcess(argv, code, out, "gone")
    return call


sr._docker_cli = docker((0, "x\ny\n"), (1, json.dumps([box("redis"), box("job", oneoff="True")])))
record([c["Name"] for c in asyncio.run(sr._containers())] == ["/redis"], "a container that vanished in between, and one-off runs, do no harm")
sr._docker_cli = docker((1, ""))
try:
    asyncio.run(sr.system_services())
    record(False, "docker away is an error, not an empty list")
except sr.HTTPException as e:
    record(e.status_code == 502, "docker away is an error, not an empty list")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
