#!/usr/bin/env python3
"""The public poetry page: put its folder together, and bring it to the web host over SFTP.

    poetry-site.py build              the folder as it will be public, in output/_default/poetry-site/site
    poetry-site.py upload --dry       build, then say what an upload would do; no connection
    poetry-site.py upload             build and bring over what changed
    poetry-site.py upload --trust FP  the first time: accept the host key with this fingerprint
    poetry-site.py watch              look every few seconds and upload when there is something new
    poetry-site.py reset              back to nothing: the poems move to archive/, the page goes dark

Files go one way, from here to there. The access is read from docker/.env (STRATO_SFTP_HOST, _USER,
_PASSWORD, and _PORT if it is not 22) and never printed; it should reach no folder but this one.
Every file is written beside its place and then renamed, and the plan comes after the poems it
names, so a visitor never meets half of it. What was uploaded is remembered in uploaded.json;
only files listed there are ever deleted over there (a poem taken back, for one).
"""
import argparse
import contextlib
import fcntl
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI, SOURCE = ROOT / "apps/pilot/ui", ROOT / "apps/poetry-site"
POEMS = Path(os.environ.get("POETRY_DIR", ROOT / "output/_default/script-bot/final/poetry"))
OUT = Path(os.environ.get("POETRY_SITE_DIR", ROOT / "output/_default/poetry-site"))
SITE, DONE, HOSTS = OUT / "site", OUT / "uploaded.json", OUT / "known_hosts"
ENV_FILE = ROOT / "docker/.env"
FILES = {
    "index.php": SOURCE / "index.php", ".htaccess": SOURCE / ".htaccess", "impressum.html": SOURCE / "impressum.html",
    "css/tokens.css": UI / "css/tokens.css", "css/poetry.css": UI / "css/poetry.css",
    "js/pixel-motion.js": UI / "js/pixel-motion.js", "js/pixel-qr.js": UI / "js/pixel-qr.js", "js/poetry.js": UI / "js/poetry.js",
}
NAME = re.compile(r"\d{8}-\d{6}")


def build(quiet: bool = False) -> dict[str, str]:
    """Make the folder anew; path -> hash of every file in it, in the order they should arrive."""
    subprocess.run(["node", str(ROOT / "scripts/poetry-plan.js")], check=True, env={**os.environ, "POETRY_DIR": str(POEMS)},
                   stdout=subprocess.DEVNULL if quiet else None)
    # the plan's own list, so that the plan and the poems beside it always fit together
    plan = json.loads((POEMS / "plan.json").read_text(encoding="utf-8"))
    names = plan["names"]
    if not all(NAME.fullmatch(n) for n in names):
        sys.exit("plan.json names something that is no poem")
    fresh = OUT / "site.new"
    shutil.rmtree(fresh, ignore_errors=True)
    for d in ("css", "js", "poems"):
        (fresh / d).mkdir(parents=True)
    for to, src in FILES.items():
        if not src.is_file():
            sys.exit(f"missing: {src}")
        shutil.copyfile(src, fresh / to)
    for n in names:   # what the page shows and nothing else, whatever the file may hold one day
        poem = json.loads((POEMS / f"{n}.json").read_text(encoding="utf-8"))
        put(fresh / f"poems/{n}.json", {k: poem[k] for k in ("title", "stanzas", "by") if k in poem})
    put(fresh / "poems/index.json", names)
    put(fresh / "poems/plan.json", plan)
    shutil.rmtree(SITE, ignore_errors=True)
    fresh.rename(SITE)
    order = [*(f"poems/{n}.json" for n in names), "poems/plan.json", "poems/index.json", *(f for f in FILES if f != "index.php"), "index.php"]
    return {f: hashlib.sha256((SITE / f).read_bytes()).hexdigest() for f in order}


