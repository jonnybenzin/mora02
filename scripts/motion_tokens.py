"""The motion studio's sheet as design tokens, and back. No Penpot in here: both the writer
(penpot-motion.py) and the compiler read this, so the names are said once.

The studio (apps/pilot/ui/js/motion-lab.js) keeps what differs from the library:
    over[target][state][kind][key], own[target], global[name], base[token]
Every setting becomes one token in a set of its own, `studio`, named as one would say it:
    studio.trigger.hover.scale.amount            target, state, kind, key
    studio.select-switch.compact.active.glow.ms  a form has one part more
    studio.select-switch.compact.own             the form has settings of its own (1) or not (0)
    studio.global.speed                          counts for everything
The tokens made by hand stay as they are; whatever the studio wrote is in this one set, and
a token taken out of it is a setting taken back. The one exception are the base durations
(`base`): those ARE tokens of the set `motion`, and are changed there.

A number token holds a number, so three things are said another way:
    on, own, a switch   1 or 0
    ease                {curve.<name>.x1}, which stands for the whole curve, as in curve.<type>.<aspect>
    pattern             the signs stand in the description, the value says how many there are
"""

SET = "studio"
SET_SAYS = "written by the motion studio (Export); one token per setting, read by the compiler by name"
EASE = {"live": "ease", "linear": "linear", "in": "exit", "out": "enter", "inout": "standard", "spring": "spring"}
EASE_BACK = {v: k for k, v in EASE.items()}
# curves the library does not have; the studio's set brings them along
CURVES = {"ease": (0.25, 0.1, 0.25, 1), "linear": (0, 0, 1, 1)}
CURVE_SAYS = {"ease": "the browser's own: quick start, long soft end", "linear": "the same speed all the way"}
KEYS = {"on": "1: it does this, 0: it does not", "amount": "how far", "size": "how far the glow reaches, in px", "ms": "how long, in ms",
        "ease": "how it moves: the curve", "glow": "how far the glow fades, in %", "pattern": "short and long"}
AMOUNT = {"scale": "how large, 1 is unchanged", "opacity": "how solid, in %", "glow": "how strong, in %", "pulse": "how far it fades, in %"}
PATTERN = "pattern: "


def number(v) -> str:
    return str(int(v)) if float(v) == int(v) else repr(round(float(v), 4))


def to_tokens(sheet: dict, known: set[str]) -> dict[str, tuple[str, str]]:
    """{token name: (value, description)} of the set. `known`: the library's token names, to
    see which curves are missing there."""
    out = {}
    for target, states in sorted((sheet.get("over") or {}).items()):
        for state, kinds in sorted(states.items()):
            for kind, keys in sorted(kinds.items()):
                for key, v in sorted(keys.items()):
                    if key not in KEYS:
                        raise ValueError(f"{target}, {state}, {kind}: unknown setting {key!r}")
                    says = f"{target.replace('.', ' ')}, {state}, {kind}: {AMOUNT.get(kind, KEYS[key]) if key == 'amount' else KEYS[key]}"
                    if key == "ease":
                        value = "{curve.%s.x1}" % EASE[v]
                    elif key == "pattern":
                        value, says = str(len(v)), PATTERN + v
                    else:
                        value = number(v)
                    out[f"{SET}.{target}.{state}.{kind}.{key}"] = (value, says)
    for target, on in sorted((sheet.get("own") or {}).items()):
        out[f"{SET}.{target}.own"] = (number(on), f"{target.replace('.', ' ')}: 1, settings of its own; 0, as its family")
    for name, v in sorted((sheet.get("global") or {}).items()):
        out[f"{SET}.global.{name}"] = (number(v), "counts for every component")
    for name, four in CURVES.items():
        if f"curve.{name}.x1" not in known and any(value == "{curve.%s.x1}" % name for value, _ in out.values()):
            for k, v in zip(("x1", "y1", "x2", "y2"), four):
                out[f"curve.{name}.{k}"] = (number(v), CURVE_SAYS[name] if k == "x1" else "")
    return out


def to_sheet(tokens: dict[str, dict], resolve) -> dict:
    """The sheet the tokens say. tokens: {name: {"$value", "$description"}}, all of the
    library or only the set; resolve(value) follows references to a number."""
    sheet = {"over": {}, "own": {}, "global": {}, "base": {}}
    for name, token in tokens.items():
        p = name.split(".")
        if p[0] != SET:
            continue
        value = token["$value"]
        if p[1] == "global" and len(p) == 3:
            v = float(resolve(value))
            sheet["global"][p[2]] = v if p[2] == "speed" else bool(v)
        elif p[-1] == "own" and len(p) in (3, 4):
            sheet["own"][".".join(p[1:-1])] = bool(float(resolve(value)))
        elif len(p) in (5, 6) and p[-1] in KEYS:
            *target, state, kind, key = p[1:]
            if key == "ease":
                curve = str(value).strip("{} ").split(".")
                if len(curve) != 3 or curve[0] != "curve" or curve[1] not in EASE_BACK:
                    raise ValueError(f"{name}: {value} is no curve the studio knows ({', '.join('{curve.%s.x1}' % c for c in EASE_BACK)})")
                v = EASE_BACK[curve[1]]
            elif key == "pattern":
                says = token.get("$description") or ""
                v = says[len(PATTERN):] if says.startswith(PATTERN) else ""
            elif key == "on":
                v = bool(float(resolve(value)))
            else:
                v = float(resolve(value))
                v = int(v) if v == int(v) else v
            sheet["over"].setdefault(".".join(target), {}).setdefault(state, {}).setdefault(kind, {})[key] = v
        else:
            raise ValueError(f"{name}: not a name the studio writes (studio.<component>[.<form>].<state>.<kind>.<setting>)")
    return sheet
