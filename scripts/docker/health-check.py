#!/usr/bin/env python3
"""Report what is silently broken in the mora02 stack.

The container audit (September 2026) found three outages in one day that no
alarm had raised: a design tool unusable for two weeks, an automation
container in a two-month restart loop, two Pilot routes answering 500 for
three and a half months. ``image-check.py`` next to this file sees versions,
not health. This script is the health half: it asks the questions a person
would ask on a walk through the stack, and it can send the answer to Signal.

Five sources, each a section of the report:

  containers   docker ps / docker inspect - not running, unhealthy, restart
               loops, the LLM profile that should be up
  http         probes from the host on every published port, plus Pilot's
               core routes with the token (a route that imports something
               broken answers 500 to a request it should reject with 400)
  callers      the UI's fetch() targets, resolved against the route tables
               of Pilot and script-runner (parsed from source, no server
               needed) - a caller of a route that no longer exists
  system       failed systemd units, the two mora02 timers and their last
               result, disk usage of the repository volume
  gpu          one line of VRAM use, informational

Only the standard library is used, so it runs on the host python. Docker is
consulted through the CLI when present; ``--no-docker`` skips that section.

Usage:
    scripts/docker/health-check.py                 # report to stdout
    scripts/docker/health-check.py --notify signal # ... and send findings
    scripts/docker/health-check.py --always        # send even when all green
    scripts/docker/health-check.py --no-docker --verbose

Exit code 1 when there is at least one finding, so a timer unit records it.
Environment: MORA02_PILOT_TOKEN and MORA02_SIGNAL_TARGET, read from
docker/.env when not set (the systemd unit passes the file as
EnvironmentFile).
"""

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "docker" / "docker-compose.yml"
ENV_FILE = REPO / "docker" / ".env"

# The stack listens on loopback except for the three ports that stay open
# to the LAN on purpose (Baserow, nginx-images, Pilot). This script runs on
# the host, so loopback reaches everything.
HOST = "http://127.0.0.1"
BASEROW_HOST_HEADER = {"Host": "mora02.local:8085"}   # Caddy answers only that name

# (label, port, path, expected status, headers). One probe per published
# port, on the path that says "alive" for that service.
PORT_PROBES = [
    ("llama.cpp", 8080, "/health", 200, {}),
    ("baserow", 8085, "/api/_health/", 200, BASEROW_HOST_HEADER),
    ("nginx-images", 8092, "/", 200, {}),
    ("searxng", 8094, "/", 200, {}),
    ("script-runner", 8096, "/health", 200, {}),
    ("blender-worker", 8097, "/health", 200, {}),
    ("pilot", 8098, "/health", 200, {}),
    ("signal-cli", 8099, "/v1/about", 200, {}),
    ("penpot", 8101, "/", 200, {}),
    ("excalidraw", 8102, "/", 200, {}),
    ("excalidraw-room", 8103, "/", 200, {}),
    ("kokoro-tts", 8106, "/health", 200, {}),
    ("piper-tts", 8107, "/health", 200, {}),
    ("comfyui", 8188, "/system_stats", 200, {}),
]

# Pilot's core routes, called with the token. A GET that reaches Baserow or
# script-runner proves the chain behind it; a POST with a body the route must
# reject proves the module imports and runs up to its validation - this is
# the probe that would have caught the ImportError behind /vid/generate.
# (method, path, body or None, expected status)
PILOT_PROBES = [
    ("GET", "/models", None, 200),
    ("GET", "/costs/monthly", None, 200),
    ("GET", "/inbox", None, 200),
    ("GET", "/api/styles", None, 200),
    ("GET", "/posts/list", None, 200),
    ("GET", "/bucket/list", None, 200),
    ("GET", "/api/styles/list-folders", None, 200),
    ("GET", "/session/does-not-exist/status", None, 404),
    ("POST", "/vid/generate", {"command": ""}, 400),
    ("POST", "/music/generate", {}, 400),
    ("POST", "/pipeline/run", {}, 400),
    ("POST", "/chat/health-probe", {"message": ""}, 400),
    ("GET", "/sr/health", None, 200),
    ("GET", "/sr/pipeline/ops", None, 200),
    ("GET", "/sr/llm/current", None, 200),
    ("GET", "/sr/agents/roster", None, 200),
    ("GET", "/sr/pipeline/flows", None, 200),
]

# ComfyUI registers a few hundred nodes on its own; the custom nodes in the
# volume bring it to a couple of thousand. Far fewer means the volume did not
# load or half the nodes failed to import.
COMFYUI_NODE_FLOOR = 1000

