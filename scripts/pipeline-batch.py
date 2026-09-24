#!/usr/bin/env python3
"""pipeline-batch — run one flow once per line of a text file (the batch caller).

Batch in mora02 is not a loop inside a flow but one flow started many times:
script-runner's POST /pipeline/run-batch takes a flow name and a list of
argument sets, answers at once with a batch id, and works the runs off one
after the other in the background (one GPU). Every run is an ordinary run with
its own log, marked ``batch i/n``; the Runs view and ``pipelog list`` show the
mark. Until now nothing but the tests called that endpoint - this is the CLI.

    scripts/pipeline-batch.py run --flow image-batch --prompts prompts.txt
    scripts/pipeline-batch.py run --flow image-batch --prompts prompts.txt \\
        --set flow=epic --set format=portrait --limit 2 --watch
    scripts/pipeline-batch.py status <batch_id> [--watch]
    scripts/pipeline-batch.py collect <batch_id> [--into DIR]

Two file shapes. A ``.txt`` holds one value per line; blank lines and lines
starting with ``#`` are skipped. A ``.md`` holds one section per value: a
``## name`` heading followed by a fenced code block with the text - the shape
a prompt sheet has. Fenced blocks before the first heading (shared suffixes,
negative prompts) are ignored, and the heading travels as the ``subject``
argument, which the Runs view prints on the card. Either way the text becomes
the argument named by ``--arg`` (default ``prompt``); ``--set key=value`` adds
the same fixed argument to every set. ``--limit N`` sends only the first N
values - a rehearsal before the real batch. ``--dry-run`` prints the sets and
sends nothing.

``collect`` gathers what the finished runs produced into one folder, each
file named after its label (``tf_aw_a.png``) rather than the store's
timestamp name, plus a ``manifest.json`` saying which run and which ref each
file came from. The names come from the sheet, so the sheet's reader is
where the naming belongs - the ops keep their own file names. ``--collect``
on ``run`` or ``status`` does the same as soon as the batch finishes.
Default folder: output/_default/batch/<batch_id>/ on the host. The files
are fetched over nginx (MORA02_NGINX_URL, default http://127.0.0.1:8092),
so the script needs no knowledge of the stores' mounts.

Talks to script-runner directly (SCRIPT_RUNNER_URL, default
http://127.0.0.1:8096), like pipelog and scheduled-publish do: the batch
endpoint files a run that pauses at a gate into the Pilot inbox by itself.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RUNNER = os.environ.get("SCRIPT_RUNNER_URL", "http://127.0.0.1:8096").rstrip("/")
NGINX = os.environ.get("MORA02_NGINX_URL", "http://127.0.0.1:8092").rstrip("/")
REPO = Path(__file__).resolve().parent.parent
COLLECT_ROOT = REPO / "output" / "_default" / "batch"
POLL_SECONDS = 10


def _http(method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{RUNNER}{path}", data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except ValueError:
            pass
        sys.exit(f"script-runner answered HTTP {e.code} on {path}: {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"script-runner not reachable at {RUNNER}: {e.reason}")


def _read_lines(path: Path) -> list[tuple[str | None, str]]:
    """A .txt file's values: one per line, blanks and ``#`` comments dropped."""
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append((None, line))
    return lines


def _read_markdown(path: Path) -> list[tuple[str | None, str]]:
    """A .md prompt sheet: ``## name`` + the first fenced block under it."""
    items: list[tuple[str | None, str]] = []
    name: str | None = None
    fence: list[str] | None = None
    taken = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if fence is None and line.startswith("## "):
            name, taken = line[3:].strip(), False
            continue
        if line.startswith("```"):
            if fence is None:
                fence = []
            else:
                text = " ".join(part.strip() for part in fence if part.strip())
                if name is not None and not taken and text:
                    items.append((name, text))
                    taken = True
                fence = None
            continue
        if fence is not None:
            fence.append(line)
    return items


def _read_values(path: Path) -> list[tuple[str | None, str]]:
    """(label, text) pairs from the file, by its suffix; the label may be None."""
    if not path.is_file():
        sys.exit(f"no such file: {path}")
    return _read_markdown(path) if path.suffix.lower() == ".md" else _read_lines(path)


def _fixed_args(pairs: list[str]) -> dict[str, str]:
    fixed: dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            sys.exit(f"--set expects key=value, got {pair!r}")
        k, v = pair.split("=", 1)
        fixed[k.strip()] = v
    return fixed


