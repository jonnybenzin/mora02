#!/usr/bin/env python3
"""A stock search hands on pictures, and every step after it can take them.

Offline: Pexels and Pixabay are a mock transport. Until 2026-12-26 the search
handed on the addresses as JSON, and a flow that searched for pictures ended
with text.

  - one image ref per line, the files in the stock store, the makers in the log
  - a photo that does not come is named, the others go on; none at all is an error
  - a step that names several inputs gets every picture, a parameter the first
  - the run view gives one address per picture, the archive copies them all
  - a notice sends every picture and passes all of them on

    bash tests/script-runner/run-all.sh
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "lib" / "mora02_core" / "src"))
sys.path.insert(0, str(REPO / "apps" / "script-runner" / "app"))

# python-multipart stub, as in the sibling suites: the upload route needs the
# package at import time and this python may not have it.
_mp = types.ModuleType("python_multipart")
_mp.__version__ = "0.0.20"
_sub = types.ModuleType("python_multipart.multipart")
for _n in ("MultiPartParser", "QuerystringParser", "FormParser", "MultipartPart",
           "File", "Field"):
    setattr(_sub, _n, type(_n, (), {}))
_sub.parse_options_header = lambda *a, **k: (b"", {})
_mp.multipart = _sub
sys.modules.setdefault("python_multipart", _mp)
sys.modules.setdefault("python_multipart.multipart", _sub)

DATA = Path(tempfile.mkdtemp(prefix="sr-execlog-"))
LOGS = DATA / "logs"
STORE = DATA / "comfyui"
STORE.mkdir(parents=True)
os.environ["MORA02_SCRIPT_RUNNER_DATA"] = str(DATA)
os.environ["MORA02_PIPELINE_LOG_DIR"] = str(LOGS)
os.environ["MORA02_PIPELINE_BUCKET_DIR"] = str(DATA / "bucket")
os.environ["MORA02_PIPELINE_WORKSPACE"] = str(DATA / "workspace")
os.environ["MORA02_ASSET_STORE_COMFYUI"] = str(STORE)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mora02_core.pipeline import runbucket, runlog  # noqa: E402
from mora02_core.pipeline.spec import compile_to_lobster  # noqa: E402

import httpx  # noqa: E402
import steps  # noqa: E402

results: list[tuple[str, str, str]] = []
STOCK = Path(tempfile.mkdtemp(prefix="stock-"))
os.environ["MORA02_ASSET_STORE_STOCK"] = str(STOCK)
steps.PEXELS_API_KEY = steps.PIXABAY_API_KEY = "test"
GONE: set[str] = set()
HITS = 3
ASKED: list[str] = []


def record(ok: bool, subject: str, detail: str = "") -> None:
    results.append(("ok" if ok else "FAIL", subject, detail))


def _net(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    ASKED.append(url)
    if "api.pexels.com" in url:
        n = min(HITS, int(request.url.params["per_page"]))
        return httpx.Response(200, json={"photos": [
            {"id": i, "src": {"original": f"https://img.test/{i}.jpeg", "medium": ""}, "photographer": f"P{i}"} for i in range(1, n + 1)]})
    if "pixabay.com" in url:
        return httpx.Response(200, json={"hits": [
            {"id": i, "largeImageURL": f"https://img.test/{i}.jpeg", "user": f"U{i}"} for i in range(1, int(request.url.params["per_page"]) + 1)]})
    name = url.rsplit("/", 1)[-1]
    if name in GONE:
        return httpx.Response(404)
    return httpx.Response(200, content=b"JPG" + name.encode(), headers={"content-type": "image/jpeg"})


_client = httpx.AsyncClient


def _mocked(*a, **kw):
    kw["transport"] = httpx.MockTransport(_net)
    return _client(*a, **kw)


def main_() -> int:
    global HITS
    client = TestClient(main.app)
    steps.httpx = types.SimpleNamespace(**{**vars(httpx), "AsyncClient": _mocked})
    refs = [f"asset://stock/stock_pexels_{i}.jpg" for i in (1, 2, 3)]
    rid = "20261226_100000_stock001"

    def step(op, query="", body=""):
        return client.post(f"/pipeline/step/{op}?run_id={rid}&{query}", content=body)

    r = step("stock.search", "step_id=hits&query=beach&count=3")
    d = r.json()
    record(r.status_code == 200 and d["type"] == "image" and d["out"].split("\n") == refs, "one image ref per hit", str(d)[:90])
    record(all((STOCK / f"stock_pexels_{i}.jpg").read_bytes().startswith(b"JPG") for i in (1, 2, 3)), "the files are in the store")
    ev = [e for e in _events(rid) if e.get("kind") == "step"][-1]
    record([p["photographer"] for p in ev["photos"]] == ["P1", "P2", "P3"] and ev["out_file"]["bytes"] > 0,
           "the log names who took them", str(ev.get("photos"))[:80])

    view = client.get(f"/pipeline/run/{rid}").json()["steps"][0]
    record(len(view["urls"]) == 3 and view["url"] == view["urls"][0] and "\n" not in view["url"], "the run view has one address each", str(view["urls"])[:90])
    m = client.post(f"/pipeline/run/{rid}/archive").json()
    record(sum(f.get("file", "").endswith(".jpg") for f in m["files"]) == 3 and m["missing"] == 0, "the archive copies all of them")

    seen: list = []

    async def spy(inputs, params):
        seen.append((inputs, params))
        return {"out": "x", "type": "text"}
    steps._PIPELINE_STEPS["test.spy"] = spy
    runbucket.put(rid, "word", "two\nlines")
    r = step("test.spy", "step_id=s&__collect=hits,word&__ref_image=hits&__ref_text=word")
    record(bool(seen) and seen[0][0] == refs + ["two\nlines"], "a step with several inputs gets every picture, a text stays whole", str(seen)[:120] or r.text)
    record(bool(seen) and seen[0][1]["image"] == refs[0] and seen[0][1]["text"] == "two\nlines", "a parameter gets the first")

    sent: list = []

    async def fake_notify(channel, target, message, **kw):
        sent.append((message, Path(kw["media"]).name))
    steps.notify = fake_notify
    r = step("notify", "step_id=n&target=me&message=look", "\n".join(refs))
    record(r.json().get("out", "").split("\n") == refs, "a notice passes all pictures on", r.text[:90])
    record(sent == [("look", "stock_pexels_1.jpg"), ("", "stock_pexels_2.jpg"), ("", "stock_pexels_3.jpg")], "and sends each, the words once", str(sent)[:90])

    GONE.add("2.jpeg")
    d = step("stock.search", "step_id=h2&query=beach&count=3").json()
    record(d["out"].split("\n") == [refs[0], refs[2]] and d["log"]["missed"][0].startswith("2:"), "a photo that does not come is named, the rest goes on", str(d["log"].get("missed")))
    GONE.update({"1.jpeg", "3.jpeg"})
    r = step("stock.search", "step_id=h3&query=beach")
    record(r.status_code == 400 and "could be downloaded" in r.text, "none at all is an error", r.text[:90])
    GONE.clear()
    HITS = 0
    r = step("stock.search", "step_id=h4&query=qqqq")
    record(r.status_code == 400 and "no photo for" in r.text, "no hit is an error that says so", r.text[:90])
    r = step("stock.search", "step_id=h5&query=a&count=50")
    record(r.status_code == 400 and "1..20" in r.text, "fifty photos at once are refused", r.text[:90])
    d = step("stock.search", "step_id=h6&query=a&source=pixabay&count=2").json()
    record(len(d["out"].split("\n")) == 2 and any("per_page=3" in u for u in ASKED), "two from Pixabay, which gives no fewer than three", d["out"][:80])
    d = step("stock.download", "step_id=dl&source=pexels&image_id=77&image_url=https://img.test/9.jpeg").json()
    record(d.get("out") == "asset://stock/stock_pexels_77.jpg", "a single download works as before", str(d)[:90])

    # the vocabulary knows it: the wire into a picture step compiles
    compile_to_lobster({"name": "stock-gif", "steps": [{"stock.search": {"id": "s", "query": "a"}}, {"gif.create": {"id": "g", "in": "s"}}]})
    record(True, "search then GIF compiles")

    width = max(len(s) for _, s, _ in results)
    for state, subject, detail in results:
        print(f"[ {state:4} ] {subject:<{width}}  {detail}")
    bad = sum(s == "FAIL" for s, _, _ in results)
    print(f"\n{len(results) - bad} passed, {bad} failed")
    return 1 if bad else 0


def _events(run_id: str) -> list[dict]:
    return runlog.read_events(run_id)


if __name__ == "__main__":
    raise SystemExit(main_())
