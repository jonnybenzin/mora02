#!/usr/bin/env python3
"""Make a Penpot file hold when a token is saved: no stale tokens, no unnoted overrides.

Why: saving ANY token in the editor makes Penpot (seen in 2.19.5) apply every token of
the file again and then bring the copies of every main it changed in line. Two states
of a layer do not survive that, and both look perfectly fine in the editor until then:

  stale token       a token stands on the layer, the layer holds another value (a row
                    in a footer with margin 0 and `space.020` still on it; a button with
                    column gap 0 under `space.016`). The next token save writes the
                    token's value: the row is 40 px in instead of 20.
  unnoted override  a copy holds a value of its own that Penpot's list of the copy's
                    overrides (`touched`) does not name. The editor writes that list
                    as the designer works; a value set through the API, or one that
                    survived an older sync, is not on it. The next time the main is
                    brought in line, the value is the main's again. The same goes for
                    a part swapped for another component without its `swap-slot` mark.

On 2026-12-19 17:46 the designer created one typography token; Penpot rewrote 13,500
layers in that one change, 239 rows fell back to their main's margin and width, and the
swapped options of 24 forms were built anew with the text "Label". Read from Penpot's
own change log (file_change), set off again on a copy of the file the day after.

What this does, and nothing else - no value a designer sees is changed:

  1. puts the token on the layer that says what it holds, where the token's family
     has exactly one such (`space.012` on a gap of 32 becomes `space.032`), and takes
     the stale token off where it has none (the value stays; the token field in
     Penpot then shows the number). Checked: margin, padding, gap, radius, width, height,
     least/most size, opacity, stroke width, fill and stroke colour. Typography and
     shadow tokens are composite and are not checked.
  2. adds the missing mark to `touched` for a copy that differs from its main in
     size, sizing, margin, padding, gap, alignment, constraints, visibility, fill,
     stroke, opacity or text, and the `swap-slot` mark for a swapped part.

    penpot-override-guard.py FILE                  show what would be done
    penpot-override-guard.py FILE --write          do it (a Penpot version is saved first)
    penpot-override-guard.py FILE --only tokens    one of the two steps: tokens | overrides
    penpot-override-guard.py FILE --under "comp / row"

It writes into component copies, like penpot-sizing-repair.py, and for the same reason
it may: nothing a layer shows is changed, a version is saved in Penpot before the
write, and every layer is read back in transit terms.

Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402

SIDES = "1234"
# attribute of a copy -> the name Penpot notes it under in `touched` (each one seen in
# the file as the editor wrote it; a group not seen there is not guessed at)
SAME_NAME = ("~:layout-item-margin", "~:layout-padding", "~:layout-gap", "~:layout-item-h-sizing",
             "~:layout-item-v-sizing", "~:layout-item-align-self", "~:layout-item-min-w", "~:layout-item-max-w",
             "~:layout-justify-content", "~:layout-align-items", "~:layout-flex-dir", "~:layout-wrap-type",
             "~:layout-align-content")
# (a name is left out on purpose: a copy called `ico/plus` under a main since renamed
# `ico / plus` should take the main's name at the next sync, not keep its own for good)
GROUP = {"~:hidden": "~:visibility-group", "~:fills": "~:fill-group", "~:strokes": "~:stroke-group",
         "~:opacity": "~:layer-effects-group"}
TEXT_GROUPS = ("~:content-group", "~:text-content-text")
NOT_CHECKED = ("~:typography", "~:shadow", "~:text-decoration")


def bare(key):
    return key[2:] if isinstance(key, str) and key.startswith("~u") else key


def transit_layers(api, fid, tree=None) -> dict:
    """{layer id: (page id, page name, shape)} of every page, in transit terms."""
    data = P.transit_body(tree if tree is not None else api.file_transit(fid))["~:data"]
    out = {}
    for pid, page in P.transit_body(data["~:pages-index"]).items():
        page = P.transit_body(page)
        for key, shape in page["~:objects"].items():
            out[bare(key)] = (bare(pid), page.get("~:name"), P.transit_body(shape))
    return out


def number(value):
    try:
        return float(str(value).replace("px", "").strip())
    except (TypeError, ValueError):
        return None


def colour(value):
    """(#rrggbb, opacity) of a resolved colour token; None where it is not a plain colour."""
    text = str(value).strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{6})([0-9a-f]{2})?", text)
    if m:
        return "#" + m.group(1), round(int(m.group(2), 16) / 255, 2) if m.group(2) else 1.0
    m = re.fullmatch(r"#([0-9a-f])([0-9a-f])([0-9a-f])", text)
    if m:
        return "#" + "".join(c * 2 for c in m.groups()), 1.0
    m = re.fullmatch(r"rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)(?:[ ,/]+([\d.]+%?))?\s*\)", text)
    if m:
        alpha = m.group(4)
        alpha = 1.0 if alpha is None else (float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha))
        return "#%02x%02x%02x" % tuple(int(m.group(i)) for i in (1, 2, 3)), round(alpha, 2)
    return None


