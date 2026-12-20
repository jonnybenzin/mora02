#!/usr/bin/env python3
"""Set layers back that Penpot changed on its own, from a snapshot of the sizing watcher.

Why: Penpot changes layers nobody touched. Up to 2.19.x, switching a board or frame to
"Fit content" corrects the sizing of ALL its descendants instead of its direct children
(fixed upstream for 2.20 in penpot#13358); editing a main component flips layers in its
copies from Fill to Fix; and a row inside a copy loses the VALUE of its margin while the
spacing token stays on the layer, so the token field looks right and the row sits 20 px
off (2026-12-09). Nothing in the editor says so, and putting the layers back by hand ate
a quarter of the design time. The watcher (penpot-sizing-check.py) has kept what each
layer said before.

What it sets back, and nothing else - three kinds of damage, each with a mark that a
wanted change does not carry:

  Fill -> Fix     width or height the snapshot knows as Fill and the file holds as Fix,
                  where the layer stands in a layout (without one Fill cannot hold: a
                  main component lying on its board is Fix, and setting it so is a
                  correction, not damage)
  Fit -> Fix      the same from Fit, but only in a copy whose main still says Fit (in a
                  main or a plain frame, fixing a size is what a designer does)
  spacing lost    a margin or padding side that had a value and has none now, while the
                  same token still stands on that side
  margin behind   a row standing directly in a column (`col`) whose margin carries the
                  same token as its main but another value. Penpot's sync up to 2.17
                  handed a copy the main's token and not the main's value (seen
                  2026-12-09, margin only; fixed in 2.19.1, penpot#12851). Needs no
                  snapshot: the main component of the row is the witness.
  expander row    a row in an expander's `content` whose side margin is not 0 under
                  the token space.000. There the frame around the expander carries
                  the inset, for the header and the rows alike, so a row has none of
                  its own - and says so, value and token (user 2026-12-09, after a try
                  at the opposite). A row swapped into an expander arrives with its
                  main's 20 and is set to 0 by this. Needs no snapshot either.

  override lost   a copy that held a sizing, a margin or a padding of its own in the
                  snapshot and now holds exactly what its main says, token included,
                  while the main says what it said then. Penpot threw the copy's own
                  setting away (2026-12-20: about 270 layers over forms, command faces
                  and sidebars in one night, rows back at margin 20 / space.020, chips
                  and a textarea back at a fixed height). A main that was changed on
                  purpose says something else than in the snapshot: its copies follow
                  it and are left alone. A main that is itself set back in this run
                  counts as unchanged, so damage that ran down a chain of copies
                  (primitive -> row -> form) is set back on every level.

Every other change since the snapshot is listed as "taken as yours" and left alone.

The reference is the GOOD snapshot: the state somebody looked at and accepted (--accept).
It does not move on its own - a damage nobody noticed must not become the new truth.

This writes into component copies, which the project's rule for API writes forbids as a
habit (CLAUDE.md, Penpot-Writes 2). It is the one exception, and why it is safe: a layer
only ever gets back a value it had in a snapshot, a snapshot is taken in Penpot before
every write, and every write is read back in transit terms. The editor's own way back,
"Reset overrides", also throws away the names and texts a copy carries.

Usage:
  penpot-sizing-repair.py FILE                     show: damage / taken as yours, since the good snapshot
  penpot-sizing-repair.py FILE --write             set the damage back
  penpot-sizing-repair.py FILE --accept            the file as it is now becomes the good snapshot
  penpot-sizing-repair.py FILE --from SNAPSHOT     compare with another snapshot than the good one
  penpot-sizing-repair.py FILE --under "comp / vocab / body / content / vocab.target.large" [--write]

SNAPSHOT is a file name under output/_default/gallery/sizing/ (or a path).
Setup and auth: see penpot_api.py.
"""

import argparse
import collections
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import penpot_api as P  # noqa: E402

_spec = importlib.util.spec_from_file_location("sizing_check", os.path.join(HERE, "penpot-sizing-check.py"))
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)

SNAPSHOTS = W.OUT
AXES = (("layoutItemHSizing", "~:layout-item-h-sizing", "width"), ("layoutItemVSizing", "~:layout-item-v-sizing", "height"))
MAPS = {"m": ("~:layout-item-margin", "margin"), "p": ("~:layout-padding", "padding")}


