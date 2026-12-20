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

`repair` is not offered: it writes to the file, and the panel only exists while the
file's tab is open. It stays a terminal command.

    python3 scripts/penpot-doctor-server.py            start (Ctrl+C stops it)
    python3 scripts/penpot-doctor-server.py --port N

Safety: it listens on this machine only (loopback). The run endpoint takes one of three
fixed commands and a file NAME, nothing else reaches a command line. A request must come
from the panel itself (same origin, a header a foreign page cannot send without asking
first), so another website open in the browser cannot start a compile.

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

JOBS = {}                    # id -> {"output": str, "done": bool, "code": int | None, "cmd": str}
RUNNING = threading.Lock()   # one command at a time: two compiles would write the same files


def work(job_id: str, cmd: str, file: str, force: bool) -> None:
    job = JOBS[job_id]
    args = [sys.executable, "-u", os.path.join(HERE, "penpot-doctor.py"), cmd, file] + (["--force"] if force and cmd == "compile" else [])
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            job["output"] += line
        job["code"] = proc.wait()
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
            if not self.from_panel():
                return self.json(403, {"error": "not from the panel"})
            job = JOBS.get(m.group(1))
            return self.json(200, job) if job else self.json(404, {"error": "no such job"})
        return self.answer(404, b"not found", "text/plain")

    def do_POST(self):   # noqa: N802
        if self.path.split("?", 1)[0] != "/api/run":
            return self.answer(404, b"not found", "text/plain")
        if not self.from_panel():
            return self.json(403, {"error": "not from the panel"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0") or 0)) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self.json(400, {"error": "the request is not JSON"})
        cmd, file = body.get("cmd"), body.get("file") or DEFAULT_FILE
        if cmd not in COMMANDS:
            return self.json(400, {"error": f"unknown command; one of {', '.join(COMMANDS)}"})
        if not isinstance(file, str) or not re.fullmatch(r"[\w .\-]{1,80}", file) or file.startswith("-"):
            return self.json(400, {"error": "not a file name"})
        if not RUNNING.acquire(blocking=False):
            return self.json(409, {"error": "another command is still running"})
        job_id = str(uuid.uuid4())
        JOBS[job_id] = {"output": "", "done": False, "code": None, "cmd": cmd}
        for old in list(JOBS)[:-20]:   # the last few are enough to look back at
            JOBS.pop(old, None)
        threading.Thread(target=work, args=(job_id, cmd, file, bool(body.get("force"))), daemon=True).start()
        return self.json(200, {"id": job_id})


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