TIMERS = ["mora02-scheduled-publish.timer", "borgbackup.timer"]
DISK_WARN_PERCENT = 90
RESTART_LOOP = 3   # RestartCount at or above this is a loop, not a hiccup


# ---------------------------------------------------------------- helpers

class Report:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.findings = []       # (section, text)
        self.lines = []          # everything printed, for --verbose

    def ok(self, section, text):
        self.lines.append(f"  ok   {text}")
        if self.verbose:
            print(f"  ok   {text}")

    def info(self, section, text):
        self.lines.append(f"  info {text}")
        print(f"  info {text}")

    def bad(self, section, text):
        self.findings.append((section, text))
        self.lines.append(f"  FAIL {text}")
        print(f"  FAIL {text}")

    def section(self, title):
        print(f"\n[{title}]")


def env_value(name):
    """Environment first, then docker/.env - the unit passes the file, a
    person at the terminal usually has neither exported."""
    v = os.environ.get(name, "").strip()
    if v:
        return v
    try:
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def http(method, url, body=None, headers=None, timeout=15):
    """Return (status, bytes). Network errors come back as (0, message)."""
    data = json.dumps(body).encode() if body is not None else None
    h = dict(headers or {})
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, str(getattr(e, "reason", e)).encode()


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)
    return p.returncode, p.stdout, p.stderr


def parse_compose(path):
    """Services with their profile and restart policy, from the indentation
    alone - same approach as image-check.py, no yaml dependency."""
    services, current, in_services = {}, None, False
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^[a-z]", line):
            in_services = line.startswith("services:")   # networks:, volumes: are not services
            current = None
            continue
        if not in_services:
            continue
        m = re.match(r"^  ([a-z0-9_-]+):\s*$", line)
        if m:
            current = m.group(1)
            services[current] = {"profiles": [], "restart": "", "container_name": current, "healthcheck": False}
            continue
        if current is None:
            continue
        m = re.match(r"^\s+restart:\s*([^\s#]+)", line)
        if m:
            services[current]["restart"] = m.group(1)
        m = re.match(r"^\s+container_name:\s*([^\s#]+)", line)
        if m:
            services[current]["container_name"] = m.group(1)
        m = re.match(r"^\s+- ([a-z0-9_-]+)\s*$", line)
        if m and services[current].get("_in_profiles"):
            services[current]["profiles"].append(m.group(1))
            continue
        m = re.match(r"^\s+profiles:\s*\[([^\]]*)\]", line)     # inline form: profiles: ["x"]
        if m:
            services[current]["profiles"] += [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]
            continue
        if re.match(r"^\s+profiles:\s*$", line):                  # list form: profiles:\n  - x
            services[current]["_in_profiles"] = True
            continue
        if re.match(r"^\s+healthcheck:\s*$", line):
            services[current]["healthcheck"] = True
        if re.match(r"^\s+[a-z_]+:", line) and not re.match(r"^\s+- ", line):
            services[current]["_in_profiles"] = False
    return services


# ---------------------------------------------------------------- containers

def check_containers(rep, services):
    rep.section("containers")
    if not shutil.which("docker"):
        rep.info("containers", "docker CLI not available - section skipped (--no-docker to silence)")
        return
    code, out, err = run(["docker", "ps", "-a", "--format", "{{json .}}"])
    if code != 0:
        rep.bad("containers", f"docker ps failed: {err.strip()[:200]}")
        return
    names = []
    for line in out.splitlines():
        try:
            names.append(json.loads(line).get("Names", ""))
        except json.JSONDecodeError:
            continue
    # By the compose service label, not by container name: the llama profiles
    # share container_name llama-server, and only the label says which one
    # of the eight it is.
    inspected = {}
    if names:
        code, out, _ = run(["docker", "inspect"] + names)
        if code == 0:
            for d in json.loads(out):
                svc = (d.get("Config", {}).get("Labels") or {}).get("com.docker.compose.service")
                if svc:
                    inspected[svc] = d

    llama_up = []
    for svc, meta in services.items():
        profiled = bool(meta["profiles"])
        d = inspected.get(svc)
        if d is None:
            if profiled:
                continue                      # one of several profiles; judged below
            if meta["restart"] == "no":
                rep.info("containers", f"{svc}: no container (restart=no, started on demand)")
            else:
                rep.bad("containers", f"{svc}: no container exists - never created or removed")
            continue
        state = d.get("State", {})
        status = state.get("Status", "?")
        health = (state.get("Health") or {}).get("Status")
        restarts = d.get("RestartCount", 0)
        if svc.startswith("llama-") and status == "running":
            llama_up.append(svc)
        if status != "running":
            if meta["restart"] == "no":
                rep.info("containers", f"{svc}: {status} (restart=no, started on demand)")
            else:
                rep.bad("containers", f"{svc}: {status}, exit code {state.get('ExitCode')} - restart={meta['restart']}")
            continue
        if state.get("Restarting"):
            rep.bad("containers", f"{svc}: restarting (loop), RestartCount={restarts}")
            continue
        if restarts >= RESTART_LOOP:
            rep.bad("containers", f"{svc}: running but restarted {restarts} times since creation")
            continue
        if health == "unhealthy":
            log = ((state.get("Health") or {}).get("Log") or [{}])[-1].get("Output", "").strip()
            rep.bad("containers", f"{svc}: healthcheck unhealthy - {log[:160]}")
            continue
        if health == "starting":
            rep.info("containers", f"{svc}: healthcheck still starting")
            continue
        rep.ok("containers", f"{svc}: running" + (f", {health}" if health else "") + (f", {restarts} restarts" if restarts else ""))
    if any(s.startswith("llama-") for s in services):
        if len(llama_up) == 1:
            rep.ok("containers", f"llm profile up: {llama_up[0]}")
        elif not llama_up:
            rep.bad("containers", "no llama.cpp profile container is running - Pilot's local model is gone")
        else:
            rep.bad("containers", f"{len(llama_up)} llama.cpp containers running, expected one: {', '.join(llama_up)}")


