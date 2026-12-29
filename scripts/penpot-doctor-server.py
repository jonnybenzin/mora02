#!/usr/bin/env python3
"""A small local service: the buttons for penpot-doctor.py, as a Penpot plugin.

Why: check, compile and accept should be one click where the drawing happens, and the
setup must not depend on a coding session being open. This service does two things on
one port:

  - it serves the plugin (apps/penpot-doctor: manifest, sandbox script, panel), so the
    Penpot editor can install it from  http://localhost:8109/manifest.json
    (plugin manager: Ctrl+Alt+P, paste the address, Install)
  - it runs  penpot-doctor.py check | compile | accept  when the panel asks, one at a
    time, and hands the output back.

  - it runs  penpot-pix.py mora02_UI NAME --write  and then a compile when the pixel studio's
    EXPORT asks (/api/draw): the lab is a page in the browser and holds no Penpot access, this
    service does. It draws the saved record of that name, the lab sends no picture

  - it runs  penpot-motion.py mora02_UI --write  and then a compile when the motion studio's
    EXPORT asks (/api/motion): it writes what Save keeps, the studio sends no settings

`repair` is not offered: it writes to the file, and the panel only exists while the
file's tab is open. It stays a terminal command.

    python3 scripts/penpot-doctor-server.py            start (Ctrl+C stops it)
    python3 scripts/penpot-doctor-server.py --port N

Safety: it listens on this machine only (loopback). The run endpoint takes one of three
fixed commands and a file NAME, nothing else reaches a command line. A request must come
from the panel itself (same origin, a header a foreign page cannot send without asking
first), so another website open in the browser cannot start a compile. The studios
(pixel, motion) are the one other origin that is let in (LAB), and only to export (one icon
or the motion sheet, then the checked compile) and to read how that went.

Run it as the user who owns the repository: the compiler writes into apps/pilot/ui.
"""

import argparse
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(HERE, "..", "apps", "penpot-doctor")
STATIC = {"/manifest.json", "/plugin.js", "/index.html", "/icon.png", "/"}
COMMANDS = ("check", "compile", "accept")
DEFAULT_FILE = "mora02_UI"
FILE_NAME = re.compile(r"(?!-)[\w .\-]{1,80}")
ICON_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")   # as in apps/pilot/pixel_store.py: a name, never a path or an option
LAB = re.compile(r"http://(127\.0\.0\.1|localhost|mora02\.local):8092")   # where nginx serves the studios
LAB_PATHS = re.compile(r"/api/(draw|motion|job/[0-9a-f-]{36})")

JOBS = {}                    # id -> {"output": str, "done": bool, "code": int | None, "cmd": str}
RUNNING = threading.Lock()   # one command at a time: two compiles would write the same files