def good_file(file_slug: str) -> str:
    return os.path.join(SNAPSHOTS, f"{file_slug}.good")


def good_snapshot(file_slug: str) -> str | None:
    try:
        with open(good_file(file_slug), encoding="utf-8") as fh:
            path = os.path.join(SNAPSHOTS, fh.read().strip())
    except FileNotFoundError:
        return None
    return path if os.path.exists(path) else None


def transit_layers(api, fid) -> dict:
    """{layer id: (page id, shape)} of every page, in transit terms, from one read."""
    data = P.transit_body(api.file_transit(fid))["~:data"]
    out = {}
    for pid, page in P.transit_body(data["~:pages-index"]).items():
        for key, shape in P.transit_body(page)["~:objects"].items():
            out[key[2:] if key.startswith("~u") else key] = (pid[2:] if pid.startswith("~u") else pid, P.transit_body(shape))
    return out


def damage(was: dict, now: dict, main: dict | None, row_slot: bool = False, in_layout: bool = True,
           root: dict | None = None, expander_row: bool = False, token_value=None) -> tuple[list, list[str]]:
    """(operations that set this layer back, what they do in words)."""
    ops, words = [], []
    sized = []
    for snap, attr, word in AXES:
        if now.get(attr) != "~:fix":
            continue
        if was.get(snap) == "fill" and in_layout:
            ops.append((attr, "~:fill"))
            words.append(f"{word} Fix -> Fill")
            sized.append(attr)
        elif was.get(snap) == "auto" and now.get("~:shape-ref") and main is not None and main.get(attr) == "~:auto":
            ops.append((attr, "~:auto"))
            words.append(f"{word} Fix -> Fit")
            sized.append(attr)
    for letter, (attr, word) in MAPS.items():
        held = dict(now.get(attr) or {})
        tokens_now, tokens_was = now.get("~:applied-tokens") or {}, was.get("spacing_tokens") or {}
        back = {}
        for n, side in W.SIDES.items():
            key = f"{letter}{n}"
            before = (was.get("spacing") or {}).get(key) or 0
            token = tokens_now.get(f"~:{key}")
            if before and not (held.get(f"~:{key}") or 0) and token and token == tokens_was.get(key):
                back[f"~:{key}"] = before
                words.append(f"{word} {side} 0 -> {before:g} ({token})")
            elif letter == "m" and row_slot and main is not None and token and token == ((root or main).get("~:applied-tokens") or {}).get(f"~:{key}"):
                # the row's own main component says the value; a copy in between may be behind as well
                theirs = ((root or main).get(attr) or {}).get(f"~:{key}") or 0
                # A main component that stands free on its board cannot hold a margin: the
                # token is on it, the value behind it stays 0 (row-error, user 2026-12-11).
                # What the token says is the value then, and a copy that holds it is right.
                said = token_value(token) if token_value else None
                if said is not None and theirs != said:
                    theirs = said
                if theirs != (held.get(f"~:{key}") or 0):
                    back[f"~:{key}"] = theirs
                    words.append(f"{word} {side} {held.get(f'~:{key}') or 0:g} -> {theirs:g} ({token}, as its main)")
        if back:
            ops.append((attr, {**held, **back}))
    if expander_row:
        held, tokens = dict(now.get("~:layout-item-margin") or {}), dict(now.get("~:applied-tokens") or {})
        off = [k for k in ("~:m2", "~:m4") if (held.get(k) or 0) != 0]
        named = [k for k in ("~:m2", "~:m4") if tokens.get(k) != "space.000"]
        ops = [(attr, val) for attr, val in ops if attr != "~:layout-item-margin"]   # this rule has the last word on the margin here
        if off:
            ops.append(("~:layout-item-margin", {**held, "~:m2": 0, "~:m4": 0}))
            words.append(f"margin right/left {held.get('~:m4') or 0:g} -> 0 (a row in an expander)")
        if named:
            ops.append(("~:applied-tokens", {**tokens, "~:m2": "space.000", "~:m4": "space.000"}))
            words.append(f"margin token {tokens.get('~:m4') or 'none'} -> space.000")
        words = [w for w in words if "as its main" not in w]
    return [(ops, sized)] if ops else [], words