def paint(entry, key):
    """(colour, opacity) of the first fill or stroke of a layer, None for a gradient or a picture."""
    if not entry or entry.get(f"~:{key}-color") is None:
        return None
    return str(entry[f"~:{key}-color"]).lower(), round(entry.get(f"~:{key}-opacity", 1) or 0, 2)


def held(shape: dict, parent: dict, key: str):
    """What the layer holds where the token `key` applies: (value, is it comparable).

    Not comparable means: Penpot cannot apply the token there either (a margin on a
    layer that stands in no layout), so nothing is stale."""
    k = key[2:]
    if k[0] == "m" and k[1:] in SIDES and len(k) == 2:
        return (shape.get("~:layout-item-margin") or {}).get(key) or 0, bool(parent.get("~:layout"))
    if k[0] == "p" and k[1:] in SIDES and len(k) == 2:
        return (shape.get("~:layout-padding") or {}).get(key) or 0, bool(shape.get("~:layout"))
    if k in ("row-gap", "column-gap"):
        return (shape.get("~:layout-gap") or {}).get(key) or 0, bool(shape.get("~:layout"))
    if k[0] == "r" and k[1:] in SIDES and len(k) == 2:
        return shape.get(key) or 0, True
    if k in ("width", "height"):
        return shape.get(key), shape.get(key) is not None
    if k.startswith("layout-item-m"):
        return shape.get(key), shape.get(key) is not None
    if k == "opacity":
        return 1 if shape.get(key) is None else shape.get(key), True
    if k.startswith("stroke-width"):
        strokes = shape.get("~:strokes") or []
        return (strokes[0].get("~:stroke-width"), True) if strokes else (None, False)
    if k == "fill":
        fills = shape.get("~:fills") or []
        # the colour of a text lives in its content, not in `fills`
        return (paint(fills[0], "fill"), True) if fills and shape.get("~:type") != "~:text" else (None, False)
    if k == "stroke-color":
        strokes = shape.get("~:strokes") or []
        return (paint(strokes[0], "stroke"), True) if strokes else (None, False)
    return None, False


def stale_tokens(layers: dict, tokens: dict, under: str, paths: dict) -> tuple[list, collections.Counter]:
    """[(layer id, {token key: (token, its value, what the layer holds)})], and what was not checked."""
    worth = {}

    def value(name):
        if name not in worth:
            try:
                worth[name] = P.resolve(tokens[name]["$value"], tokens)
            except (KeyError, TypeError, ValueError):
                worth[name] = None
        return worth[name]

    families = collections.defaultdict(list)   # `space.` -> its tokens
    for name in tokens:
        families[name.rsplit(".", 1)[0]].append(name)

    def sibling(name, key, here):
        """The one token of the same family that says what the layer holds (`space.012`
        on a gap of 32 -> `space.032`): the layer keeps its value AND a token. None where
        the family has no such token, or more than one."""
        fits = []
        for other in families[name.rsplit(".", 1)[0]]:
            said = value(other)
            if said is None or tokens[other].get("$type") != tokens[name].get("$type"):
                continue
            if key[2:] in ("fill", "stroke-color"):
                if colour(said) == here:
                    fits.append(other)
            elif number(said) is not None and abs(number(said) - float(here)) < 0.01:
                fits.append(other)
        return fits[0] if len(fits) == 1 else None

    out, skipped = [], collections.Counter()
    for lid, (_, _, shape) in layers.items():
        applied = shape.get("~:applied-tokens")
        if not applied or (paths.get(lid, "").startswith("\x00") or not paths.get(lid, "").startswith(under)):
            continue
        parent = layers.get(bare(shape.get("~:parent-id")), (None, None, {}))[2]
        off = {}
        for key, name in applied.items():
            if key in NOT_CHECKED:
                skipped[key[2:]] += 1
                continue
            here, comparable = held(shape, parent, key)
            said = value(name)
            if not comparable or said is None:
                continue
            if key[2:] in ("fill", "stroke-color"):
                want = colour(said)
                if want is None or here is None or want == here:
                    continue
            else:
                want = number(said)
                if want is None or here is None or abs(want - float(here)) < 0.01:
                    continue
            off[key] = (name, want, here, sibling(name, key, here))
        if off:
            out.append((lid, off))
    return out, skipped


