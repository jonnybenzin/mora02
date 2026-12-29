"""A pixel icon is a record, not a drawing: apps/pilot/ui/pixel/<name>.json.

The record holds the grid in its original size (one character a pixel) and the motion.
It is painted in the pixel lab and is the only place that says what the icon looks like.
Everything else is derived from it, never edited and never read back:

    the page      js/pixel-player.js plays the record
    the sprite    penpot-to-icons.py writes its still from the record
    Penpot        penpot-pix.py draws it as `ico / <name> / 1x` .. `4x`, `10x`

Penpot in turn is the only place that says where an icon stands and how large. This
module is the one reader of the record for the scripts above.
"""

import json
import os
import re

PIXEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "pilot", "ui", "pixel")
SIZE_NAME = re.compile(r"ico/([^/]+)/([1-9]\d*)x")   # `ico / loader / 2x`: a pixel of the grid is 2 px


def norm(name: str) -> str:
    return re.sub(r"\s*/\s*", "/", name or "").strip()


def load(name: str) -> dict | None:
    """The record of a name (or of a path ending in .json); None when there is none."""
    path = name if name.endswith(".json") else os.path.join(PIXEL, name + ".json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def grid(record: dict) -> tuple[int, int]:
    return record["grid"]["W"], record["grid"]["H"]


def runs(record: dict) -> list[tuple[int, int, int, int]]:
    """The picture at rest (the frame `rest`, else the first that is no state) as (x, y, length, ink): a row of ten pixels
    of one ink is one run, not ten."""
    frame = next((f for f in record["frames"] if f.get("name") == "rest"), None) \
        or next((f for f in record["frames"] if f.get("name") not in ("hover", "active", "open", "matching", "not-matching", "joined", "not-joined", "fan")), record["frames"][0])
    out = []
    for y, row in enumerate(frame["rows"]):
        x = 0
        while x < len(row):
            n = 1
            while x + n < len(row) and row[x + n] == row[x]:
                n += 1
            if row[x] not in ". ":
                out.append((x, y, n, 0 if row[x] == "#" else int(row[x], 36)))
            x += n
    return out


def cells(pieces) -> dict[tuple[int, int], int]:
    """{(x, y): ink} of runs: what is compared, however the rows were cut."""
    return {(x + i, y): ink for x, y, n, ink in pieces for i in range(n)}


def symbol(record: dict) -> tuple[str, str]:
    """(viewBox, elements) for the sprite: the grid itself, one unit a pixel."""
    w, h = grid(record)
    return f"0 0 {w} {h}", "".join(f'<rect x="{x}" y="{y}" width="{n}" height="1"/>' for x, y, n, _ in runs(record))