def _bare(value):
    """A sizing as one word. A layer without the attribute is laid out as Fix, and Penpot
    writes the word out when it next touches the layer: no change, so both read `fix`."""
    if isinstance(value, str) and value.startswith("~:"):
        value = value[2:]
    return value or "fix"


def lost_overrides(was: dict, now: dict, main_now: dict, main_was: dict, main_plan: dict, taken: dict,
                   token_value, margin_too: bool = True) -> tuple[list, list[str], list[str], list[str], list[str]]:
    """What a copy held as its own in the snapshot and gave up for its main's value.

    Returns (operations, words, sizing attributes set, spacing maps that stay the copy's
    own, spacing maps that follow the main again). `main_plan` is what this run sets back
    on the main (attribute -> value), `taken` what other rules already set on this layer.
    """
    ops, words, sized, own, follow = [], [], [], [], []

    def after(attr):   # what the main says once this run is through
        return main_plan[attr] if attr in main_plan else main_now.get(attr)

    for snap, attr, word in AXES:
        if attr in taken or was.get(snap) is None:
            continue
        w, n = _bare(was.get(snap)), _bare(now.get(attr))
        if w == n or n != _bare(main_now.get(attr)):
            continue   # unchanged, or changed to something that is not the main's value
        if _bare(after(attr)) != _bare(main_was.get(snap)):
            continue   # the main was changed: the copy follows it
        ops.append((attr, f"~:{w}"))
        sized.append(attr)
        words.append(f"{word} {W.SIZING_WORD.get(n, n)} -> {W.SIZING_WORD.get(w, w)} (the copy's own, lost)")

    if "spacing" not in was or "spacing" not in main_was:
        return ops, words, sized, own, follow

    def held_value(value, token):
        # a main standing free on its board holds no margin, only the token (see damage())
        if value:
            return value
        said = token_value(token) if token and token_value else None
        return said or 0

    tokens = dict(taken.get("~:applied-tokens") or now.get("~:applied-tokens") or {})
    main_tokens = after("~:applied-tokens") or {}
    tokens_changed = False
    for letter, (attr, word) in MAPS.items():
        if attr in taken or (letter == "m" and not margin_too):
            continue   # another rule has the last word on this map
        held, main_map, back = dict(now.get(attr) or {}), after(attr) or {}, []
        for n, side in W.SIDES.items():
            key, tkey = f"{letter}{n}", f"~:{letter}{n}"
            before, here = was["spacing"].get(key) or 0, held.get(tkey) or 0
            if before == here:
                continue
            theirs = held_value(main_map.get(tkey), main_tokens.get(tkey))
            if here != theirs:
                continue
            if theirs != held_value(main_was["spacing"].get(key), (main_was.get("spacing_tokens") or {}).get(key)):
                continue
            token = (was.get("spacing_tokens") or {}).get(key)
            held[tkey] = before
            if tokens.get(tkey) != token:
                tokens_changed = True
                if token:
                    tokens[tkey] = token
                else:
                    tokens.pop(tkey, None)
            back.append((side, here, before, token))
        if not back:
            continue
        ops.append((attr, held))
        said = {}
        for side, here, before, token in back:
            said.setdefault((here, before, token), []).append(side)
        words += [f"{word} {'/'.join(sides)} {here:g} -> {before:g} ({token or 'no token'}; the copy's own, lost)"
                  for (here, before, token), sides in said.items()]
        differs = any((held.get(f"~:{letter}{n}") or 0) != held_value(main_map.get(f"~:{letter}{n}"), main_tokens.get(f"~:{letter}{n}"))
                      for n in W.SIDES)
        (own if differs else follow).append(attr)
    if tokens_changed:
        ops.append(("~:applied-tokens", tokens))
    return ops, words, sized, own, follow