def text_of(shape: dict) -> str:
    out = []

    def walk(node):
        if isinstance(node, dict):
            if "~:text" in node:
                out.append(str(node["~:text"]))
            for v in node.values():
                walk(v)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v)
    walk(shape.get("~:content"))
    return "".join(out)


def same(attr: str, mine, theirs) -> bool:
    """Do a copy and its main say the same, read the way Penpot lays it out."""
    if attr in ("~:layout-item-margin", "~:layout-padding", "~:layout-gap"):
        keys = set(mine or {}) | set(theirs or {})
        return all(((mine or {}).get(k) or 0) == ((theirs or {}).get(k) or 0) for k in keys)
    if attr in ("~:layout-item-h-sizing", "~:layout-item-v-sizing"):
        return (mine or "~:fix") == (theirs or "~:fix")
    if attr == "~:hidden":
        return bool(mine) == bool(theirs)
    if attr == "~:opacity":
        return (1 if mine is None else mine) == (1 if theirs is None else theirs)
    if attr in ("~:fills", "~:strokes"):
        def plain(items):   # an id is the paint's own, not what it looks like
            return [{k: v for k, v in (i or {}).items() if k != "~:id"} for i in (items or [])]
        return plain(mine) == plain(theirs)
    return mine == theirs


def unnoted(layers: dict, under: str, paths: dict) -> tuple[list, list[str]]:
    """[(layer id, marks to add, what differs)], and swaps that cannot be told apart."""
    out, unclear = [], []
    for lid, (_, _, shape) in layers.items():
        ref = shape.get("~:shape-ref")
        if not ref or (paths.get(lid, "").startswith("\x00") or not paths.get(lid, "").startswith(under)):
            continue
        main = layers.get(bare(ref), (None, None, None))[2]
        if main is None:
            continue
        touched = shape.get("~:touched")
        names = set(touched[2]) if touched else set()
        add, words = [], []
        for attr in SAME_NAME + tuple(GROUP):
            if attr in ("~:fills", "~:strokes") and shape.get("~:type") == "~:text":
                continue
            if attr == "~:layout-item-margin" and not layers.get(bare(shape.get("~:parent-id")), (0, 0, {}))[2].get("~:layout"):
                continue   # stands in no layout: holds no margin, differs from nothing
            mark = GROUP.get(attr, attr)
            if mark in names or same(attr, shape.get(attr), main.get(attr)):
                continue
            add.append(mark)
            words.append(attr[2:])
        # A copy laid out at another size than its main (a row 560 wide in a form, 460 in
        # its main) holds a geometry of its own. Without the mark, the next sync draws it
        # at the main's size and lays nothing out again: values right, drawing wrong
        # (token save of 2026-12-20 on the repaired file: 1,258 layers in 40 frames).
        if "~:geometry-group" not in names and any(
                isinstance(shape.get(k), (int, float)) and isinstance(main.get(k), (int, float))
                and abs(shape[k] - main[k]) > 0.5 for k in ("~:width", "~:height")):
            add.append("~:geometry-group")
            words.append("size")
        if "~:constraints-group" not in names and any(shape.get(k) != main.get(k) for k in ("~:constraints-h", "~:constraints-v")):
            add.append("~:constraints-group")
            words.append("constraints")
        if shape.get("~:type") == "~:text" and text_of(shape) != text_of(main) and not names & set(TEXT_GROUPS):
            add += list(TEXT_GROUPS)
            words.append("text")
        if add:
            out.append((lid, sorted(set(add)), words))

    # a part swapped for another component: its mark names the part of the main it stands for
    for lid, (_, _, shape) in layers.items():
        ref = shape.get("~:shape-ref")
        kids = [bare(k) for k in shape.get("~:shapes") or []]
        if not ref or not kids or (paths.get(lid, "").startswith("\x00") or not paths.get(lid, "").startswith(under)):
            continue
        main = layers.get(bare(ref), (None, None, None))[2]
        if main is None:
            continue
        theirs = [bare(k) for k in main.get("~:shapes") or []]
        refs = {bare(layers[k][2].get("~:shape-ref")) for k in kids if k in layers}
        free = [m for m in theirs if m not in refs]
        swapped = [k for k in kids if k in layers and layers[k][2].get("~:shape-ref")
                   and bare(layers[k][2]["~:shape-ref"]) not in theirs]
        for k in swapped:
            t = layers[k][2].get("~:touched")
            marks = [n for n in (t[2] if t else []) if n.startswith("~:swap-slot-")]
            if marks:
                slot = marks[0].split("swap-slot-")[1]
                if slot in free:
                    free.remove(slot)
        for k in swapped:
            t = layers[k][2].get("~:touched")
            if any(n.startswith("~:swap-slot-") for n in (t[2] if t else [])):
                continue
            if len(free) == 1:
                out.append((k, [f"~:swap-slot-{free.pop()}"], ["swap"]))
            elif len(kids) == len(theirs) and theirs[kids.index(k)] in free:
                # several parts swapped in one parent (both keys of a switch): a swap
                # stands where the part it replaced stood, so the place tells them apart
                slot = theirs[kids.index(k)]
                free.remove(slot)
                out.append((k, [f"~:swap-slot-{slot}"], ["swap"]))
            else:
                unclear.append(f"{paths.get(k, k)}: swapped, and {len(free)} parts of the main are free - not marked")
    merged = {}
    for lid, add, words in out:
        a, w = merged.setdefault(lid, ([], []))
        a += add
        w += words
    return [(lid, sorted(set(a)), w) for lid, (a, w) in merged.items()], unclear