def put(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def access() -> dict[str, str]:
    found = {}
    try:
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        sys.exit(f"cannot read {ENV_FILE}: {e.strerror}")
    for line in lines:
        m = re.match(r"STRATO_SFTP_(HOST|PORT|USER|PASSWORD)=(.*)", line)
        if m:
            found[m[1]] = m[2].strip().strip("\"'")
    missing = [f"STRATO_SFTP_{k}" for k in ("HOST", "USER", "PASSWORD") if not found.get(k)]
    if missing:
        sys.exit(f"not set in {ENV_FILE}: {', '.join(missing)}")
    return found


def connect(trust: str):
    import paramiko   # only here: build and --dry run without it

    a = access()

    class Ask(paramiko.MissingHostKeyPolicy):
        """An unknown server gets no password: its fingerprint is shown, a person decides once."""
        def missing_host_key(self, client, hostname, key):
            fp = "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
            if fp != trust:
                raise SystemExit(f"unknown server {hostname}, {key.get_name()} {fp}\nIf that is right: poetry-site.py upload --trust {fp}")
            client.get_host_keys().add(hostname, key.get_name(), key)
            client.save_host_keys(str(HOSTS))

    client = paramiko.SSHClient()
    if HOSTS.exists():
        client.load_host_keys(str(HOSTS))
    client.set_missing_host_key_policy(Ask())
    client.connect(a["HOST"], port=int(a.get("PORT") or 22), username=a["USER"], password=a["PASSWORD"],
                   allow_agent=False, look_for_keys=False, timeout=30)
    return client


def upload(files: dict[str, str], dry: bool, trust: str) -> None:
    if "[[" in (SITE / "impressum.html").read_text(encoding="utf-8"):
        print("impressum.html still has empty places ([[...]])", file=sys.stderr)
        if not dry:
            sys.exit(f"nothing uploaded; fill in {SOURCE / 'impressum.html'}")
    done = json.loads(DONE.read_text(encoding="utf-8")) if DONE.exists() else {}
    send = [f for f, h in files.items() if done.get(f) != h]
    gone = [f for f in done if f not in files]
    for f in send:
        print("send  ", f, (SITE / f).stat().st_size)
    for f in gone:
        print("delete", f)
    if not send and not gone:
        print("nothing changed")
        return
    if dry:
        return
    client = connect(trust)
    try:
        sftp = client.open_sftp()
        there = set(sftp.listdir("."))
        for d in ("css", "js", "poems"):
            if d not in there:
                sftp.mkdir(d)
        for f in send:
            sftp.put(str(SITE / f), f + ".part")
            sftp.posix_rename(f + ".part", f)
            done[f] = files[f]
            remember(done)
        for f in gone:   # after the new plan, which names it no more
            try:
                sftp.remove(f)
            except FileNotFoundError:
                pass
            del done[f]
            remember(done)
    finally:
        client.close()
    print(f"uploaded {len(send)}, deleted {len(gone)}")


@contextlib.contextmanager
def alone():
    """The watcher and a hand at the keyboard do not build into the same folder at once."""
    with open(OUT / ".lock", "a") as fh:
        with contextlib.suppress(PermissionError):
            os.chmod(OUT / ".lock", 0o664)
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def reset() -> None:
    """The poems are moved, not deleted. The empty list makes an empty plan, and the next upload
    takes them off the web."""
    to = OUT / "archive" / f"{datetime.now():%Y%m%d-%H%M%S}"
    to.mkdir(parents=True)
    moved = [f for f in sorted(POEMS.glob("*.json")) if NAME.fullmatch(f.stem)]
    for f in [*moved, POEMS / "poem.txt", POEMS / "plan.json"]:
        if f.exists():
            shutil.move(str(f), str(to / f.name))
    for name, what in (("index.json", []), ("plan.json", {"slots": []})):   # an old plan that is empty: the first poem gets its lead
        tmp = POEMS / f"{name}.tmp"
        tmp.write_text(json.dumps(what), encoding="utf-8")
        tmp.replace(POEMS / name)
    print(f"{len(moved)} poems moved to {to}")


def state() -> list:
    looks = (UI / "pixel").glob("poetry-*.json")
    return [(str(f), f.stat().st_mtime_ns) for f in [POEMS / "index.json", *sorted(looks), *FILES.values()] if f.exists()]


def watch(every: float = 5, again: float = 60) -> None:
    """For a service. Says something only when something happens, and a fault once."""
    seen, tried, fault = None, 0.0, ""
    while True:
        now = state()
        if now != seen and (not fault or time.monotonic() - tried > again):
            tried = time.monotonic()
            try:
                with alone():
                    upload(build(quiet=True), False, "")
                seen, fault = now, ""
            except (Exception, SystemExit) as e:   # no net, a file half there: the next look is soon
                if str(e) != fault:
                    print(f"not uploaded, trying again every {again:.0f} s: {type(e).__name__}: {e}", file=sys.stderr)
                fault = str(e) or "?"
            sys.stdout.flush()
        time.sleep(every)


def remember(done: dict[str, str]) -> None:
    tmp = DONE.with_suffix(".tmp")
    tmp.write_text(json.dumps(done, indent=1), encoding="utf-8")
    tmp.replace(DONE)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["build", "upload", "watch", "reset"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--trust", default="", metavar="FP")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.what == "watch":
        watch()
    with alone():
        if a.what == "reset":
            reset()
        files = build()
        print(f"built: {SITE} ({len(files)} files, {sum((SITE / f).stat().st_size for f in files) // 1024} KB)")
        if a.what == "upload":
            upload(files, a.dry, a.trust)


if __name__ == "__main__":
    main()
