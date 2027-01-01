"""Poems for the page that plays them as QR codes, one word after the other (js/poetry.js).

What is asked for in the chat is a brief: topic, form, language, style, each of them only if
somebody asked for it. This module keeps it and puts a poem into the folder the page reads.

How a poem is to be is never decided here: no form, no language, no tone, no length, not as a
default and not as something that is turned down. All that is said in the agent's prompt or in the
brief. Turned down is only what the page cannot show or what would do harm: nothing at all, a word
that fits into no code, and a word that opens something. Whoever scans a code opens what is in it,
so a word may never be an address, a number to call or a network to join.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

WORD_BYTES = 40     # what one code of the page holds for certain
# looked for word by word, for a code holds one word: @media, // and 01001101 open nothing
_LINK = re.compile(
    r"(?i)^[\"'(]*([a-z][a-z0-9+.-]*:\S|www\.)|://|\w@\w|\b[\w-]+\.(com|net|org|de|io|info|app|dev|me|ly|eu|xyz|shop|link|ru|cn)\b|\+\d[\d()/-]{6,}"
)
_NAME = re.compile(r"\d{8}-\d{6}")
BRIEF = ("topic", "form", "language", "style")


def read_brief(path: Path, now: datetime | None = None) -> dict:
    """What holds at this moment: the standing brief, and over it what was said for today only."""
    try:
        kept = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        kept = {}
    today = f"{now or datetime.now():%Y-%m-%d}"
    special = kept.get("today") or {}
    out = {**dict.fromkeys(BRIEF, ""), **(kept.get("standing") or {})}
    if special.get("day") == today:
        out.update({k: v for k, v in special.items() if k in BRIEF})
        out["only_today"] = sorted(k for k in special if k in BRIEF)
    return out


def change_brief(path: Path, changes: dict, only_today: bool = False, now: datetime | None = None) -> dict:
    """Set the fields given and leave the others. For today only, the standing brief stays as it is
    and holds again tomorrow. An empty text takes a wish back: the prompt decides."""
    path = Path(path)
    new = {k: re.sub(r"\s+", " ", str(v)).strip() for k, v in changes.items() if k in BRIEF and v is not None}
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        kept = {}
    today = f"{now or datetime.now():%Y-%m-%d}"
    special = kept.get("today") or {}
    if special.get("day") != today:
        special = {}
    if only_today:
        special = {**special, **new, "day": today}
    else:
        kept["standing"] = {**(kept.get("standing") or {}), **new}
        special = {k: v for k, v in special.items() if k not in new}   # the later word counts
    kept["today"] = special if set(special) & set(BRIEF) else {}
    path.parent.mkdir(parents=True, exist_ok=True)
    _put(path, kept)
    return read_brief(path, now)


def prompt(brief: dict) -> tuple[str, str]:
    """(system part, question) for a brief: what was asked for and how to answer, nothing about style."""
    system = "Answer with the title on the first line, an empty line, then the poem, an empty line between stanzas. No remarks."
    ask = "\n".join(["Write a poem.", *(f"{k.capitalize()}: {brief[k]}" for k in BRIEF if brief.get(k))])
    return system, ask


def parse(text: str) -> dict:
    """Title and stanzas out of a model's answer."""
    text = re.sub(r"(?s)<think>.*?</think>", "", text).replace("\r", "").strip()
    text = re.sub(r"[*_`]{1,3}|^#+ *", "", text, flags=re.M)
    text = text.replace("\u2014", " \u2014 ").replace("\u2013", " \u2013 ")
    blocks = [[re.sub(r"\s+", " ", ln).strip() for ln in b.split("\n") if ln.strip()] for b in re.split(r"\n\s*\n", text)]
    blocks = [b for b in blocks if b]
    if not blocks:
        return {"title": "", "stanzas": []}
    title = re.sub(r"(?i)^(title|titel)\s*:\s*", "", blocks[0].pop(0)).strip(" \"'\u201c\u201d\u201e")
    stanzas = [b for b in blocks if b]
    return {"title": title, "stanzas": stanzas}


def stanzas(text: str) -> list[list[str]]:
    """A poem as it was written, taken apart at its line ends and empty lines."""
    blocks = [[" ".join(ln.split()) for ln in b.split("\n") if ln.strip()] for b in re.split(r"\n\s*\n", text.replace("\r", ""))]
    return [b for b in blocks if b]


def problems(poem: dict) -> list[str]:
    """What keeps a poem from being shown, in words a model can act on."""
    lines = [ln for st in poem["stanzas"] for ln in st]
    wrong = [] if lines else ["there is no poem in it"]
    for w in " ".join([poem["title"], *lines]).split():
        if _LINK.search(w):
            wrong.append(f"an address or a number to call: {w!r}")
        if len(w.encode()) > WORD_BYTES:
            wrong.append(f"one word is too long for a code ({WORD_BYTES} bytes): {w!r}")
    return wrong


def names(folder: Path) -> list[str]:
    """The poems of a folder, the newest first."""
    return sorted((f.stem for f in Path(folder).glob("*.json") if _NAME.fullmatch(f.stem)), reverse=True)


def plain(poem: dict) -> str:
    """The poem as text, for whoever cannot see the codes: a screen reader, an assistant."""
    return "\n\n".join(filter(None, [poem["title"], *("\n".join(s) for s in poem["stanzas"]), poem.get("by") and f"poem written by: {poem['by']}"])) + "\n"


def _put(path: Path, data: object) -> None:
    """Whole or not at all: the page may read it at any moment. Text as it is, the rest as JSON."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=1))
    os.chmod(tmp, 0o664)
    if os.geteuid() == 0:  # the container is root: a file belongs to whoever owns its folder
        home = path.parent.stat()
        os.chown(tmp, home.st_uid, home.st_gid)
    os.replace(tmp, path)


def keep(folder: Path, poem: dict, now: datetime | None = None) -> str:
    """Write a poem and list it; its name is the time. Only what the page shows goes in,
    for the folder is public: title, stanzas and `by`, the model that wrote it. The brief stays here."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    at = now or datetime.now()
    newest = next(iter(names(folder)), "")
    if newest >= f"{at:%Y%m%d-%H%M%S}":   # two in a second, or the clock went back: the list sorts by name
        at = datetime.strptime(newest, "%Y%m%d-%H%M%S") + timedelta(seconds=1)
    name = f"{at:%Y%m%d-%H%M%S}"
    _put(folder / f"{name}.json", {k: poem[k] for k in ("title", "stanzas", "by") if k in poem and (k != "by" or poem[k])})
    _put(folder / "index.json", names(folder))
    _put(folder / "poem.txt", plain(poem))   # the newest one only
    return name
