"""The titles people give to assets: one JSON file, {path: title}.

A file is named by the machine (img_00231_.png) and that name is its identity: flows,
references and links use it, so it is never changed. The title lies beside it, by the path
the web server shows the file under, on the pilot's durable folder like the inbox.
"""

import json
import os
from pathlib import Path
from threading import Lock

LONGEST = 200
# where assets are served from; a title is kept for nothing else
PREFIXES = ("/comfyui/wip/", "/comfyui-wip/", "/tool-assets/", "/script-bot-assets/", "/pixeltext/")
_PATH = Path(os.environ.get("PILOT_TITLES_PATH", "/chathistory/asset-titles.json"))
_lock = Lock()


def path_ok(path) -> bool:
    return (isinstance(path, str) and len(path) <= 1000 and path.startswith(PREFIXES)
            and not path.endswith("/") and ".." not in path.split("/") and path.isprintable())


def _load() -> dict[str, str]:
    """No file yet means no titles. A file that cannot be read raises: taken for empty, the
    next save would write over every title in it."""
    try:
        return json.loads(_PATH.read_text())
    except FileNotFoundError:
        return {}


def all_titles() -> dict[str, str]:
    with _lock:
        return _load()


def put(path: str, title: str) -> str:
    """Keep a title; an empty one takes it away. Returns what is kept."""
    title = " ".join(str(title or "").split())[:LONGEST]
    with _lock:
        titles = _load()
        if titles.get(path, "") == title:
            return title
        if title:
            titles[path] = title
        else:
            titles.pop(path, None)
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        aside = _PATH.with_suffix(".tmp")   # never a half-written file
        aside.write_text(json.dumps(titles, ensure_ascii=False, indent=1))
        aside.replace(_PATH)
    return title