def write_plan(api, fid, layers: dict, stale: list, notes: list) -> tuple[int, list]:
    """Write what stale_tokens() and unnoted() found; (revision, layers not as expected)."""
    plan = {}   # layer id -> [applied tokens or None, marks to add]
    for lid, off in stale:
        applied = dict(layers[lid][2]["~:applied-tokens"])
        for key, (*_, new) in off.items():
            if new:
                applied[key] = new
            else:
                applied.pop(key, None)
        plan[lid] = [applied, []]
    for lid, add, _ in notes:
        plan.setdefault(lid, [None, []])[1] = add
    changes, expect = [], {}
    for lid, (applied, add) in plan.items():
        pid, _, shape = layers[lid]
        ops = []
        if applied is not None:
            ops.append({"~:type": "~:set", "~:attr": "~:applied-tokens", "~:val": applied or None})
        touched = shape.get("~:touched")
        names = list(touched[2]) if touched else []
        want = sorted(set(names) | set(add))
        if shape.get("~:shape-ref") and (add or applied is not None):
            # said outright, also when it stays as it is: left unsaid, Penpot notes every
            # attribute set on a copy as an override of its own
            ops.append({"~:type": "~:set", "~:attr": "~:touched", "~:val": ("TAG", "set", want) if want else None})
        changes.append({"~:type": "~:mod-obj", "~:id": f"~u{lid}", "~:page-id": f"~u{pid}", "~:operations": ops})
        expect[lid] = (applied, want if shape.get("~:shape-ref") else None)
    revn = api.update_transit(fid, changes)
    after, bad = transit_layers(api, fid), []
    for lid, (applied, want) in expect.items():
        now = after[lid][2]
        wrong = applied is not None and (now.get("~:applied-tokens") or {}) != applied
        if want is not None:
            t = now.get("~:touched")
            wrong = wrong or sorted(t[2] if t else []) != want
        if wrong:
            bad.append(lid)
    return revn, bad