# ---------------------------------------------------------------- http

def check_http(rep):
    rep.section("http")
    for label, port, path, expected, headers in PORT_PROBES:
        status, body = http("GET", f"{HOST}:{port}{path}", headers=headers)
        if status == 0:
            rep.bad("http", f"{label} :{port}{path} unreachable - {body.decode(errors='replace')[:120]}")
        elif status != expected:
            rep.bad("http", f"{label} :{port}{path} answered {status}, expected {expected}")
        else:
            rep.ok("http", f"{label} :{port}{path} {status}")

    # ComfyUI: alive is not enough, the custom nodes must have loaded
    status, body = http("GET", f"{HOST}:8188/object_info", timeout=60)
    if status == 200:
        try:
            n = len(json.loads(body))
        except json.JSONDecodeError:
            n = 0
        if n < COMFYUI_NODE_FLOOR:
            rep.bad("http", f"comfyui registers only {n} nodes (floor {COMFYUI_NODE_FLOOR}) - custom nodes did not load")
        else:
            rep.ok("http", f"comfyui registers {n} nodes")

    # Signal: the REST API answers, but is an account registered?
    status, body = http("GET", f"{HOST}:8099/v1/accounts")
    if status == 200:
        try:
            accounts = json.loads(body)
        except json.JSONDecodeError:
            accounts = []
        if not accounts:
            rep.bad("http", "signal-cli has no registered account - notifications cannot be sent")
        else:
            rep.ok("http", f"signal-cli: {len(accounts)} account registered")

    token = env_value("MORA02_PILOT_TOKEN")
    if not token:
        rep.bad("http", "MORA02_PILOT_TOKEN not found - Pilot core routes not probed")
        return
    auth = {"Authorization": f"Bearer {token}"}
    status, _ = http("GET", f"{HOST}:8098/models")
    if status != 401:
        rep.bad("http", f"pilot answers {status} without a token on /models - auth is not in front of the routes")
    else:
        rep.ok("http", "pilot refuses /models without token (401)")
    for method, path, body, expected in PILOT_PROBES:
        status, resp = http(method, f"{HOST}:8098{path}", body=body, headers=auth, timeout=30)
        if status == 0:
            rep.bad("http", f"pilot {method} {path} unreachable")
        elif status != expected:
            snippet = resp.decode(errors="replace").strip().replace("\n", " ")[:120]
            rep.bad("http", f"pilot {method} {path} answered {status}, expected {expected} - {snippet}")
        else:
            rep.ok("http", f"pilot {method} {path} {status}")


# ---------------------------------------------------------------- callers

def route_table(app_dir):
    """Route paths from the decorators in every module of a FastAPI app, read
    from source: @app.get("/x"), @router.post("/y/{id}"), @app.api_route(...)."""
    paths = set()
    for py in sorted(Path(app_dir).glob("*.py")):
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)):
                    continue
                if getattr(dec.func.value, "id", "") not in ("app", "router"):
                    continue
                if dec.func.attr in ("get", "post", "put", "patch", "delete", "api_route", "route") and dec.args:
                    a = dec.args[0]
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        paths.add(a.value)
    return paths