def _final_step(run_id: str) -> dict:
    """The run's last finished step (its ``out`` ref and nginx ``url``), or {}."""
    detail = _http("GET", f"/pipeline/run/{run_id}", timeout=30)
    for st in reversed(detail.get("steps", [])):
        if st.get("status") == "ok":
            return st
    return {}


def _final_out(run_id: str) -> str:
    """What the run's last finished step produced (an asset ref or a text)."""
    st = _final_step(run_id)
    return str(st.get("url") or st.get("out") or "")


def _safe_name(label: str) -> str:
    """A label as a file stem: letters, digits, dash, underscore, dot."""
    keep = "".join(c if c.isalnum() or c in "-_." else "_" for c in label.strip())
    return keep.strip("._") or "unnamed"


def _fetch(url: str, dest: Path) -> None:
    """Download one asset over nginx; the URL's host is replaced by NGINX so the
    same path works from the host, whatever name the run recorded."""
    path = url.split("://", 1)[-1].split("/", 1)[-1] if "://" in url else url.lstrip("/")
    try:
        with urllib.request.urlopen(f"{NGINX}/{path}", timeout=120) as r:
            dest.write_bytes(r.read())
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        raise RuntimeError(f"fetch {NGINX}/{path}: {e}") from e


def _collect(batch_id: str, into: Path | None) -> int:
    """Copy each finished run's final output to ``<into>/<label>.<ext>``."""
    status = _status(batch_id)
    folder = into or (COLLECT_ROOT / batch_id)
    folder.mkdir(parents=True, exist_ok=True)
    size = status.get("size") or 0
    manifest: list[dict] = []
    got = missed = 0
    for r in status.get("runs", []):
        args = r.get("args") or {}
        label = str(args.get("subject") or f"{r.get('index'):02d}")
        run_id = r.get("run_id")
        if r.get("result") != "ok" or not run_id:
            print(f"  {r.get('index')}/{size}  {label:12}  skipped ({'error' if r.get('error') else r.get('result') or 'not finished'})")
            missed += 1
            continue
        st = _final_step(run_id)
        url, out = st.get("url"), st.get("out")
        if not url:
            print(f"  {r.get('index')}/{size}  {label:12}  skipped (last step left no file: {out!r})")
            missed += 1
            continue
        ext = Path(url.split("?", 1)[0]).suffix or ".png"
        dest = folder / f"{_safe_name(label)}{ext}"
        try:
            _fetch(url, dest)
        except RuntimeError as e:
            print(f"  {r.get('index')}/{size}  {label:12}  FAILED {e}")
            missed += 1
            continue
        got += 1
        print(f"  {r.get('index')}/{size}  {label:12}  {dest.name}")
        manifest.append({"file": dest.name, "label": label, "run_id": run_id, "ref": out,
                         "step": st.get("step_id"), "args": args})
    (folder / "manifest.json").write_text(
        json.dumps({"batch_id": batch_id, "pipeline": status.get("pipeline"),
                    "files": manifest}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"collected {got} of {size} into {folder}" + (f" ({missed} skipped)" if missed else ""))
    return 1 if missed else 0


def _status(batch_id: str) -> dict:
    """The batch's status; an id nobody ever started answers empty, not 404 -
    the route rebuilds pre-index batches from the logs and finds nothing."""
    status = _http("GET", f"/pipeline/batch/{batch_id}", timeout=30)
    if not status.get("size") and not status.get("runs"):
        sys.exit(f"no batch {batch_id!r} known to script-runner")
    return status


def _print_status(status: dict, with_outputs: bool) -> None:
    size = status.get("size") or 0
    print(f"batch {status.get('batch_id')}  flow {status.get('pipeline')}  "
          f"{status.get('done', 0)}/{size} ok  {status.get('failed', 0)} failed  "
          f"{status.get('paused', 0)} paused  "
          f"{'finished' if status.get('finished') else 'running'}")
    for r in status.get("runs", []):
        fate = "error" if r.get("error") else (
            "paused" if r.get("paused") else (
                "failed" if r.get("failed") else (r.get("result") or "running")))
        args = r.get("args") or {}
        first = args.get("subject") or (next(iter(args.values()), "") if args else "")
        line = f"  {r.get('index')}/{size}  {fate:8}  {r.get('run_id') or '-':28}  {str(first)[:60]}"
        if r.get("error"):
            line += f"\n        {r['error']}"
        elif with_outputs and fate == "ok" and r.get("run_id"):
            line += f"\n        {_final_out(r['run_id'])}"
        print(line)


def _watch(batch_id: str, with_outputs: bool, collect_into: "Path | None | bool" = False) -> int:
    """Poll until the batch index says finished; print the final table once.
    ``collect_into``: False = do not collect; None = default folder; a Path."""
    last = None
    while True:
        status = _status(batch_id)
        brief = (status.get("started"), status.get("done"), status.get("failed"), status.get("paused"))
        if brief != last:
            print(f"  started {brief[0]}/{status.get('size')}  ok {brief[1]}  "
                  f"failed {brief[2]}  paused {brief[3]}", flush=True)
            last = brief
        if status.get("finished"):
            print()
            _print_status(status, with_outputs)
            rc = 1 if status.get("failed") else 0
            if collect_into is not False:
                print()
                rc = _collect(batch_id, collect_into) or rc
            return rc
        time.sleep(POLL_SECONDS)


def _collect_target(args) -> "Path | None | bool":
    """What --collect asked for: absent = False, bare = None (default), or a Path."""
    if getattr(args, "collect", False) is False:
        return False
    return Path(args.collect) if args.collect else None


def cmd_run(args) -> int:
    values = _read_values(Path(args.prompts))
    if not values:
        sys.exit(f"{args.prompts} holds no values (.txt: one per line; .md: '## name' + fenced block)")
    if args.limit:
        values = values[: args.limit]
    fixed = _fixed_args(args.set or [])
    arg_sets = []
    for label, text in values:
        one = {**fixed, args.arg: text}
        if label:
            one.setdefault("subject", label)
        arg_sets.append(one)
    print(f"{len(arg_sets)} runs of {args.flow!r}, argument {args.arg!r} from {args.prompts}"
          + (f", fixed {fixed}" if fixed else ""))
    if args.dry_run:
        for i, s in enumerate(arg_sets, 1):
            print(f"  {i}/{len(arg_sets)}  {json.dumps(s, ensure_ascii=False)}")
        print("dry run - nothing sent")
        return 0
    res = _http("POST", "/pipeline/run-batch",
                {"name": args.flow, "arg_sets": arg_sets, "trigger": "manual"})
    bid = res.get("batch_id")
    print(f"started: batch {bid} ({res.get('size')} runs)")
    print(f"  status: scripts/pipeline-batch.py status {bid}")
    if args.watch or args.collect is not False:
        return _watch(bid, with_outputs=True, collect_into=_collect_target(args))
    return 0


def cmd_status(args) -> int:
    if args.watch or args.collect is not False:
        return _watch(args.batch_id, with_outputs=True, collect_into=_collect_target(args))
    status = _status(args.batch_id)
    if args.json:
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0
    _print_status(status, with_outputs=True)
    return 0


def cmd_collect(args) -> int:
    return _collect(args.batch_id, Path(args.into) if args.into else None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="start one run per line of a file")
    p_run.add_argument("--flow", required=True, help="flow name from the library")
    p_run.add_argument("--prompts", required=True, help="text file, one value per line")
    p_run.add_argument("--arg", default="prompt", help="argument the line goes into (default: prompt)")
    p_run.add_argument("--set", action="append", metavar="KEY=VALUE",
                       help="fixed argument for every run; repeatable")
    p_run.add_argument("--limit", type=int, help="send only the first N lines")
    p_run.add_argument("--dry-run", action="store_true", help="print the sets, send nothing")
    p_run.add_argument("--watch", action="store_true", help="stay and poll until the batch is finished")
    p_run.add_argument("--collect", nargs="?", const="", default=False, metavar="DIR",
                       help="when finished, gather the outputs by label (implies --watch); "
                            "DIR defaults to output/_default/batch/<batch_id>/")
    p_run.set_defaults(func=cmd_run)
    p_st = sub.add_parser("status", help="how far a batch got")
    p_st.add_argument("batch_id")
    p_st.add_argument("--watch", action="store_true", help="poll until finished")
    p_st.add_argument("--collect", nargs="?", const="", default=False, metavar="DIR",
                      help="when finished, gather the outputs by label (implies --watch)")
    p_st.add_argument("--json", action="store_true", help="raw status")
    p_st.set_defaults(func=cmd_status)
    p_co = sub.add_parser("collect", help="gather a finished batch's outputs by label")
    p_co.add_argument("batch_id")
    p_co.add_argument("--into", metavar="DIR", help="target folder (default output/_default/batch/<batch_id>/)")
    p_co.set_defaults(func=cmd_collect)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