def work(job_id: str, steps: list[tuple[str, str, list[str]]]) -> None:
    """Run the steps (name, script, arguments) in order; the first that fails is the last.
    job["step"] names the one that runs or failed, so the page can say how far it came."""
    job = JOBS[job_id]
    try:
        for step, script, args in steps:
            job["step"] = step
            proc = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, script)] + args,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                job["output"] += line
            code = proc.wait()
            if code:
                break
        job["code"] = code
    except Exception as exc:   # noqa: BLE001 - whatever went wrong is the answer the panel shows
        job["output"] += f"\nthe command could not run: {exc}\n"
        job["code"] = 2
    finally:
        job["done"] = True
        RUNNING.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "penpot-doctor"

    def log_message(self, fmt, *args):   # one line per command is enough; polls would drown it
        if "/api/job/" not in (args[0] if args else ""):
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    def answer(self, status: int, body: bytes, ctype: str, cors: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cors:
            # the editor fetches the manifest and the sandbox script from its own origin
            self.send_header("Access-Control-Allow-Origin", "*")
        elif self.from_lab():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Doctor")
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status: int, payload: dict) -> None:
        self.answer(status, json.dumps(payload).encode(), "application/json")

    def from_panel(self) -> bool:
        """Only the panel served from here may run a command: it sends the header, and
        its origin is this service. A foreign page would need a preflight for the header,
        and gets no permission (OPTIONS is not answered with any)."""
        origin = self.headers.get("Origin")
        own = {f"http://{self.headers.get('Host', '')}"}
        return self.headers.get("X-Doctor") == "1" and (origin is None or origin in own)

    def from_lab(self) -> bool:
        return bool(LAB.fullmatch(self.headers.get("Origin") or "") and LAB_PATHS.fullmatch(self.path))

    def start(self, label: str, *steps: tuple[str, str, list[str]]) -> None:
        """Run scripts as one job and answer with its id; one at a time."""
        if not RUNNING.acquire(blocking=False):
            return self.json(409, {"error": "another command is still running"})
        job_id = str(uuid.uuid4())
        JOBS[job_id] = {"output": "", "done": False, "code": None, "cmd": label, "step": steps[0][0]}
        for old in list(JOBS)[:-20]:   # the last few are enough to look back at
            JOBS.pop(old, None)
        threading.Thread(target=work, args=(job_id, list(steps)), daemon=True).start()
        return self.json(200, {"id": job_id})

    def do_OPTIONS(self):   # noqa: N802 - only the lab is told yes
        return self.answer(204 if self.from_lab() else 403, b"", "text/plain")

    def do_GET(self):   # noqa: N802 - the name http.server asks for
        path = self.path.split("?", 1)[0]
        if path in STATIC:
            name = "index.html" if path == "/" else path[1:]
            try:
                with open(os.path.join(PLUGIN, name), "rb") as fh:
                    body = fh.read()
            except FileNotFoundError:
                return self.answer(404, b"not found", "text/plain")
            return self.answer(200, body, mimetypes.guess_type(name)[0] or "application/octet-stream", cors=True)
        if path == "/api/info":
            # what the panel cannot run itself, as a line that works in any terminal
            if not self.from_panel():
                return self.json(403, {"error": "not from the panel"})
            return self.json(200, {"repair": f"python3 {os.path.join(HERE, 'penpot-doctor.py')} repair", "default_file": DEFAULT_FILE})
        m = re.fullmatch(r"/api/job/([0-9a-f-]{36})", path)
        if m:
            if not (self.from_panel() or (self.from_lab() and self.headers.get("X-Doctor") == "1")):
                return self.json(403, {"error": "not from the panel"})
            job = JOBS.get(m.group(1))
            return self.json(200, job) if job else self.json(404, {"error": "no such job"})
        return self.answer(404, b"not found", "text/plain")

    def do_POST(self):   # noqa: N802
        path = self.path.split("?", 1)[0]
        if path not in ("/api/run", "/api/draw", "/api/motion"):
            return self.answer(404, b"not found", "text/plain")
        lab = path != "/api/run" and self.from_lab() and self.headers.get("X-Doctor") == "1"
        if not (lab or self.from_panel()):
            return self.json(403, {"error": "not from the panel"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0") or 0)) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self.json(400, {"error": "the request is not JSON"})
        if not isinstance(body, dict):
            return self.json(400, {"error": "the request is not an object"})
        cmd, file = body.get("cmd"), body.get("file") or DEFAULT_FILE
        if not isinstance(file, str) or not FILE_NAME.fullmatch(file):
            return self.json(400, {"error": "not a file name"})
        if path == "/api/draw":
            name = body.get("name")
            if not isinstance(name, str) or not ICON_NAME.fullmatch(name):
                return self.json(400, {"error": "not an icon name"})
            return self.start("export", ("draw", "penpot-pix.py", [file, name, "--write"]), ("compile", "penpot-doctor.py", ["compile", file]))
        if path == "/api/motion":
            return self.start("export", ("draw", "penpot-motion.py", [file, "--write"]), ("compile", "penpot-doctor.py", ["compile", file]))
        if cmd not in COMMANDS:
            return self.json(400, {"error": f"unknown command; one of {', '.join(COMMANDS)}"})
        return self.start(cmd, (cmd, "penpot-doctor.py", [cmd, file] + (["--force"] if body.get("force") and cmd == "compile" else [])))


def main() -> int:
    ap = argparse.ArgumentParser(description="Local service for the mora02 doctor plugin in Penpot.")
    ap.add_argument("--port", type=int, default=8109)
    args = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)   # this machine only
    print(f"mora02 doctor: http://localhost:{args.port}/manifest.json  (Penpot: Ctrl+Alt+P, paste, Install)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