def route_regex(path):
    """/session/{sid}/files -> ^/session/[^/]+/files$ ; {p:path} -> .+"""
    out = ""
    for part in re.split(r"(\{[^}]+\})", path):
        if part.startswith("{"):
            out += ".+" if ":path" in part else "[^/]+"
        else:
            out += re.escape(part)
    return re.compile("^" + out + "/?$")


# fetch(BASE + '/lit' + expr + '/lit' + expr, ...): group 1 the base variable,
# group 3 the first literal, group 4 every further (expr, literal) pair, group 6
# a bare trailing expression (a path parameter with nothing after it).
FETCH_RE = re.compile(
    r"fetch\(\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\+\s*(['\"`])((?:\\.|(?!\2).)*)\2"
    r"((?:\s*\+\s*[^'\"`]+?\s*\+\s*(['\"`])(?:\\.|(?!\5).)*\5)*)"
    r"(\s*\+\s*[^,'\"`]+?)?(?=\s*[,)])"
)
PAIR_RE = re.compile(r"\s*\+\s*[^'\"`]+?\s*\+\s*(['\"`])((?:\\.|(?!\1).)*)\1")
# a definition runs to the semicolon, which may be lines away (ternaries)
DEF_RE = re.compile(r"(?:var|const|let)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]*)")


def resolve_bases(js_files):
    """Which service a base variable points at: 'pilot', 'sr' (script-runner
    behind Pilot's /sr proxy), 'static' (nginx-images) or None."""
    defs = {}
    for f in js_files:
        for m in DEF_RE.finditer(f.read_text(encoding="utf-8", errors="replace")):
            defs.setdefault(m.group(1), m.group(2))

    def classify(expr, depth=0):
        if depth > 5:
            return None
        if "/sr" in expr and "8098" in expr:
            return "sr"
        if "8098" in expr:
            return "pilot"
        if "8092" in expr:
            return "static"
        if "8097" in expr:
            return "blender"
        if "window.location" in expr or "location.origin" in expr:
            return "pilot"
        for name in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expr):
            if name in defs and name != expr.strip():
                r = classify(defs[name], depth + 1)
                if r:
                    return r
        return None

    return {name: classify(expr) for name, expr in defs.items()}


def check_callers(rep):
    rep.section("callers")
    ui = REPO / "apps" / "pilot" / "ui"
    js_files = [p for p in ui.rglob("*.js") if "vendor" not in p.parts and "min.js" not in p.name]
    html_files = list(ui.rglob("*.html"))
    bases = resolve_bases(js_files + html_files)
    tables = {
        "pilot": [route_regex(p) for p in route_table(REPO / "apps" / "pilot")],
        "sr": [route_regex(p) for p in route_table(REPO / "apps" / "script-runner" / "app")],
        "blender": [route_regex(p) for p in route_table(REPO / "apps" / "blender-worker")],
    }
    prefixes = {
        "pilot": route_table(REPO / "apps" / "pilot"),
        "sr": route_table(REPO / "apps" / "script-runner" / "app"),
        "blender": route_table(REPO / "apps" / "blender-worker"),
    }
    checked = dead = unknown = 0
    for f in js_files + html_files:
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in FETCH_RE.finditer(text):
            base, literal, tail, bare = m.group(1), m.group(3), m.group(4) or "", m.group(6)
            kind = bases.get(base.split(".")[0])
            if kind == "static":
                continue
            if kind not in tables:
                unknown += 1
                if rep.verbose:
                    rep.info("callers", f"{f.relative_to(REPO)}: base {base} not resolved ({literal})")
                continue
            # 'a/' + x + '/b' -> /a/{}/b ; a bare trailing '+ expr' is a path
            # parameter; anything after '?' is a query string, not a path
            path = literal + "".join("/{}" + lit for _q, lit in PAIR_RE.findall(tail))
            if bare:
                path += "/{}"
            path = re.sub(r"\$\{[^}]*\}", "{}", path).split("?")[0]
            path = re.sub(r"/{2,}", "/", "/" + path.lstrip("/")).replace("{}", "x")
            checked += 1
            line = text.count("\n", 0, m.start()) + 1
            if any(r.match(path) for r in tables[kind]):
                if rep.verbose:
                    rep.ok("callers", f"{f.relative_to(REPO)}:{line} {kind} {path}")
            elif path.endswith("/x") and any(p.startswith(path[:-1]) for p in prefixes[kind]):
                # '/tts/chatterbox/' + action: the last segment is decided at
                # run time; routes exist under that prefix, so not dead
                if rep.verbose:
                    rep.ok("callers", f"{f.relative_to(REPO)}:{line} {kind} {path} (variable last segment)")
            else:
                dead += 1
                rep.bad("callers", f"{f.relative_to(REPO)}:{line} calls {kind} {path} - no such route")
    rep.info("callers", f"{checked} fetch targets resolved against {len(tables['pilot'])} pilot + {len(tables['sr'])} script-runner + {len(tables['blender'])} blender-worker routes, {dead} dead, {unknown} with an unresolved base")