def main() -> int:
    ap = argparse.ArgumentParser(description="Set layers back that Penpot changed on its own.")
    ap.add_argument("file")
    ap.add_argument("--from", dest="snapshot", default="", help="compare with this snapshot instead of the good one")
    ap.add_argument("--under", default="", help="only layers whose path starts with this")
    ap.add_argument("--write", action="store_true", help="write to Penpot (default: show only)")
    ap.add_argument("--accept", action="store_true", help="take the file as it is now as the good snapshot")
    args = ap.parse_args()
    file_slug = W.slug(args.file)

    api = P.Penpot()
    fid = api.resolve_file(args.file)
    if args.accept:
        path = W.save(file_slug, W.layers_of(api.file(fid)))
        with open(good_file(file_slug), "w", encoding="utf-8") as fh:
            fh.write(os.path.basename(path) + "\n")
        print(f"good: {os.path.basename(path)} - the file as it is now is what a repair goes back to")
        return 0

    if args.snapshot:
        path = args.snapshot if os.path.exists(args.snapshot) else os.path.join(SNAPSHOTS, args.snapshot)
    else:
        path = good_snapshot(file_slug)
        if not path:
            print("no good snapshot yet: look at the board, then run this with --accept")
            return 2
    with open(path, encoding="utf-8") as fh:
        before = json.load(fh)
    if not any("spacing" in rec for rec in before.values()):
        print(f"note: {os.path.basename(path)} is from before margins and paddings were watched; only sizing can be set back from it")

    layers = transit_layers(api, fid)
    whole = api.file(fid)
    after = W.layers_of(whole)
    tokens = P.token_lookup(whole)

    def token_value(name):
        """The number a spacing token stands for, None where it cannot be told."""
        try:
            return float(str(P.resolve(tokens[name]["$value"], tokens)).replace("px", ""))
        except (KeyError, ValueError, TypeError):
            return None
    todo = []                      # (page id, layer id, path, ops, in a copy, touched, touched after, words)
    per_frame = collections.Counter()
    repaired_paths = set()
    plan = {}                      # layer id -> {attribute: value} this run sets back on it
    seen = set()

    def bare_id(key):
        return key[2:] if isinstance(key, str) and key.startswith("~u") else key

    def shape_of(key):
        return layers.get(bare_id(key), (None, {}))[1]

    def visit(lid):
        if lid in seen or lid not in layers:
            return
        seen.add(lid)
        pid, now = layers[lid]
        ref = now.get("~:shape-ref")
        main_id = bare_id(ref) if ref else None
        if main_id:
            visit(main_id)         # a main first: what is set back on it decides about its copies
        # the rules that need no snapshot also hold for a layer drawn since it was taken
        was = before.get(lid) or {}
        here = (after.get(lid) or was).get("path", "")
        if not here or not here.startswith(args.under):
            return
        main_shape = layers.get(main_id, (None, None))[1] if main_id else None
        above = shape_of(now.get("~:parent-id"))
        is_row = str(now.get("~:name", "")).startswith("row-")
        in_expander = above.get("~:name") == "content" and "expander" in str(shape_of(above.get("~:parent-id")).get("~:name", ""))
        root, hops = main_shape, 0
        while root is not None and root.get("~:shape-ref") and hops < 8:   # down the chain of copies to the row's own main
            nxt = shape_of(root["~:shape-ref"])
            if not nxt:
                break
            root, hops = nxt, hops + 1
        expander_row = is_row and in_expander and bool(ref)
        found, words = damage(was, now, main_shape, is_row and above.get("~:name") == "col", bool(above.get("~:layout")), root,
                              expander_row, token_value)
        ops, sized = (list(found[0][0]), list(found[0][1])) if found else ([], [])
        own, follow = [], []
        main_plan = plan.get(main_id, {})
        if was and main_shape is not None and main_id in before:
            more, more_words, more_sized, own, follow = lost_overrides(was, now, main_shape, before[main_id], main_plan, dict(ops),
                                                                      token_value, margin_too=not expander_row)
            # one map, one operation: the tokens of the expander rule and of this one are the same map
            ops = [(attr, val) for attr, val in ops if attr not in dict(more)] + more
            sized += more_sized
            words += more_words
        if not ops:
            return
        plan[lid] = dict(ops)
        touched = now.get("~:touched")
        names = list(touched[2]) if touched else []
        # A value set back in a copy is an override only where the main says something
        # else (a row is Fix in its main and Fill in a form): there it must stay among
        # the copy's overrides, or the next sync takes it away again. Where the main
        # says the same, it must not stand there, so the copy follows its main again.
        # "The main" is the main as this run leaves it.
        back = dict((attr, val) for attr, val in ops if attr in sized)
        same = [attr for attr in sized if main_shape is not None
                and _bare(main_plan.get(attr, main_shape.get(attr))) == _bare(back[attr])] + follow
        # A margin or padding handed to a copy is its own unless it follows the main again
        # (Penpot notes every attribute set on a copy as an override by itself; here it is
        # said outright, so a copy that only got its main's value back keeps following).
        maps_set = [attr for attr, _ in ops if attr in (m[0] for m in MAPS.values()) and attr not in follow]
        left = sorted(set(n for n in names if n not in same) | (set(sized + own + maps_set) - set(same) if ref else set()))
        where = here   # as the layer is called now: it may have been renamed since
        todo.append((pid, lid, where, ops, bool(ref), names, left, words))
        per_frame[" / ".join(where.split(" / ")[:5])] += 1
        repaired_paths.add(where)

    for lid in list(layers):
        visit(lid)

    # everything else that changed since the snapshot: named, not touched
    lines, new, gone = W.flips({k: v for k, v in before.items() if v.get("path", "").startswith(args.under)},
                               {k: v for k, v in after.items() if v.get("path", "").startswith(args.under)})
    yours = [(p, what) for p, what in lines if p not in repaired_paths]

    print(f"compared with {os.path.basename(path)}{' under ' + args.under if args.under else ''}: {new} layer(s) new, {gone} gone")
    if todo:
        copies = sum(1 for x in todo if x[4])
        print(f"\nDAMAGE: {len(todo)} layer(s) to set back ({copies} inside copies, {len(todo) - copies} plain)")
        kinds = collections.Counter(re.sub(r"\d+(\.\d+)?", "N", w) for x in todo for w in x[7])
        for kind, n in kinds.most_common():
            print(f"{n:>4}x {kind}")
        print()
        for frame, n in sorted(per_frame.items()):
            print(f"{n:>4}  {frame}")
        for _, _, where, _, in_copy, _, _, words in sorted(todo, key=lambda x: x[2])[:40]:
            print(f"   {'copy ' if in_copy else 'plain'} {where}\n         {'; '.join(words)}")
        if len(todo) > 40:
            print(f"   ... and {len(todo) - 40} more")
    else:
        print("\nno damage: nothing that looks like Penpot's own doing")
    if yours:
        print(f"\nTAKEN AS YOURS: {len(yours)} other change(s), left as they are")
        print(W.shown(yours[:40]))
        if len(yours) > 40:
            print(f"  ... and {len(yours) - 40} more")
    if not todo:
        if yours:
            print("\nif these are all wanted: --accept makes this the good snapshot")
        return 0
    if not args.write:
        print("\n[shown only] --write sets the damage back")
        return 0

    changes = []
    for pid, lid, _, ops, in_copy, names, left, _ in todo:
        operations = [{"~:type": "~:set", "~:attr": attr, "~:val": val} for attr, val in ops]
        if in_copy:
            # said outright, after the values: which of them are the copy's own (see above).
            # Always, also when the list stays as it is: left unsaid, Penpot adds every
            # attribute set here to the overrides, and a chip that got back the Fit its
            # main holds too would stop following that main (probe 2026-12-20, 48 chips).
            operations.append({"~:type": "~:set", "~:attr": "~:touched", "~:val": ("TAG", "set", left) if left else None})
        changes.append({"~:type": "~:mod-obj", "~:id": f"~u{lid}", "~:page-id": f"~u{pid}", "~:operations": operations})
    api.snapshot(fid, "before sizing repair")
    revn = api.update_transit(fid, changes)

    # read back in transit terms: every layer holds what was set, keyword for keyword, side for side
    bad = 0
    layers = transit_layers(api, fid)
    for _, lid, where, ops, _, _, left, _ in todo:
        now = layers.get(lid, (None, {}))[1]
        still = list(now["~:touched"][2]) if now.get("~:touched") else []
        watched = {attr for _, attr, _ in AXES} | {m[0] for m in MAPS.values()}
        wrong = sorted(n for n in still if n in watched) != sorted(n for n in left if n in watched)
        for attr, val in ops:
            held = now.get(attr)
            if isinstance(val, dict):
                wrong = wrong or any((held or {}).get(k) != v for k, v in val.items()) or set(held or {}) != set(val)
            else:
                wrong = wrong or held != val
        if wrong:
            bad += 1
            print(f"   NOT AS EXPECTED: {where}")
    print(f"\n{'written' if not bad else 'WRITTEN, ' + str(bad) + ' NOT AS EXPECTED'}: {len(todo)} layers, revn {revn}. "
          "Open the board in Penpot and look; when it is right, --accept.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
