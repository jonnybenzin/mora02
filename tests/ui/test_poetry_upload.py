#!/usr/bin/env python3
"""scripts/poetry-site.py against an SFTP server of its own: what arrives, what is refused, what is deleted.

    python3 tests/ui/test_poetry_upload.py      (needs paramiko and node; touches nothing outside a temp folder)
"""
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import paramiko

REPO = Path(__file__).resolve().parents[2]
results = []


def record(ok, what, detail=""):
    results.append(bool(ok))
    print(f"[ {'ok' if ok else 'FAIL':^4} ] {what}  {detail}")


tmp = Path(tempfile.mkdtemp(prefix="poetry-upload-"))
far, poems, asked, renames = tmp / "far", tmp / "poems", [], []
far.mkdir(), poems.mkdir()


class Door(paramiko.ServerInterface):
    def check_auth_password(self, user, password):
        asked.append(user)
        return paramiko.AUTH_SUCCESSFUL if (user, password) == ("poet", "secret") else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def get_allowed_auths(self, user):
        return "password"


class Disk(paramiko.SFTPServerInterface):
    def at(self, p):
        return str(far) + self.canonicalize(p)

    def list_folder(self, p):
        return [paramiko.SFTPAttributes.from_stat(os.stat(os.path.join(self.at(p), n)), n) for n in os.listdir(self.at(p))]

    def stat(self, p):
        try:
            return paramiko.SFTPAttributes.from_stat(os.stat(self.at(p)))
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)

    lstat = stat

    def open(self, p, flags, attr):
        h = paramiko.SFTPHandle(flags)
        h.writefile = h.readfile = open(self.at(p), "wb+")
        return h

    def mkdir(self, p, attr):
        os.mkdir(self.at(p))
        return paramiko.SFTP_OK

    def remove(self, p):
        try:
            os.remove(self.at(p))
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def posix_rename(self, a, b):
        renames.append(b.lstrip("/"))
        os.replace(self.at(a), self.at(b))
        return paramiko.SFTP_OK


key, door, held = paramiko.RSAKey.generate(2048), socket.create_server(("127.0.0.1", 0)), []


def serve():
    while True:
        t = paramiko.Transport(door.accept()[0])
        held.append(t)
        t.add_server_key(key)
        t.set_subsystem_handler("sftp", paramiko.SFTPServer, Disk)
        try:
            t.start_server(server=Door())
        except (paramiko.SSHException, EOFError):
            pass   # the client did not like the key and left


threading.Thread(target=serve, daemon=True).start()

os.environ.update(POETRY_DIR=str(poems), POETRY_SITE_DIR=str(tmp / "out"))
spec = importlib.util.spec_from_file_location("poetry_site", REPO / "scripts/poetry-site.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)
site.ENV_FILE = tmp / "env"
site.ENV_FILE.write_text(f"OTHER=x\nSTRATO_SFTP_HOST=127.0.0.1\nSTRATO_SFTP_PORT={door.getsockname()[1]}\nSTRATO_SFTP_USER=poet\nSTRATO_SFTP_PASSWORD=secret\n")
imprint = tmp / "impressum.html"
imprint.write_text("[[NAME]]")
site.FILES["impressum.html"] = imprint
site.OUT.mkdir()


def write(*names):
    for f in poems.glob("2*.json"):
        f.unlink()
    for n in names:
        (poems / f"{n}.json").write_text(json.dumps({"title": n, "stanzas": [["One word."]], "model": "not for the public"}))
    (poems / "index.json").write_text(json.dumps(sorted(names, reverse=True)))


def upload(trust=""):
    try:
        site.upload(site.build(), False, trust)
        return ""
    except SystemExit as e:
        return str(e)


OLD, NEW = "20261231-100000", "20261231-110000"
write(OLD)
record("nothing uploaded" in upload() and not asked, "no imprint, no upload")
imprint.write_text("Somebody")
said = upload()
record("unknown server" in said and not asked and not list(far.iterdir()), "an unknown server gets neither user nor password")
fp = said.rsplit(" ", 1)[1]
record("unknown server" in upload("SHA256:other") and not asked, "nor does one with another fingerprint")
record(upload(fp) == "", "accepted once")
record({str(f.relative_to(far)) for f in far.rglob("*") if f.is_file()} == {str(f.relative_to(site.SITE)) for f in site.SITE.rglob("*") if f.is_file()}, "everything arrived, no .part left")
record(renames.index(f"poems/{OLD}.json") < renames.index("poems/plan.json") and renames[-1] == "index.php", "the poems before the plan, the page last")
record("model" not in (far / f"poems/{OLD}.json").read_text(), "only title and stanzas go out")
renames.clear()
record(upload() == "" and not renames, "nothing new, nothing sent")
write(OLD, NEW)
record(upload() == "" and renames == [f"poems/{NEW}.json", "poems/plan.json", "poems/index.json"], "a new poem: three files", str(renames))
(far / "poems/foreign.txt").write_text("x")
write(NEW)
record(upload() == "" and not (far / f"poems/{OLD}.json").exists() and (far / "poems/foreign.txt").exists(), "a poem taken back is gone, other files stay")
site.reset()
record(upload() == "" and json.loads((far / "poems/plan.json").read_text())["slots"] == [] and not list((far / "poems").glob("2*.json")), "back to nothing: no poem over there, an empty plan")
record([f.name for f in (tmp / "out/archive").rglob("2*.json")] == [f"{NEW}.json"], "the poems are kept here")
write("20270101-000009")
upload()
first = json.loads((far / "poems/plan.json").read_text())["slots"][0]
record(first["name"] == "20270101-000009" and 5000 < first["at"] - time.time() * 1000 <= 20000, "the first one after silence starts when it is there")
good = site.ENV_FILE.read_text()
site.ENV_FILE.write_text(good.replace("=secret", "=wrong"))
threading.Thread(target=site.watch, args=(0.1, 0.5), daemon=True).start()


def comes(name, seconds=8):
    end = time.time() + seconds
    while time.time() < end and not (far / f"poems/{name}.json").exists():
        time.sleep(0.1)
    return (far / f"poems/{name}.json").exists()


write("20270101-000009", "20270101-010009")
record(not comes("20270101-010009", 2), "the watcher: a wrong password brings nothing over")
site.ENV_FILE.write_text(good)
record(comes("20270101-010009"), "and it tries again by itself")
time.sleep(1)
write("20270101-000009", "20270101-010009", "20270101-020009")
record(comes("20270101-020009"), "a new poem goes over by itself")
time.sleep(1)
renames.clear()
time.sleep(1)
record(not renames, "and then it is quiet")
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