def settle(api, fid, tokens: dict | None = None, under: str = "") -> str:
    """For a script that has just written into the file (a form built, a face derived):
    put fitting tokens on and note the overrides it made, and say so in one line.

    Why: a builder sets a margin, swaps an option, sizes a row - through the API, which
    keeps none of the books the editor keeps. Left like that, the next token save takes
    the builder's work apart (2026-12-19). The builder calls this as its last step; the
    Penpot version it saved before its own write also covers this one."""
    layers = transit_layers(api, fid)
    paths = paths_of(layers)
    tokens = tokens if tokens is not None else P.token_lookup(api.file(fid))
    stale, _ = stale_tokens(layers, tokens, under, paths)
    notes, unclear = unnoted(layers, under, paths)
    if not stale and not notes:
        return "guard: nothing to note - tokens fit, overrides are on their lists"
    _, bad = write_plan(api, fid, layers, stale, notes)
    line = f"guard: {sum(len(off) for _, off in stale)} token(s) fitted, {len(notes)} override(s) noted"
    if unclear:
        line += f", {len(unclear)} swap(s) unclear (penpot-override-guard.py lists them)"
    return line + (f" - {len(bad)} NOT AS EXPECTED, run penpot-override-guard.py" if bad else "")


def paths_of(layers: dict) -> dict:
    """{layer id: `board / frame / ... / layer`}; a layer in a playground gets a path
    that starts with a NUL, so no caller's filter lets it through (a playground is a
    sketch: looked at, never compiled, never written to)."""
    paths = {}

    def path(lid):
        if lid not in paths:
            shape = layers[lid][2]
            up = bare(shape.get("~:parent-id"))
            if up == lid or up not in layers:
                paths[lid] = ""
            else:
                above = path(up)
                paths[lid] = f"{above} / {shape.get('~:name')}" if above else str(shape.get("~:name"))
        return paths[lid]
    for lid in layers:
        path(lid)
    for lid, where in paths.items():
        if "playground" in where.replace(" ", "").lower():
            paths[lid] = "\x00" + where
    return paths


REFERENCES = os.path.join(HERE, "..", "output", "_default", "gallery", "reference")
KEEP = 30   # full copies kept; one is about 9 MB


def save_reference(tree, ref: str) -> str:
    """Write the file as it is now, whole, next to the other references, and thin them out.

    Why: what Penpot throws away (a swapped part, a text) cannot be worked out from what
    is left. On 2026-12-20 the only full copy from before the damage was a version Penpot
    happened to hold, an hour and a half old. A copy per compile is never older than the
    last look at the drawing. Only copies this function wrote are thinned out (their name
    carries a time to the second); one put there by hand, or named as the good one, stays."""
    import datetime
    import glob
    import gzip
    import json
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ref).strip("-")
    revn = P.transit_body(tree).get("~:revn", 0)
    os.makedirs(REFERENCES, exist_ok=True)
    path = os.path.join(REFERENCES, f"{slug}_{datetime.datetime.now():%y%m%d-%H%M%S}-revn{revn}.transit.json.gz")
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write(json.dumps(tree))   # in one go: json.dump() writes in small pieces and takes twice as long
    good = ""
    try:
        with open(os.path.join(REFERENCES, f"{slug}.good"), encoding="utf-8") as fh:
            good = fh.read().strip()
    except FileNotFoundError:
        pass
    mine = sorted(f for f in glob.glob(os.path.join(REFERENCES, f"{slug}_*.transit.json.gz"))
                  if re.search(r"_\d{6}-\d{6}-revn\d+\.transit\.json\.gz$", f))
    for old in mine[:-KEEP]:
        if os.path.basename(old) != good:
            os.remove(old)
    return path


