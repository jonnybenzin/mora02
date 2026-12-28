"""The pixel animations on disk: pixel/<name>.json and pixel/index.json.

One owner for what an animation file must be and how it is put away. Two doors
lead here: the lab's SAVE button (pixel_routes.py) and scripts/pixel-add.py on
the host. Standard library only, because the script runs outside the container.
"""

import json
import os
import re
import time

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
RESERVED = {"index"}  # pixel/index.json is the list, not an animation
TRASH = ".trash"  # where a deleted animation goes, beside the living ones
PLAY = ("loop", "once", "random", "still")


def name_ok(name: str) -> bool:
    return bool(NAME.fullmatch(name)) and name not in RESERVED


def read_index(folder: str) -> dict:
    try:
        with open(os.path.join(folder, "index.json"), encoding="utf-8") as fh:
            ix = json.load(fh)
    except FileNotFoundError:
        ix = {}
    ix.setdefault("animations", [])
    ix.setdefault("use", {})
    return ix


def _write(path: str, data: dict) -> None:
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    new = not os.path.exists(path)
    # written in place, not renamed: an existing file keeps its owner
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if new and os.geteuid() == 0:
        # the container is root; a new file belongs to whoever owns the folder
        home = os.stat(os.path.dirname(path))
        os.chown(path, home.st_uid, home.st_gid)
        os.chmod(path, 0o664)


def write_index(folder: str, ix: dict) -> None:
    ix["animations"] = sorted(set(ix["animations"]))
    _write(os.path.join(folder, "index.json"), ix)


def check(data: dict) -> list[str]:
    """What keeps the data from being an animation the player can run."""
    wrong = []
    grid = data.get("grid") or {}
    w, h = grid.get("W"), grid.get("H")
    if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
        return ["grid: needs W and H, whole numbers above 0"]
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        return ["frames: needs at least one"]
    inks = data.get("inks") or []
    for i, frame in enumerate(frames):
        rows = frame.get("rows") if isinstance(frame, dict) else None
        if not isinstance(rows, list) or len(rows) != h or any(not isinstance(r, str) or len(r) != w for r in rows):
            wrong.append(f"frame {i + 1}: needs {h} rows of {w} characters")
            continue
        for row in rows:
            for ch in row:
                if ch in ".#":
                    continue
                if not re.match(r"[0-9a-z]", ch) or (inks and int(ch, 36) >= len(inks)):
                    wrong.append(f"frame {i + 1}: {ch!r} is no pixel ('.', '#' or the place of an ink)")
                    break
    if data.get("play", "loop") not in PLAY:
        wrong.append(f"play: one of {', '.join(PLAY)}")
    return wrong


def put(folder: str, name: str, data: dict, use: str | None = None) -> bool:
    """Write a checked animation and list it; True if it replaced one."""
    target = os.path.join(folder, name + ".json")
    replaced = os.path.exists(target)
    ix = read_index(folder)  # read first: a broken index stops this before anything is written
    data["name"] = name
    _write(target, data)
    ix["animations"].append(name)
    if use:
        ix["use"][use] = name
    write_index(folder, ix)
    return replaced


def plays_on(folder: str, name: str) -> list[str]:
    """The parts of the UI the index gives this animation to."""
    use = read_index(folder)["use"]
    return [sel for sel, n in use.items() if (n.get("name") if isinstance(n, dict) else n) == name]


def remove(folder: str, name: str) -> str:
    """Take an animation off the list and put its file into the trash; the file's name there."""
    ix = read_index(folder)  # read first, as in put
    trash = os.path.join(folder, TRASH)
    if not os.path.isdir(trash):
        os.mkdir(trash)
        if os.geteuid() == 0:
            home = os.stat(folder)
            os.chown(trash, home.st_uid, home.st_gid)
        os.chmod(trash, 0o775)
    kept = f"{name}_{time.strftime('%y%m%d-%H%M%S')}.json"
    os.replace(os.path.join(folder, name + ".json"), os.path.join(trash, kept))
    ix["animations"] = [n for n in ix["animations"] if n != name]
    write_index(folder, ix)
    return kept