# ---------------------------------------------------------------- system

def check_system(rep):
    rep.section("system")
    if shutil.which("systemctl"):
        code, out, _ = run(["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"])
        failed = [ln.split()[0] for ln in out.splitlines() if ln.strip()]
        for unit in failed:
            rep.bad("system", f"systemd unit failed: {unit}")
        if not failed:
            rep.ok("system", "no failed systemd units")
        for timer in TIMERS:
            code, out, _ = run(["systemctl", "show", timer, "-p",
                                "LoadState,ActiveState,NextElapseUSecRealtime,NextElapseUSecMonotonic", "--no-pager"])
            props = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
            next_run = props.get("NextElapseUSecRealtime") or ("in " + props.get("NextElapseUSecMonotonic", "?"))
            if props.get("LoadState") != "loaded":
                rep.bad("system", f"{timer}: not installed")
                continue
            if props.get("ActiveState") != "active":
                rep.bad("system", f"{timer}: {props.get('ActiveState')}, no next run scheduled")
                continue
            service = timer.replace(".timer", ".service")
            code, out, _ = run(["systemctl", "show", service, "-p", "Result,ExecMainStatus,ActiveEnterTimestamp", "--no-pager"])
            sp = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
            if sp.get("Result") not in ("success", ""):
                rep.bad("system", f"{service}: last result {sp.get('Result')} (exit {sp.get('ExecMainStatus')})")
            else:
                rep.ok("system", f"{timer}: active, next {next_run}")
    else:
        rep.info("system", "systemctl not available - units not checked")

    try:
        usage = shutil.disk_usage(REPO)
        pct = round(usage.used / usage.total * 100)
        msg = f"disk {REPO.anchor or '/'}: {pct}% used, {usage.free // 2**30} GiB free"
        (rep.bad if pct >= DISK_WARN_PERCENT else rep.ok)("system", msg)
    except OSError as e:
        rep.info("system", f"disk usage unavailable: {e}")


def check_gpu(rep):
    rep.section("gpu")
    if not shutil.which("nvidia-smi"):
        rep.info("gpu", "nvidia-smi not available")
        return
    code, out, _ = run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"])
    if code != 0 or not out.strip():
        rep.bad("gpu", "nvidia-smi failed - driver or GPU gone")
        return
    used, total, util = [x.strip() for x in out.strip().split(",")]
    rep.info("gpu", f"vram {used}/{total} MiB, utilisation {util}%")


# ---------------------------------------------------------------- notify

def send_signal(text):
    target = env_value("MORA02_SIGNAL_TARGET")
    if not target:
        return "MORA02_SIGNAL_TARGET not set"
    status, body = http("GET", f"{HOST}:8099/v1/accounts")
    try:
        accounts = json.loads(body) if status == 200 else []
    except json.JSONDecodeError:
        accounts = []
    if not accounts:
        return "signal-cli has no registered account"
    status, body = http("POST", f"{HOST}:8099/v2/send",
                        body={"message": text, "number": accounts[0], "recipients": [target]}, timeout=60)
    if status not in (200, 201):
        return f"signal-cli answered {status}: {body.decode(errors='replace')[:160]}"
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-docker", action="store_true", help="skip the containers section")
    ap.add_argument("--notify", choices=["signal"], help="send the findings over this channel")
    ap.add_argument("--always", action="store_true", help="notify even when everything is green")
    ap.add_argument("--verbose", "-v", action="store_true", help="print the ok lines too")
    args = ap.parse_args()

    rep = Report(verbose=args.verbose)
    services = parse_compose(COMPOSE) if COMPOSE.exists() else {}
    if not args.no_docker:
        check_containers(rep, services)
    check_http(rep)
    check_callers(rep)
    check_system(rep)
    check_gpu(rep)

    n = len(rep.findings)
    print()
    if n:
        print(f"{n} finding(s):")
        for section, text in rep.findings:
            print(f"  [{section}] {text}")
    else:
        print("all green")

    if args.notify == "signal" and (n or args.always):
        head = f"mora02 health: {n} finding(s)" if n else "mora02 health: all green"
        body = "\n".join(f"- [{s}] {t}" for s, t in rep.findings[:25])
        if n > 25:
            body += f"\n... and {n - 25} more"
        err = send_signal(head + ("\n" + body if body else ""))
        print("notify: " + (err or "sent"))
        if err:
            return 1
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