def compile_findings(api, ref: str, tokens: dict, most: int = 6) -> list[str]:
    """For the compiler (penpot-to-gallery.py): keep a full copy of the file, and word
    stale tokens and unnoted overrides as findings. A compile is the moment the drawing
    is read anyway; what is found here is found before a token save sets it off."""
    fid = api.resolve_file(ref)
    tree = api.file_transit(fid)
    save_reference(tree, ref)
    layers = transit_layers(api, fid, tree)
    paths = paths_of(layers)
    stale, _ = stale_tokens(layers, tokens, "", paths)
    notes, unclear = unnoted(layers, "", paths)
    out = []
    if stale:
        kinds = collections.Counter(re.sub(r"\d$", "", key[2:]) for _, off in stale for key in off)
        lid, off = stale[0]
        key, (name, want, here, _) = next(iter(off.items()))
        out.append(f"guard: {sum(len(o) for _, o in stale)} token(s) say another value than their layer holds "
                   f"({', '.join(f'{n} {k}' for k, n in kinds.most_common(most))}), e.g. {paths[lid]}: {key[2:]} is {here}, the token on it ({name}) says {want} "
                   f"- the next token save writes the token's value; scripts/penpot-override-guard.py {ref} lists them")
    if notes:
        kinds = collections.Counter(w for _, _, words in notes for w in words)
        out.append(f"guard: {len(notes)} cop(ies) hold a value of their own that is not on their list of overrides "
                   f"({', '.join(f'{n} {k}' for k, n in kinds.most_common(most))}), e.g. {paths[notes[0][0]]} - the next sync "
                   f"takes it away; scripts/penpot-override-guard.py {ref} lists them")
    if unclear:
        out.append(f"guard: {len(unclear)} swapped part(s) cannot be told apart, e.g. {unclear[0]}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Make a Penpot file hold when a token is saved.")
    ap.add_argument("file")
    ap.add_argument("--only", choices=("tokens", "overrides"), help="one of the two steps")
    ap.add_argument("--under", default="", help="only layers whose path starts with this")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    args = ap.parse_args()

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    layers = transit_layers(api, fid)
    tokens = P.token_lookup(api.file(fid))

    paths = paths_of(layers)

    def frame_of(lid):
        return " / ".join(paths[lid].split(" / ")[:5])

    stale, skipped = stale_tokens(layers, tokens, args.under, paths) if args.only != "overrides" else ([], collections.Counter())
    notes, unclear = unnoted(layers, args.under, paths) if args.only != "tokens" else ([], [])

    if args.only != "overrides":
        kinds = collections.Counter(re.sub(r"\d$", "", key[2:]) for _, off in stale for key in off)
        print(f"STALE TOKENS: {sum(len(off) for _, off in stale)} on {len(stale)} layer(s)")
        for kind, n in kinds.most_common():
            print(f"{n:>5}x {kind}")
        frames = collections.Counter(frame_of(lid) for lid, _ in stale)
        for frame, n in frames.most_common(12):
            print(f"{n:>5}  {frame}")
        fate = collections.Counter("the token that fits is put on" if new else "the token comes off" for _, off in stale for *_, new in off.values())
        for what, n in fate.most_common():
            print(f"{n:>5}x {what}")
        seen = set()
        for lid, off in stale:
            for k, (name, want, here, new) in off.items():
                kind = (k, name, str(here), new, re.sub(r"\s*\([^)]*\)", "", " / ".join(paths[lid].split(" / ")[-2:])))
                if kind in seen:
                    continue
                seen.add(kind)
                print(f"   {paths[lid]}\n         {k[2:]}: the layer holds {here}, the token on it ({name}) says {want}"
                      f" -> {'the token becomes ' + new if new else 'the token comes off'}; the layer stays {here}")
        if skipped:
            print("  not checked (composite): " + ", ".join(f"{n} {k}" for k, n in skipped.most_common()))
    if args.only != "tokens":
        kinds = collections.Counter(w for _, _, words in notes for w in words)
        print(f"\nUNNOTED OVERRIDES: {len(notes)} cop(ies) differ from their main without a mark")
        for kind, n in kinds.most_common():
            print(f"{n:>5}x {kind}")
        frames = collections.Counter(frame_of(lid) for lid, _, _ in notes)
        for frame, n in frames.most_common(12):
            print(f"{n:>5}  {frame}")
        for lid, _, words in notes[:8]:
            print(f"   {paths[lid]}\n         differs in: {', '.join(words)}")
        for line in unclear[:10]:
            print(f"   UNCLEAR {line}")
        if len(unclear) > 10:
            print(f"   ... and {len(unclear) - 10} more unclear swap(s)")
        print(f"UNCLEAR SWAPS: {len(unclear)}")

    if not stale and not notes:
        print("\nnothing to do: no stale token, no unnoted override")
        return 0
    if not args.write:
        print("\n[shown only] --write does it")
        return 0

    api.snapshot(fid, "before override guard")
    revn, bad = write_plan(api, fid, layers, stale, notes)
    for lid in bad:
        print(f"   NOT AS EXPECTED: {paths[lid]}")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(len(bad)) + ' NOT AS EXPECTED'}: "
          f"{len({lid for lid, _ in stale} | {lid for lid, _, _ in notes})} layers, revn {revn}.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
