"""mora02_core.pipeline.vocab — the pipeline step VOCABULARY (single source of truth).

The set of step *ops* a pipeline is built from, described structurally: name,
purpose, params (with defaults / required flags), what they consume on stdin, and
what they emit. This registry is the one place the contract lives; everything else
derives from it:

  - the compiler (:mod:`mora02_core.pipeline.spec`) validates a spec against it —
    an unknown op or a mistyped param fails at COMPILE time, not at runtime;
  - the script-runner serves it at ``GET /pipeline/ops`` so the rapid-authoring
    front-ends (visual builder / recording / LLM dialog) can enumerate + validate;
  - the human-readable reference (docs/pipeline-vocabulary.md) is GENERATED from it.

The ops are *implemented* by handlers in ``apps/script-runner/app/steps.py``
(``_PIPELINE_STEPS``); that module guards at startup that its handler keys match
this registry, so the two cannot silently drift. Adding an op = add a handler
there AND an :class:`Op` here.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from mora02_core.pipeline._errors import PipelineError

# The proportions a named format stands for, as "W / H" (the CSS spelling, since a form's
# preview is what reads it). Declared here and not imported from the code that sizes the
# pictures (comfyui.builders.FORMATS, media.clipper.RESOLUTION_PRESETS): this module stays
# free of both, and tests/test_vocab_defaults.py holds the two against these tables.
IMAGE_SHAPES = {"portrait": "2 / 3", "landscape": "3 / 2", "square": "1 / 1"}
# the pixels a named ratio makes, for the size fields of a form (a copy of
# comfyui.builders.FORMATS, held against it by tests/test_vocab_defaults.py)
IMAGE_SIZES = {"square": "1024x1024", "portrait": "768x1152", "landscape": "1152x768"}
IMAGE_SIZE_LIMITS = (256, 2048)   # each side of a size typed by hand (comfyui.builders.parse_format)


# ---- the image models, read off the registry of the ComfyUI flows --------------------
# Which models image.generate offers, which one it starts on and which of its settings
# count for which model is not written down here a second time: it is read off
# comfyui/workflows/_registry.json, the file the generator itself works from. A flow
# says there which vocabulary offers it (`vocab`), and its node_map says which settings
# its workflow has. A new model is an entry there and its workflow file; the form follows
# (user 2026-12-14: one vocabulary for all models, each showing only its own settings).
# Only the JSON is read: this module stays free of the comfyui package and its HTTP client.

def _flows_dir() -> Path:
    """The folder the registry of the ComfyUI flows and their workflow files stand in."""
    packaged = Path(__file__).parent.parent / "comfyui" / "workflows"
    named = os.environ.get("COMFYUI_WORKFLOWS_DIR")   # the same switch comfyui._config reads
    for folder in ([Path(named)] if named else []) + [packaged]:
        if (folder / "_registry.json").exists():
            return folder
    raise RuntimeError(f"the registry of the ComfyUI flows is missing ({packaged / '_registry.json'})")


def _flow_registry() -> dict[str, Any]:
    return json.loads((_flows_dir() / "_registry.json").read_text())


def flow_own(name: str) -> dict[str, Any]:
    """What a flow's workflow file itself holds for each setting of its node_map
    ({"length": 101, "fps": 30, ...}): the value a run gets where the step names none.
    Empty where the flow or its file is not there."""
    flow = _flow_registry().get("flows", {}).get(name) or {}
    file = _flows_dir() / str(flow.get("file") or f"{name}.json")
    if not flow or not file.exists():
        return {}
    graph = json.loads(file.read_text())
    return {setting: graph[at["node"]]["inputs"].get(at["field"])
            for setting, at in (flow.get("node_map") or {}).items()
            if isinstance(at, dict) and at.get("node") in graph}


def _flow_shown(flow: str, setting: str) -> tuple[tuple[dict[str, tuple[str, ...]], Any], ...]:
    """Param.shown for a setting an op leaves to its one flow: the value the workflow
    file is built with, whatever else is chosen. Nothing where the file does not say."""
    value = flow_own(flow).get(setting)
    return () if value is None else (({}, value),)


def flow_settings(flow: dict[str, Any]) -> frozenset[str]:
    """The parameters of image.generate that count for one flow of the registry."""
    nodes, api = flow.get("node_map") or {}, flow.get("type") == "api"
    pixels = "width" in nodes and "height" in nodes
    has = {"prompt", "model", "ratio"}
    has |= {"size"} if pixels else set()
    has |= {"size_preset"} if len(flow.get("sizes") or ()) > 1 else set()
    has |= {name for name in ("seed", "steps", "cfg", "negative") if name in nodes}
    has |= {"batch_size"} if "batch" in nodes and flow.get("max_batch", 1) > 1 else set()
    has |= {"testrun"} if (pixels and not api) or "image_size" in nodes else set()   # smaller pixels, or the 1K tier
    has |= {"style", "style_weight", "style_type"} if flow.get("ipadapter_compatible") else set()
    has |= {name for name in ("upscale", "facedetail") if flow.get(name)}
    return frozenset(has)


def _image_models(op: str) -> dict[str, dict[str, Any]]:
    """The flows a vocabulary offers as its models: the local ones first, then the paid
    ones, each group in the registry's order."""
    mine = [(name, flow) for name, flow in _flow_registry().get("flows", {}).items() if flow.get("vocab") == op]
    return dict(sorted(mine, key=lambda item: item[1].get("type") == "api"))


_IMAGE_MODELS = _image_models("image.generate")
_IMAGE_DEFAULT = _flow_registry().get("default_flow", "")
_IMAGE_DEFAULT = _IMAGE_DEFAULT if _IMAGE_DEFAULT in _IMAGE_MODELS else next(iter(_IMAGE_MODELS), "")


def image_model(name: str | None) -> tuple[str, dict[str, Any]]:
    """(name, registry entry) of a model of image.generate; the default one where none is named."""
    name = name or _IMAGE_DEFAULT
    if name not in _IMAGE_MODELS:
        raise ValueError(f"image.generate: no model {name!r} (the models: {', '.join(_IMAGE_MODELS)})")
    return name, _IMAGE_MODELS[name]


def _for_models(setting: str) -> dict[str, tuple[str, ...]] | None:
    """only_when for a setting of image.generate: the models it counts for; None = all of them."""
    models = tuple(name for name, flow in _IMAGE_MODELS.items() if setting in flow_settings(flow))
    return None if len(models) == len(_IMAGE_MODELS) else {"model": models}


def _model_shown(setting: str, models: tuple[str, ...] | None = None) -> tuple[tuple[dict[str, tuple[str, ...]], Any], ...]:
    """Param.shown for a setting each picture model is tuned to: FLUX Schnell makes its
    picture in 4 steps at cfg 1, Juggernaut in 30 at 6. One start for all of them blurs
    the one and weakens the other (user 2026-12-23), so none is sent and the model's own
    is shown. A paid model is left out: without a value its builder draws one at random."""
    own = {name: flow_own(name).get(setting) for name in models or _IMAGE_MODELS
           if _IMAGE_MODELS[name].get("type") != "api"}
    return tuple(({"model": (name,)}, value) for name, value in own.items() if value is not None)


IMAGE_PRESETS = tuple(dict.fromkeys(tier for flow in _IMAGE_MODELS.values() for tier in flow.get("sizes") or ()))


def image_format(params: dict[str, Any]) -> tuple[str, str | None, str | None]:
    """(model, format, size tier) of an image.generate step, checked against the model.

    `format` is what the generator sizes by: the pixels where a size is given, else the
    ratio, else nothing. A size or a size preset the model cannot make is an error and
    not a silent fallback: 4000x4000 used to come back as 1024x1024, and a size typed
    for a paid model as a square, without a word (user 2026-12-14)."""
    model, flow = image_model(params.get("model"))
    has = flow_settings(flow)
    size, preset = params.get("size") or None, params.get("size_preset") or None
    if size:
        if "size" not in has:
            raise ValueError(f"image.generate: {model} takes no size in pixels, only a ratio (size={size!r})")
        low, high = IMAGE_SIZE_LIMITS
        sides = str(size).lower().replace("\u00d7", "x").split("x")
        if len(sides) != 2 or not all(side.strip().isdigit() for side in sides):
            raise ValueError(f"image.generate: size={size!r} is not WIDTHxHEIGHT, e.g. 1024x768")
        if not all(low <= int(side) <= high for side in sides):
            raise ValueError(f"image.generate: size={size!r} is outside {low}-{high} px a side")
        size = "x".join(side.strip() for side in sides)
    if preset:
        offers = tuple(flow.get("sizes") or ())
        if preset not in offers:
            raise ValueError(f"image.generate: {model} makes no {preset!r}"
                             + (f" (it makes: {', '.join(offers)})" if offers else " (it makes one size only)"))
    return model, size or params.get("ratio") or None, preset
CLIP_SHAPES = {"landscape": "16 / 9", "square": "1 / 1", "portrait": "9 / 16"}
# A clip's size preset names its SHORT side; the ratio says which way the long one
# goes (user 2026-12-09: ratio is ratio, 1080p/720p/4k are sizes).
CLIP_PRESETS = {"720p": 720, "1080p": 1080, "4k": 2160}
# what `resolution` named in one word before it was split into ratio and size_preset
_CLIP_RATIO_WAS = {"story": "portrait", "reels": "portrait"}


def clip_size(ratio: str | None, preset: str | None) -> str:
    """The pixels of a clip, "WxH", for a ratio and a size preset (the defaults where empty)."""
    short = CLIP_PRESETS[preset or "1080p"]
    a, b = (int(x) for x in CLIP_SHAPES[ratio or "landscape"].split("/"))
    return f"{short * a // b}x{short}" if a >= b else f"{short}x{short * b // a}"


# every size a clip's ratio and preset make, {ratio: {preset: "WxH"}}
CLIP_SIZES = {r: {p: clip_size(r, p) for p in CLIP_PRESETS} for r in CLIP_SHAPES}
SIZE_ONLY: dict[str, str] = {}   # no named formats: the value itself is the size, "WxH"
# A video's size preset names its short side as a clip's does, but the pixels are written
# out: they are the sizes the WAN flows are built for (832x480, not 854x480; three flows
# stand on 640x640, the start+end one on 832x480). Measured on this machine on 2026-12-11
# (user): 1280x720 runs and takes long, 1080x1080 aborts - 960x960 has the pixels of
# 1280x720 and is not measured.
VIDEO_SIZES = {
    "landscape": {"480p": "832x480", "720p": "1280x720"},
    "square": {"480p": "640x640", "720p": "960x960"},
    "portrait": {"480p": "480x832", "720p": "720x1280"},
}
VIDEO_PRESETS = ("480p", "720p")


def video_size(ratio: str | None, preset: str | None) -> str:
    """The pixels of a video, "WxH", for a ratio and a size preset (landscape, 480p where empty)."""
    return VIDEO_SIZES[ratio or "landscape"][preset or "480p"]


def video_flow(mode: str | None, motion: str | None) -> str:
    """The ComfyUI flow a video.generate step runs on: one per mode, and for i2v a second
    one whose movement follows the prompt (motion=faithful)."""
    mode = mode or "t2v"
    return "wan-i2v-motion" if (mode, motion) == ("i2v", "faithful") else "wan-" + mode


def _video_shown(setting: str) -> tuple[tuple[dict[str, tuple[str, ...]], Any], ...]:
    """Param.shown for a setting of video.generate: what the flow of each mode is built
    with, read off its workflow file - frames, fps and steps as they stand there, the
    ratio as the name of the size the flow has. The file is the one place the number
    is written; a mode whose file does not say is left out."""
    rows = []
    for mode, motion in (("i2v", "faithful"), ("t2v", None), ("i2v", None), ("i2i2v", None)):
        own = flow_own(video_flow(mode, motion))
        value = own.get(setting)
        if setting == "ratio":
            pixels = f"{own.get('width')}x{own.get('height')}"
            value = next((ratio for ratio, sizes in VIDEO_SIZES.items() if pixels in sizes.values()), None)
        if value is None:
            continue
        rows.append(({"mode": (mode,), **({"motion": (motion,)} if motion else {})}, value))
    return tuple(rows)

# Cardinality of what a step reads from stdin (the previous step's output ref/value).
Consumes = str  # "none" | "one" | "many"
# Asset/value type flowing on a wire.
WireType = str  # "image" | "video" | "audio" | "text" | "any"


@dataclass(frozen=True, slots=True)
class Param:
    """One query parameter of an op."""

    name: str
    type: str = "string"  # string | int | bool | enum
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] | None = None
    desc: str = ""
    # "advanced" = a detail/"kleinkram" param (seed, steps, quality, cfg …). The
    # block-authoring UI shows non-advanced params as basics and tucks the advanced
    # ones behind an inner "detailed settings" sub-collapse. Purely a display hint.
    advanced: bool = False
    # Wire type this param accepts from an earlier step (a spec value
    # {"from": "<id>"}): "text" | "image" | "audio" | "any". None = typed only.
    # Authoring front-ends use it to offer only the earlier steps whose
    # output_type fits; the compiler does not enforce it.
    takes: WireType | None = None
    # A number's range, for the field a form draws for it (slider, stepped number)
    # and for checking a start a drawn form names: smallest and largest value, the
    # step between two values, and the unit shown behind the number ("s", "px").
    # All optional and independent of `type` - several numbers travel as strings
    # ("0.7"). Declared only where the op really has that range; None = not said.
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str = ""
    # Set on the param that decides the PROPORTIONS of what the op makes: the
    # shape each named value stands for, {"portrait": "2 / 3"}. A value that is
    # not named and reads "WxH" is its own shape; anything else says nothing
    # (a form's preview then keeps the shape it is drawn in). None = this param
    # has nothing to do with the result's shape. For the preview field of a form.
    shapes: dict[str, str] | None = None
    # A line a front-end shows below the choices, not selectable: the list is a
    # selection and the op could take more ("more available"). The vocabulary
    # says so because only it knows that its list is short by choice.
    more: str = ""
    # What a generated form writes beside the field. Empty = made from the name
    # (param_label); a label drawn in a form of its own always wins.
    label: str = ""
    # A text that runs over several lines (a system prompt, a filter): a form
    # gives it the tall field instead of the one-line one.
    long: bool = False
    # The values exist only at run time: the tables of the database, the style packs
    # on the disk, the fields of the table another parameter names. A front-end asks
    # for them (GET /pipeline/choices) and shows a choice instead of a text field -
    # nobody can type the name of a style pack they have not seen. One of
    # CHOICE_SOURCES; "fields:table" = the fields of the table in the parameter `table`.
    choices_from: str = ""
    # Names this parameter went by before. A saved flow that still writes one of
    # them is read as if it wrote `name` (current_names, applied where a spec is
    # parsed); forms, lists and handlers only ever see `name`. A rename must not
    # break the flows people already built.
    was: tuple[str, ...] = ()
    # Where a former parameter was split in two, each part takes the old values
    # that are its own: the one with choices those among its choices, the free
    # one the rest. `was_values` names old values that read differently today
    # ({"story": "portrait"}).
    was_values: dict[str, str] | None = None
    # Several of the choices at once, written as a comma list ("news,science"): a
    # form gives it chips that stay pressed. Needs choices or choices_from.
    multi: bool = False
    # ONE value made of two numbers, joined by this sign ("x": 1024x768): a form
    # gives it two fields side by side. Empty = not a pair.
    pair: str = ""
    # Parameters of one op that hang together (user 2026-12-09: size, ratio and size
    # preset condition each other). `follows` names the parameters this one is made
    # from, `sizes` the value each of their combinations stands for - one level of
    # the table per followed parameter. A form shows that value in this field while
    # nobody typed one, and a click on a followed parameter takes a typed one away:
    # the last click decides. Display only: the handler makes the pixels itself.
    follows: tuple[str, ...] = ()
    sizes: dict[str, Any] | None = None
    # Other parameters a choice of this one puts on a value: a size preset is
    # named for its landscape form (4k = 3840x2160), so picking one turns the
    # ratio there; the ratio is then free to be turned again.
    sets: dict[str, str] | None = None
    # Where the step runs when this value is chosen, where that differs from the
    # op's own runs_on ({"nanban": "cloud"}): a form shows it at once, the dot
    # of a step says "this costs money" before the run, not after.
    runs_on: dict[str, str] | None = None
    # This parameter counts only while another one holds one of these values
    # ({"mode": ("i2v", "i2i2v")}): a start image says nothing to text-to-video. A form
    # shows its row disabled otherwise (user 2026-12-11). For forms and authoring: the
    # handler stays the one that refuses a combination.
    only_when: dict[str, tuple[str, ...]] | None = None
    # This parameter is NEEDED while another one holds one of these values, written like
    # only_when ({"mode": ("i2v", "i2i2v")}: no start image, no image-to-video). A form
    # asks for it before it starts a run and says so at the field, instead of the step
    # failing a minute later (user 2026-12-19). For forms: a flow may hand the value on
    # stdin instead, and the handler stays the one that refuses.
    required_when: dict[str, tuple[str, ...]] | None = None
    # Which of the choices there are while another parameter holds a value
    # ({"model": {"nanban": ("1k", "2k")}}): a size tier only shows for the model that
    # makes it (user 2026-12-14). A value of the other parameter that is not named offers
    # none - together with only_when the row is not there then.
    choices_when: dict[str, dict[str, tuple[str, ...]]] | None = None
    # What a form SHOWS in the field while nobody set a value, where the backend decides
    # the start and it may hang on other parameters (a video flow is built with 101
    # frames, the start+end one with 81): rows of (when, value), `when` written like
    # only_when; the first row whose `when` holds counts, an empty `when` always holds.
    # Display only - it is no `default`: the runner does not send it (defaults_for), the
    # step runs on the backend's own value, which is the one shown. A `default` wins.
    shown: tuple[tuple[dict[str, tuple[str, ...]], Any], ...] = ()


@dataclass(frozen=True, slots=True)
class Op:
    """One pipeline step verb — its contract, independent of the HTTP handler."""

    name: str
    summary: str
    # A jargon-free one-liner of what the op does, for the human-readable doc
    # (docs/pipeline-vocabulary.md). The technical `summary` stays for engineers.
    plain: str = ""
    params: tuple[Param, ...] = ()
    consumes: Consumes = "none"  # how many input refs/values it reads on stdin
    consumes_optional: bool = False  # stdin may be absent (value also from a param)
    input_type: WireType = "any"  # expected type of the stdin input(s)
    output_type: WireType = "text"  # type of the single value emitted on stdout
    # "wired" = a script-runner handler exists and the op is runnable today.
    # "planned" = the underlying capability exists (lib/endpoint) but no pipeline
    # handler yet — the op is in the vocabulary as a menu/contract, but compiling
    # a pipeline that USES it is refused until it is built (see spec.compile).
    status: str = "wired"
    bucket: str = ""  # service family for grouping in docs / front-ends
    # What a person sees instead of the technical name, and where they look for
    # it. `group` is one of GROUPS: what the step does for the chain (fetch,
    # make, change, ...), not which service is behind it - that stays `bucket`.
    # `label` is verb first, in Title Case; `name` stays the identifier in
    # pipeline JSON and logs, and front-ends show it as the tooltip.
    group: str = ""
    label: str = ""
    # The use case it is one way of doing, where several ops do one job (one of
    # FAMILIES' keys): a front-end shows the family as ONE step and its ops as the
    # step's modes. The ops stay ops - each its own contract (requirements, cost,
    # caveats, parameters with their own descriptions and ranges), and a flow names
    # the op. A new model or tool for the job is one more op in the family.
    family: str = ""

    # ---- what it costs a human to use ------------------------------------
    # Written for the VOCABULARY table in the Pilot wiki, where someone decides
    # whether to put an op in a loop, in a nightly job, or in front of an
    # audience. Duration and actual spend are NOT here: those are measured from
    # the run log rather than declared, because a number somebody typed once
    # ages into a lie. What is declared here is what cannot be measured -
    # where the work happens, whether money moves, and whether it can be undone.
    runs_on: str = ""       # local-gpu | local-cpu | local-service | cloud | gateway
    service: str = ""       # the backend behind it: "ComfyUI (SDXL)", "Anthropic API", …
    cost: str = "free"      # free | paid | mixed (mixed: depends on the chosen flow)
    cost_note: str = ""     # list price in EUR, or what makes it "mixed"
    effect: str = "none"    # none | writes | outward (outward = leaves the house)
    caveats: tuple[str, ...] = ()   # what surprises people, in one sentence each
    requires: tuple[str, ...] = ()  # services that must run, keys that must be set

    @property
    def default_id(self) -> str:
        """Default step id when ``id:`` is omitted — the text before the first dot."""
        return self.name.split(".", 1)[0]

    def param(self, name: str) -> Param | None:
        return next((p for p in self.params if p.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # label and kind go out filled in, so no front-end keeps a copy of the rule
        d["params"] = [{**asdict(p), "label": param_label(p), "kind": param_kind(p), "desc": param_desc(p)} for p in self.params]
        d["default_id"] = self.default_id
        return d


# Labels for parameter names that read badly when simply spelled out. One table
# for all ops: `cfg` means the same thing wherever it stands.
_PARAM_LABELS = {
    "bpm": "BPM", "cfg": "CFG", "cfg_scale": "CFG Scale", "fps": "FPS", "url": "URL",
    "row_id": "Row ID", "image_id": "Image ID", "image_url": "Image URL",
    "top_p": "Top P", "top_k": "Top K", "min_p": "Min P",
    "max_chars": "Max Characters", "max_tokens": "Max Tokens",
    "bg_color": "Background Color", "ref_audio": "Reference Audio", "testrun": "Test Run",
    "facedetail": "Face Detail", "fontsize": "Font Size", "negative": "Negative Prompt",
    "style": "Style Pack", "system": "System Prompt", "batch_size": "Batch Size",
}

# What a parameter does, for the ones declared without a description of their own. A form
# shows this as the tooltip of the field's label; a field nobody can look up is a field
# nobody dares to touch (user 2026-12-08). By name: a seed is a seed in every op.
_PARAM_DESCS = {
    "seed": "same seed + same settings = the same result again; empty = random",
    "table": "the table of the database",
    "row_id": "the number of the row",
    "model": "which model answers",
    "max_tokens": "the most the answer may be long, in tokens (a word is about 1.3)",
    "font": "the typeface",
    "layout": "where the text stands on the card",
    "quality": "smaller file or better picture",
    "format": "the file format of the result",
    "engine": "which speech engine reads; auto picks by language",
    "source": "which stock site",
    "count": "how many results",
    "orientation": "upright, wide or square pictures",
}


def param_desc(p: Param) -> str:
    """What this parameter does, in one line: its own description, else the one of its name."""
    return p.desc or _PARAM_DESCS.get(p.name, "")


# The kinds of field a form knows, as the pattern form in Penpot names its rows:
# `vocab.default.large (pattern)` holds one row per kind (`row-toggle-fourth (bool)`),
# and a form that is not drawn by hand is put together from those.
PARAM_KINDS = ("takes", "bool", "few", "many", "multi", "dial", "number", "pair", "color", "long", "text")
# where a parameter's values come from when they are not written down here (Param.choices_from)
CHOICE_SOURCES = ("tables", "fields", "stores", "styles")
# Dial or number is about the parameter, not about whole or fractional (user 2026-12-08):
# a dial is turned by feel, more or less of something; a number is a value that matters
# as that value - a cfg of 7.5, a seed, 30 steps. By name, like the labels: `temperature`
# is the same kind of thing wherever it stands.
_DIALS = frozenset({"temperature", "strength", "style_weight", "denoise", "end_percent",
                    # the look knobs of pixeltext.render, sliders in the Pilot's PixelText page as well
                    "emission", "gap", "spread", "pulse_min", "pulse_max", "float_amplitude", "motion_blur_shutter",
                    "camera_distance"})
FEW = 4   # up to this many choices lie side by side, more go into a pulldown


def param_label(p: Param) -> str:
    """What a generated form writes beside this parameter's field."""
    return p.label or _PARAM_LABELS.get(p.name) or p.name.replace("_", " ").title()


def param_kind(p: Param) -> str:
    """Which kind of field this parameter gets (one of PARAM_KINDS).

    Wherever the values are limited the field is a choice: written down here (choices)
    or asked for at run time (choices_from, always a pulldown - their number is not
    known). A dial needs its range; without one it is a number like any other."""
    if p.takes:
        return "takes"
    if p.type == "bool":
        return "bool"
    if p.multi and (p.choices or p.choices_from):
        return "multi"
    if p.choices_from:
        return "many"
    if p.choices:
        return "few" if len(p.choices) <= FEW else "many"
    if p.pair:
        return "pair"
    if p.name in _DIALS and p.min is not None and p.max is not None:
        return "dial"
    if p.type == "int" or p.min is not None or p.max is not None:
        return "number"
    if p.type == "color":
        return "color"   # a colour as #RRGGBB: picked, not typed
    return "long" if p.long else "text"


# ============================================================================
# The registry — the full vocabulary (catalog from the v1 design pass).
#
# status="wired"  -> a script-runner handler in _PIPELINE_STEPS exists; runnable.
# status="planned"-> the capability exists as a lib/endpoint, but no pipeline
#                    handler yet. It is here as a contract/menu for the authoring
#                    front-ends; the compiler refuses to build a pipeline that
#                    uses it until it is wired (one build wave per bucket).
#
# Param sets for planned ops mirror the underlying lib/endpoint and may be
# refined when the handler is actually built. Publishing (publish.*) and music
# (music.generate) are intentionally omitted from v1.
# ============================================================================

# Valid llama.cpp switch targets for llm.switch. Kept STATIC here on purpose: this
# vocabulary is the lightweight contract read by the front-ends, the compiler and
# scripts/vocab.py — it must not pull the llm package (which eagerly imports the
# anthropic SDK, absent on the host CLI). Keep in sync by hand with the profile
# catalog in mora02_core/llm/profiles.py::PROFILES — the same deliberate, hand-
# maintained duplication the host-side switcher whitelist already carries. The
# handler additionally validates the profile against the live catalog at runtime.
_LLM_PROFILES = (
    "qwen3-14b", "qwen3-8b", "qwen36-27b", "glimmer-30b",
)
# Four profiles retired 2026-08-31 after the tool-calling bench measured them:
# see _archive/2608311230_llm-profile-retirement. The weights are still on disk;
# only the wiring is gone, so a rollback is three files and a compose block.

# PixelText .blend templates for pixeltext.render (empty = worker procedural
# default). A curated subset of apps/blender-worker/templates/*.blend — only the
# ones that render a usable result were kept (surveyed 2026-07: bulle.blend has no
# valid TEMPLATE_CUBE mesh and degrades to procedural; test2.blend renders the
# text nearly invisible). Kept static here (that app is not on the pip path /
# importable); keep in sync by hand when templates are added or vetted.
_PIXELTEXT_TEMPLATES = (
    "", "default.blend", "test3.blend", "test4.blend", "test5.blend",
)

# The languages llm.translate offers. Names, not codes: the handler writes the value
# into the prompt as it stands ("into German"), and saved flows say "German". A short
# list by choice - the model takes more, another one is one more entry here.
_TRANSLATE_LANGUAGES = (
    "German", "English", "French", "Spanish", "Italian", "Portuguese", "Dutch", "Polish",
    "Swedish", "Danish", "Turkish", "Russian", "Ukrainian", "Chinese", "Japanese", "Korean", "Arabic",
)

# Named TTS voices for tts.speak (empty = auto by language). Mirrors the VOICES
# catalog in mora02_core/media/tts.py (kokoro EN + piper DE) — kept static here so
# this SDK-free vocabulary need not import the tts module; keep in sync by hand.
# Chatterbox cloned voices are dynamic (managed in the Pilot TTS studio) and are
# addressed separately, so they are not enumerated here.
# The keys songs are usually written in, and two far out on the circle of fifths
# (F# major, Eb minor) for when it should sound unusual. A short list by choice
# (user 2026-12-08): the encoder takes 34 (TextEncodeAceStepAudio1.5, `keyscale`),
# another one is one more entry here.
_MUSIC_KEYS = (
    "C major", "G major", "D major", "A major", "E major", "F major", "Bb major", "Eb major",
    "A minor", "E minor", "D minor", "B minor", "C minor", "G minor", "F# minor",
    "F# major", "Eb minor",
)
# how a person writes a time signature -> the beats per bar the encoder takes
MUSIC_TIME_SIGNATURES = {"2/4": "2", "3/4": "3", "4/4": "4", "6/8": "6"}

_TTS_VOICES = (
    "",                                              # auto by language
    "af_bella", "af_nova", "am_adam", "am_michael",  # en / kokoro
    "thorsten", "thorsten_emotional", "kerstin",     # de / piper
)

# The use-case groups, in the order a chain usually grows. Front-ends list the
# vocabulary in this order and show the capitalized key as the heading.
GROUPS: tuple[str, ...] = ("read", "generate", "transform", "analyze", "combine", "write", "switch")

# The families (Op.family): what a person sees as one step, and its ops in the order
# its mode offers them - the first is what a new step of the family starts as.
# Decided with the user 2026-12-22: one entry in the Builder per use case, the ops
# stay apart underneath (see Op.family).
FAMILIES: dict[str, dict[str, Any]] = {
    "image.edit": {
        "label": "Edit Image",
        "ops": ("image.upscale", "image.expand", "image.edit", "image.erase", "image.facefix", "image.cutout"),
    },
}

_OPS: tuple[Op, ...] = (
    # ----- HITL / delivery / sources (wired) --------------------------------
    Op(
        name="source.file",
        summary="Bring an existing file from a store into the pipeline as a ref.",
        plain="Grabs a file that already exists (e.g. the latest image ComfyUI made) and hands it to the next step.",
        bucket="source",
        group="read",
        label="Get Latest File",
        runs_on='local-cpu',
        service='the asset stores',
        caveats=(
            'pick=latest looks at image files only.',
        ),
        params=(
            Param("store", default="comfyui", desc="logical store to read from", choices_from="stores"),
            Param("name", desc="exact filename; omit to auto-pick from the store"),
            Param("pick", type="enum", default="latest", choices=("latest", "oldest"),
                  desc="which file to pick when 'name' is omitted (by mtime)"),
        ),
        consumes="none",
        output_type="image",
    ),
    Op(
        name="notify.image",
        summary="(superseded by 'notify') Send an image ref to a chat for review, pass it through.",
        plain="Sends an image to your phone chat so you can look at it, then passes it along unchanged.",
        bucket="delivery",
        group="write",
        label="Send Image to Phone",
        runs_on='gateway',
        service='OpenClaw gateway → Signal',
        effect='outward',
        caveats=(
            'Superseded by notify, which handles any media type.',
            'Same two-message behaviour for the caption.',
        ),
        requires=(
            'the OpenClaw gateway container',
            'MORA02_SIGNAL_TARGET, unless ?target= is given',
        ),
        params=(
            Param("target", desc="E.164 recipient; falls back to env MORA02_SIGNAL_TARGET"),
            Param("channel", type="enum", default="signal", choices=("signal", "email"),
                  desc="notify channel: signal (gateway) or email (SMTP, the image as attachment)"),
            Param("message", takes="text", desc="optional caption sent with the image"),
        ),
        consumes="one",
        input_type="image",
        output_type="image",  # passthrough: emits the same ref it received
    ),

    # ----- ComfyUI / visual -------------------------------------------------
    Op(
        name="image.generate",
        summary="Generate an image from a prompt via ComfyUI (9 selectable flows).",
        plain="Makes a brand-new picture from a text description.",
        bucket="image",
        group="generate",
        label="Generate Image",
        runs_on='local-gpu',
        service='ComfyUI',
        cost='mixed',
        cost_note='sd15/photo/concept/epic/flux/qwen run locally and cost nothing. Paid, '
                  'per image: nanban (Nano Banana 2, Google) ~0,063 € at 1K and ~0,094 € '
                  'at 2K; nanban-pro (Nano Banana Pro, Google) ~0,125 € at 1K and 2K, '
                  '~0,224 € at 4K; flux-ultra (FLUX 1.1 Pro Ultra via fal.ai) '
                  '~0,056 €. List prices of 2026-12-25.',
        caveats=(
            'Which flow you pick decides both the look and whether it costs money.',
            'qwen (Qwen-Image 2.1) is under a research licence: for tests only, '
            'nothing commercial, no client work.',
        ),
        requires=(
            'ComfyUI running',
            'GOOGLE_API_KEY / FAL_KEY for the paid flows',
        ),
        params=(
            Param("prompt", takes="text", desc="prompt text; falls back to the stdin value if omitted"),
            # "model", not "flow": a flow is what the builder makes (user 2026-12-09).
            # The models, the one a step starts on and where each runs are the registry's.
            Param("model", type="enum", default=_IMAGE_DEFAULT, choices=tuple(_IMAGE_MODELS), was=("flow",),
                  runs_on={name: "cloud" for name, flow in _IMAGE_MODELS.items() if flow.get("type") == "api"},
                  desc="which model makes the picture (local diffusion or external API)"),
            # Every setting below counts for the models whose workflow has it (_for_models): a
            # form shows a model's own settings and no others.
            # Ratio, size preset, size: in this order wherever a vocabulary has them (user
            # 2026-12-14). `format` held either a name or the pixels; two questions, two
            # fields (user 2026-12-09)
            Param("ratio", type="enum", choices=("square", "portrait", "landscape"), shapes=IMAGE_SHAPES, was=("format",),
                  desc="the proportions of the picture; empty = square"),
            Param("size_preset", type="enum", choices=IMAGE_PRESETS, only_when=_for_models("size_preset"),
                  choices_when={"model": {name: tuple(flow["sizes"]) for name, flow in _IMAGE_MODELS.items() if len(flow.get("sizes") or ()) > 1}},
                  desc="how large, for the models that make more than one size: 1k, 2k, 4k (the price rises with it); "
                       "empty = the model's largest"),
            Param("size", pair="x", was=("format",), shapes=SIZE_ONLY, follows=("ratio",), sizes=IMAGE_SIZES, only_when=_for_models("size"),
                  desc=f"exact pixels, WIDTHxHEIGHT ({IMAGE_SIZE_LIMITS[0]}-{IMAGE_SIZE_LIMITS[1]} each), e.g. 1024x768; overrides the ratio"),
            Param("batch_size", type="int", desc="number of images to generate", advanced=True, min=1, step=1, only_when=_for_models("batch_size")),
            Param("testrun", type="bool", desc="set '1' for a fast low-quality test run", advanced=True, only_when=_for_models("testrun")),
            # The generator always took these three; the Pilot image page sends them
            # with the same limits. No start: each flow has its own tuned steps and
            # cfg in its workflow, and an empty seed means a random one. In the paid
            # API flows cfg is their temperature, capped by the flow (cfg_max in the registry).
            Param("seed", type="int", advanced=True, only_when=_for_models("seed"),
                  desc="same seed + same settings = the same picture again; empty = random"),
            Param("steps", type="int", advanced=True, min=1, max=50, step=1, only_when=_for_models("steps"), shown=_model_shown("steps"),
                  desc="sampler steps; empty = the flow's own"),
            Param("cfg", advanced=True, min=1, max=15, step=0.5, only_when=_for_models("cfg"), shown=_model_shown("cfg"),
                  desc="how strictly the picture follows the prompt; empty = the flow's own"),
            Param("negative", advanced=True, long=True, only_when=_for_models("negative"),
                  desc="what must NOT be in the picture; added behind the flow's own negative text"),
            Param("style", choices_from="styles", only_when=_for_models("style"),
                  desc="a style pack name (volumes/styles/<name>): up to four reference images set the look"),
            Param("style_weight", default="0.7", advanced=True, min=0, max=1, step=0.05, only_when=_for_models("style_weight"),
                  desc="how strongly the reference images pull, 0-1"),
            Param("style_type", type="enum", default="style transfer", advanced=True, only_when=_for_models("style_type"),
                  choices=("style transfer", "strong style transfer", "style and composition", "composition"),
                  desc="what the reference images hand over: the look only, or the look and the layout"),
            Param("upscale", type="bool", advanced=True, only_when=_for_models("upscale"),
                  desc="enlarge the finished picture by half in the same run"),
            Param("facedetail", type="bool", advanced=True, only_when=_for_models("facedetail"),
                  desc="rework the faces in the same run"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="image",
    ),
    Op(
        name="image.upscale",
        family="image.edit",
        summary="Upscale an image (hybrid SDXL-Tile + UltraSharp).",
        plain="Enlarges a picture and sharpens it, without making it blurry.",
        bucket="image",
        group="transform",
        label="Upscale Image",
        runs_on='local-gpu',
        service='ComfyUI',
        requires=(
            'ComfyUI running',
        ),
        params=(
            # the range is the clamp in comfyui/transforms.py
            Param("factor", default="2", desc="scale factor 1.5–4.0", min=1.5, max=4, step=0.5),
            Param("prompt", takes="text", desc="optional guidance prompt"),
            # denoise, steps and cfg start where the flow stands (shown): named in the form, not sent
            Param("denoise", desc="refinement denoise 0.05–0.5 (default 0.2)", min=0.05, max=0.5, step=0.05,
                  shown=_flow_shown("upscale", "denoise")),
            Param("seed", type="int"),
            Param("steps", type="int", min=8, max=40, step=1, desc="sampler steps; empty = the flow's own",
                  shown=_flow_shown("upscale", "steps")),
            Param("cfg", min=1, max=12, step=0.5, desc="how strictly the tiles follow the prompt; empty = the flow's own",
                  shown=_flow_shown("upscale", "cfg")),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="image.expand",
        family="image.edit",
        summary="Outpaint / expand an image to a larger canvas (FLUX).",
        plain="Extends a picture beyond its edges, inventing more scenery around it (outpainting).",
        bucket="image",
        group="transform",
        label="Expand Image",
        runs_on='local-gpu',
        service='ComfyUI',
        caveats=(
            'The slowest of the image ops by a wide margin — check the measured time before putting it in a loop.',
            'The canvas is always square (target_size x target_size); the source is centred on it, whatever its size or shape.',
        ),
        requires=(
            'ComfyUI running',
        ),
        params=(
            Param("prompt", takes="text", desc="what to paint into the new area"),
            Param("target_size", type="int", default="1920", desc="target long edge in px", min=1, step=1, unit="px"),
            Param("feathering", type="int", desc="edge blend amount in px", min=0, step=1, unit="px",
                  shown=_flow_shown("expand", "feathering")),
            Param("seed", type="int"),
            Param("steps", type="int", desc="sampler steps; empty = the flow's own", shown=_flow_shown("expand", "steps")),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="video.generate",
        summary="Generate video via WAN 2.2 — text-to-video, image-to-video, or start+end frames.",
        plain="Turns a prompt (or a still image) into a short moving video clip.",
        bucket="video",
        group="generate",
        label="Generate Video",
        runs_on='local-gpu',
        service='ComfyUI (WAN 2.2)',
        caveats=(
            'Minutes per clip — with pixeltext.render the heaviest op in the vocabulary.',
            'Three modes: t2v, i2v and start+end frame.',
        ),
        requires=(
            'ComfyUI running',
        ),
        params=(
            Param("prompt", takes="text", desc="prompt; falls back to stdin"),
            Param("mode", type="enum", default="t2v", choices=("t2v", "i2v", "i2i2v"),
                  desc="t2v=text only, i2v=from start image, i2i2v=start+end frames"),
            Param("start_image", takes="image", desc="start frame ref (i2v / i2i2v)",
                  only_when={"mode": ("i2v", "i2i2v")}, required_when={"mode": ("i2v", "i2i2v")}),
            Param("end_image", takes="image", desc="end frame ref (i2i2v)", only_when={"mode": ("i2i2v",)},
                  required_when={"mode": ("i2i2v",)}),
            # the row counts for i2v only: the other modes have the fast graph and no other
            Param("motion", type="enum", default="fast", choices=("fast", "faithful"), only_when={"mode": ("i2v",)},
                  desc="fast = 4-step distillation, the prompt barely steers the movement; "
                       "faithful = camera and motion follow the prompt, 2-3x the time (i2v only)"),
            # Ratio, size and size preset as a clip has them (user 2026-12-11). The names stand
            # for VIDEO sizes (VIDEO_SIZES): portrait/landscape/square as an image has them are
            # 1152x768, three times the pixels the video flows are built for. Nothing chosen =
            # the size the flow is built for, as before.
            # ratio, frames, fps and steps start where the mode's flow stands (shown): the
            # form names the number instead of an empty field (user 2026-12-19), and the
            # step still sends nothing - a flow saved without them runs as it did
            Param("ratio", type="enum", choices=tuple(VIDEO_SIZES), shapes=CLIP_SHAPES, shown=_video_shown("ratio"),
                  desc="the proportions of the video; empty = the flow's own (square, start+end: landscape)"),
            Param("size_preset", type="enum", default="480p", choices=VIDEO_PRESETS, sets={"ratio": "landscape"},
                  desc="how large: the short side in pixels. 720p takes several times as long as 480p"),
            Param("size", pair="x", was=("format",), shapes=SIZE_ONLY, follows=("ratio", "size_preset"), sizes=VIDEO_SIZES,
                  desc="exact pixels, WIDTHxHEIGHT, e.g. 832x480; overrides ratio and size preset. "
                       "1280x720 runs and takes long, 1080x1080 was too much for this machine"),
            # not advanced: how long and how smooth is what a video is asked for first (user 2026-12-11)
            # The label says what the number counts; the field holds the number alone. A unit
            # in the field repeated the label ("FPS ... 30 fps") or stood in for it
            # ("Length ... 101 frames"), user 2026-12-16. The name stays `length` for the flows.
            Param("length", type="int", min=17, max=201, step=4, label="Frames", shown=_video_shown("length"),
                  desc="FRAMES, not seconds: 17-201, snapped to 4n+1; at 30 fps 121 frames = 4 s (default 101)"),
            Param("fps", type="int", desc="frames per second 8–60", min=8, max=60, step=1, shown=_video_shown("fps")),
            Param("seed", type="int", advanced=True),
            Param("steps", type="int", advanced=True, shown=_video_shown("steps"),
                  desc="sampler steps, split over the two passes; empty = the flow's own"),
            Param("negative", advanced=True, long=True, desc="what must NOT be in the video; added behind the flow's own negative text"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="any",
        output_type="video",
    ),
    Op(
        name="video.last_frame",
        summary="Extract the last frame of a video as an image ref — chains i2v videos "
                "(each new video starts from the previous one's final frame).",
        plain="Grabs the final still frame of a video, handy to keep a scene going into the next clip.",
        bucket="video",
        group="transform",
        label="Grab Last Frame",
        runs_on='local-cpu',
        service='ffmpeg',
        caveats=(
            'The way to chain i2v videos into one another.',
        ),
        params=(
            Param("position", type="enum", default="last", choices=("last", "first"),
                  desc="which frame to grab", advanced=True),
        ),
        consumes="one",
        input_type="video",
        output_type="image",
    ),

    # ----- Media finishing --------------------------------------------------
    Op(
        name="clip.generate",
        summary="Assemble one or more image/video refs into a single MP4 (Ken-Burns).",
        plain="Stitches several videos together into one clip, optionally laying a music track over it.",
        bucket="media",
        group="combine",
        label="Assemble Clip",
        runs_on='local-cpu',
        service='ffmpeg',
        caveats=(
            'Takes images and videos in the same list; the order follows the list, not the ids.',
        ),
        params=(
            Param("name", desc="output filename; auto-generated if omitted", advanced=True),
            # `resolution` mixed three questions in one word (1080p, story, 1280x720)
            Param("ratio", type="enum", default="landscape", choices=tuple(CLIP_SHAPES), shapes=CLIP_SHAPES,
                  was=("resolution",), was_values=_CLIP_RATIO_WAS, desc="the proportions of the clip: 16:9, 1:1 or 9:16"),
            Param("size_preset", type="enum", default="1080p", choices=tuple(CLIP_PRESETS), was=("resolution",), sets={"ratio": "landscape"},
                  desc="how large: the short side in pixels (4k = 2160)"),
            Param("size", pair="x", was=("resolution",), shapes=SIZE_ONLY, follows=("ratio", "size_preset"), sizes=CLIP_SIZES,
                  desc="exact pixels, WIDTHxHEIGHT, e.g. 1280x720; overrides ratio and size preset"),
            Param("durations", default="4", desc="per-input seconds (single or comma list)"),
            # an effect is off unless somebody asks for it (user 2026-12-04; was: pan)
            Param("animation", type="enum", default="none",
                  choices=("pan", "zoom_in", "zoom_out", "none"), desc="motion style"),
            Param("soundtrack", takes="audio", desc="optional audio ref to lay over the clip as its music "
                                     "track (handler support planned)"),
        ),
        consumes="many",
        input_type="any",
        output_type="video",
    ),
    Op(
        name="text.overlay",
        summary="Render multi-line text onto a flat-color background as a PNG.",
        plain="Writes text onto a colored background as a simple image card.",
        bucket="media",
        group="generate",
        label="Make Text Card",
        runs_on='local-cpu',
        service='Pillow',
        params=(
            Param("text", takes="text", desc="the text; falls back to stdin"),
            Param("size", pair="x", default="1080x1080", desc="the card, WIDTHxHEIGHT in px", shapes=SIZE_ONLY),
            Param("template", type="enum", default="dark",
                  choices=("dark", "darker", "light", "black"), desc="background theme"),
            Param("font", type="enum", default="bold",
                  choices=("bold", "bold-italic", "thin", "thin-italic")),
            # A value in px (user 2026-12-09). The words small, medium, large still read in
            # a flow written before; they follow the card's height, a number does not.
            Param("fontsize", type="int", desc="font size in px; empty = a twelfth of the card's height",
                  min=8, step=1, unit="px"),
            Param("layout", type="enum", default="left", choices=("left", "centered", "right")),
            Param("name", advanced=True, desc="file name of the result; empty = a generated one"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="image",
    ),
    Op(
        name="gif.create",
        summary="Animate multiple images into an animated GIF.",
        plain="Turns several images into one looping animated GIF.",
        bucket="media",
        group="combine",
        label="Make GIF",
        runs_on='local-cpu',
        service='ffmpeg / Pillow',
        params=(
            Param("durations", default="1", desc="per-frame seconds (single or comma list)"),
            Param("quality", type="enum", default="medium",
                  choices=("low", "medium", "high", "ultra")),
            # The form asks for both numbers; a flow may still give the width alone.
            Param("size", pair="x", desc="WIDTHxHEIGHT in px; empty = the size of the images"),
            Param("name", advanced=True, desc="file name of the result; empty = a generated one"),
        ),
        consumes="many",
        input_type="image",
        output_type="video",  # gif file; closest wire type
    ),
    Op(
        name="tts.speak",
        summary="Synthesize speech audio from text (piper/kokoro/chatterbox).",
        plain="Reads text out loud and saves it as an audio file (text-to-speech).",
        bucket="audio",
        group="generate",
        label="Speak Text",
        runs_on='local-cpu',
        service='piper / kokoro / chatterbox',
        caveats=(
            'The voice list depends on the engine; an empty voice picks one by language.',
        ),
        params=(
            Param("text", takes="text", desc="text to speak; falls back to stdin"),
            Param("language", type="enum", default="en", choices=("en", "de"), desc="the language of the text; the voices follow it"),
            Param("voice", type="enum", default="", choices=_TTS_VOICES,
                  desc="named voice (en=kokoro af_*/am_*, de=piper thorsten/kerstin); "
                  "empty = auto by language"),
            Param("format", type="enum", default="wav", choices=("wav", "mp3")),
            Param("engine", type="enum", default="auto",
                  choices=("auto", "piper", "kokoro", "chatterbox")),
            # a value that matters as that value, not a dial (user 2026-12-11)
            Param("speed", desc="rate multiplier (default 1.0)", min=0.5, max=2, step=0.1),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="audio",
    ),

    # ----- LLM (local control-plane) ---------------------------------------
    Op(
        name="llm.image_prompt",
        summary="Expand a short subject into one rich text-to-image prompt (local qwen).",
        plain="Takes a short idea and expands it into a rich, detailed prompt for image generation.",
        bucket="llm",
        group="generate",
        label="Generate Image Prompt",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        caveats=(
            'Writes the prompt, it does not draw — chain image.generate after it.',
        ),
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            Param("subject", takes="text", desc="the subject; falls back to the stdin value if omitted"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="llm.complete",
        summary="Free-form text completion (local qwen).",
        plain="Asks the local AI to write or answer something freely.",
        bucket="llm",
        group="generate",
        label="Generate Text (local)",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        caveats=(
            'No length limit by default; a cut answer is flagged as truncated in the run log.',
        ),
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            Param("prompt", takes="text", desc="the instruction; with input from a prior step both go to the model, instruction first"),
            Param("system", desc="system prompt", long=True),
            Param("temperature", desc="how freely the model words its answer (default 0.7)", min=0, max=2, step=0.1),
            # Not "advanced": this is the length dial. Hidden behind a sub-collapse
            # it looks like the model gave up, when the output was simply cut.
            Param("max_tokens", type="int",
                  desc="optional ceiling; empty = the model stops when the answer ends"),
            Param("think", type="bool", desc="let the model reason before it answers: slower, better on hard questions"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="llm.summarize",
        summary="Summarize the input text (local qwen, thin wrapper over llm.complete).",
        plain="Shortens a long text down to its key points.",
        bucket="llm",
        group="transform",
        label="Summarize Text",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            # how short: said in words or characters, the way a person asks for a summary
            # (user 2026-12-12). max_tokens stays as the hard ceiling of the answer.
            Param("length", type="int", min=1, desc="how long the summary may be at most, counted in `unit`; empty = as short as the text allows"),
            Param("unit", type="enum", default="words", choices=("words", "characters"), desc="what `length` counts"),
            Param("max_tokens", type="int", min=1, advanced=True, desc="hard ceiling of the answer in tokens; the summary is cut off there"),
        ),
        consumes="one",
        input_type="text",
        output_type="text",
    ),
    Op(
        name="llm.classify",
        summary="Classify the input text into one of the given labels (local qwen).",
        plain="Sorts a text into one of a set of labels you provide.",
        bucket="llm",
        group="analyze",
        label="Classify Text",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        caveats=(
            'Refuses an answer that is none of the labels — llm.complete is the op for free-form text.',
            "Handed its predecessor's own label as text, the model tends to echo that instead of choosing.",
        ),
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            Param("labels", required=True, desc="comma-separated candidate labels"),
        ),
        consumes="one",
        input_type="text",
        output_type="text",
    ),
    Op(
        name="llm.extract",
        summary="Extract structured fields from the input text as JSON (local qwen).",
        plain="Pulls specific facts (e.g. name, date, price) out of a text.",
        bucket="llm",
        group="analyze",
        label="Extract Facts",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        caveats=(
            'Returns JSON — chain data.pick to get a single field out of it.',
        ),
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            Param("fields", required=True, desc="comma-separated fields to extract"),
        ),
        consumes="one",
        input_type="text",
        output_type="text",
    ),
    Op(
        name="llm.translate",
        summary="Translate the input text to a target language (local qwen).",
        plain="Translates text into another language.",
        bucket="llm",
        group="transform",
        label="Translate Text",
        runs_on='local-gpu',
        service='llama.cpp (local qwen)',
        requires=(
            'llama-server running — llm.switch names the active profile',
        ),
        params=(
            Param("to", type="enum", required=True, choices=_TRANSLATE_LANGUAGES,
                  desc="target language", more="more available"),
        ),
        consumes="one",
        input_type="text",
        output_type="text",
    ),

    # ----- LLM (cloud — peripheral only, control-plane guardrail) -----------
    Op(
        name="cloud.complete",
        summary="Text completion via Claude (cloud; peripheral content tasks only).",
        plain="Asks a cloud AI (Claude) to write or answer something, for the few tasks the local model can't handle.",
        bucket="cloud",
        group="generate",
        label="Generate Text (cloud)",
        runs_on='cloud',
        service='Anthropic API (Claude)',
        cost='paid',
        cost_note='Per token, and the rate differs by model — the price list is shown with the op.',
        caveats=(
            'No temperature — the current models removed the sampling parameters.',
            'Answers are capped at 16000 tokens; a cut answer is flagged.',
        ),
        requires=(
            'ANTHROPIC_API_KEY',
        ),
        params=(
            Param("prompt", takes="text", desc="user prompt; falls back to stdin"),
            Param("system", desc="system prompt", long=True),
            Param("model", type="enum", default="sonnet", choices=("haiku", "sonnet", "opus")),
            # No temperature. Anthropic removed the sampling parameters on the
            # current models, and the SDK this runs against no longer accepts the
            # argument at all - offering a knob that can only fail is worse than
            # not offering it. The model's own sampling applies.
            Param("max_tokens", type="int"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="cloud.vision",
        summary="Describe / analyze an image with an optional question (Claude vision).",
        plain="Shows a cloud AI (Claude) an image and asks it to describe or analyze it.",
        bucket="cloud",
        group="analyze",
        label="Describe Image (cloud)",
        runs_on='cloud',
        service='Anthropic API (Claude)',
        cost='paid',
        cost_note='Per token, and the rate differs by model — the price list is shown with the op.',
        caveats=(
            'The answer is capped at 1024 tokens.',
            'Its parameter is called query, while cloud.complete calls it prompt.',
        ),
        requires=(
            'ANTHROPIC_API_KEY',
        ),
        params=(
            Param("query", takes="text", desc="what to ask about the image"),
            Param("model", type="enum", default="haiku", choices=("haiku", "sonnet", "opus")),
            Param("max_tokens", type="int",
                  desc="optional ceiling; empty = 1024 (cloud answers cost money)"),
        ),
        consumes="one",
        input_type="image",
        output_type="text",
    ),

    # ----- Data (generic table CRUD) ---------------------------------------
    Op(
        name="db.query",
        summary="Query rows from a table with filter/order/pagination.",
        plain="Looks up rows in a table that match a filter.",
        bucket="db",
        group="read",
        label="Find Rows",
        runs_on='local-service',
        service='Baserow',
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(
            Param("table", required=True, desc="table name or numeric id", choices_from="tables"),
            # One condition a row must meet: a field, how it is compared, the value. It was a
            # line of JSON to be typed (`{"Status": "new"}`): nobody knows a table's fields or
            # Baserow's comparisons by heart (user 2026-12-12). The handler still reads a
            # `filter` given as JSON, for a flow written before.
            Param("filter_field", choices_from="fields:table", label="Filter",
                  desc="only rows where this field meets the condition; empty = every row"),
            Param("filter_op", type="enum", default="equal", label="Comparison",
                  choices=("equal", "not_equal", "contains", "contains_not", "higher_than", "lower_than",
                           "date_after", "date_before", "empty", "not_empty"),
                  desc="how the field is compared with the value"),
            Param("filter_value", label="Value", only_when={"filter_op": ("equal", "not_equal", "contains", "contains_not",
                                                                          "higher_than", "lower_than", "date_after", "date_before")},
                  desc="what the field is compared with; a date as 2026-05-01, a yes/no field as true or false"),
            Param("order_by", desc="the field to sort by; a minus in front sorts downwards", choices_from="fields:table"),
            Param("size", type="int", default="50", desc="rows per page (max 200)", min=1, max=200, step=1),
            Param("all_pages", type="bool", advanced=True, desc="fetch every matching row, page after page, instead of the first `size`"),
        ),
        consumes="none",
        output_type="text",  # JSON rows
    ),
    Op(
        name="db.get",
        summary="Fetch a single row by id.",
        plain="Fetches one specific row from a table by its id.",
        bucket="db",
        group="read",
        label="Get Row",
        runs_on='local-service',
        service='Baserow',
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(
            Param("table", required=True, choices_from="tables"),
            Param("row_id", type="int", required=True),
        ),
        consumes="none",
        output_type="text",
    ),
    Op(
        name="db.insert",
        summary="Create a new row (field values from stdin JSON or 'data').",
        plain="Adds a new row to a table.",
        bucket="db",
        group="write",
        label="Add Row",
        runs_on='local-service',
        service='Baserow',
        effect='writes',
        caveats=(
            'Field values arrive as JSON — chain data.pick when they have to be built from an earlier step.',
        ),
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(
            Param("table", required=True, choices_from="tables"),
            Param("data", takes="text", desc="JSON field values; falls back to stdin"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="db.update",
        summary="Patch an existing row by id (partial update).",
        plain="Changes fields on an existing row.",
        bucket="db",
        group="write",
        label="Update Row",
        runs_on='local-service',
        service='Baserow',
        effect='writes',
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(
            Param("table", required=True, choices_from="tables"),
            Param("row_id", type="int", required=True),
            Param("data", takes="text", desc="JSON field values; falls back to stdin"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="db.delete",
        summary="Delete a row by id.",
        plain="Removes a row from a table.",
        bucket="db",
        group="write",
        label="Delete Row",
        runs_on='local-service',
        service='Baserow',
        effect='writes',
        caveats=(
            'Deletes without asking; the pipeline has no undo.',
        ),
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(
            Param("table", required=True, choices_from="tables"),
            Param("row_id", type="int", required=True),
        ),
        consumes="none",
        output_type="text",
    ),
    Op(
        name="db.list_fields",
        summary="Get the field schema for a table.",
        plain="Lists the columns (fields) a table has.",
        bucket="db",
        group="read",
        label="List Table Fields",
        runs_on='local-service',
        service='Baserow',
        requires=(
            'Baserow running',
            'BASEROW_TOKEN',
        ),
        params=(Param("table", required=True, choices_from="tables"),),
        consumes="none",
        output_type="text",
    ),

    # ----- Web & stock ------------------------------------------------------
    Op(
        name="web.search",
        summary="Search the web via local SearXNG.",
        plain="Searches the web (via your local SearXNG) and returns the hits.",
        bucket="web",
        group="read",
        label="Search Web",
        runs_on='local-service',
        service='SearXNG',
        requires=(
            'SearXNG running',
        ),
        params=(
            Param("query", takes="text", desc="search query; falls back to stdin"),
            Param("categories", type="enum", default="general", multi=True,
                  choices=("general", "news", "images", "videos", "science", "it", "map", "music", "files", "social media"),
                  desc="where to search", more="more available"),
            Param("limit", type="int", default="8", desc="how many hits to return", min=1, step=1),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="web.fetch",
        summary="Fetch a web page and return its text (cut at max_chars, and the "
                "cut is reported in the run log).",
        plain="Downloads a web page and strips it down to plain readable text.",
        bucket="web",
        group="read",
        label="Fetch Web Page",
        runs_on='cloud',
        service='the open web',
        caveats=(
            'Cuts at max_chars (20000 by default) and reports the true length.',
        ),
        params=(
            Param("url", takes="text", desc="page URL; falls back to stdin"),
            Param("max_chars", type="int", default="20000", min=1, step=1,
                  desc="length ceiling; a cut page reports its true length"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="text",
    ),
    Op(
        name="stock.search",
        summary="Search stock photos (Pexels / Pixabay) and download the hits into "
                "the stock store: one image ref per line.",
        plain="Searches stock-photo sites (Pexels/Pixabay) and brings the matching pictures into your library.",
        bucket="web",
        group="read",
        label="Search Stock Photos",
        runs_on='cloud',
        service='Pexels / Pixabay',
        requires=(
            'PEXELS_API_KEY / PIXABAY_API_KEY',
        ),
        caveats=(
            'A step that combines pictures (GIF, clip) takes all of them, a step that works on one picture takes the first.',
        ),
        params=(
            Param("query", takes="text", desc="search term; falls back to stdin"),
            Param("source", type="enum", default="pexels", choices=("pexels", "pixabay")),
            Param("count", type="int", default="5", desc="how many photos", min=1, max=20, step=1),
            Param("orientation", type="enum", default="landscape",
                  choices=("landscape", "portrait", "square")),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="image",  # one ref per hit
    ),
    Op(
        name="data.pick",
        summary="Take one value out of an earlier step's JSON (dotted path, list "
                "indices as numbers). The joint between ops that emit a structure "
                "and ops that want single values.",
        plain="Picks a single value out of an earlier step's result — the address of "
              "the first search hit, say.",
        bucket="data",
        group="analyze",
        label="Pick Value",
        runs_on='local-cpu',
        service='in-process',
        caveats=(
            'A missing path is an error unless `default` is set — an empty value would travel on unnoticed.',
            'A scalar travels on as itself, a branch as JSON.',
        ),
        params=(
            Param("path", required=True,
                  desc="dotted path, e.g. results.0.url; -1 is the last entry"),
            Param("default",
                  desc="value to emit when the path is missing; without it a "
                       "missing path is an error"),
        ),
        consumes="one",
        input_type="text",
        output_type="text",
    ),

    Op(
        name="stock.download",
        summary="Download a stock photo into a store as an image ref. Takes no "
                "stdin: image_url is the address of one photo. To search and "
                "download in one go there is stock.search.",
        plain="Downloads one stock photo whose address you have into your library so later steps can use it.",
        bucket="web",
        group="read",
        label="Download Stock Photo",
        runs_on='cloud',
        service='Pexels / Pixabay',
        caveats=(
            'Takes no stdin: the address stands in image_url, or comes from a data.pick step.',
        ),
        requires=(
            'PEXELS_API_KEY / PIXABAY_API_KEY',
        ),
        params=(
            Param("source", type="enum", required=True, choices=("pexels", "pixabay")),
            Param("image_url", takes="text", required=True, desc="full image URL"),
            Param("image_id", desc="stock API image id"),
        ),
        # Declares no stdin because the handler reads none. It previously claimed
        # one text input, which no wiring could satisfy: this op needs two single
        # values, and a search result is a LIST.
        # Pulling one field out of a JSON is a general need (the scheduled-publish
        # layer has the same one), so it belongs in its own field-pick op rather
        # than hidden inside this one - where nobody would look for it.
        consumes="none",
        output_type="image",
    ),

    # ----- Delivery (generalized notify) -----------------------------------
    Op(
        name="notify",
        summary="Send the previous step's output (type-aware) to a channel, no pause; pass it through.",
        plain="Sends the previous step's result (image/video/text) to a chat or by mail without pausing, just a heads-up.",
        bucket="delivery",
        group="write",
        label="Send Result",
        runs_on='gateway',
        service='OpenClaw gateway → Signal; SMTP → e-mail',
        effect='outward',
        caveats=(
            'An image with a caption goes as TWO messages: the picture, then the words. The gateway cuts a caption sent with media down to its first character.',
            'Passes its input through unchanged, so the chain continues.',
            'channel=email sends over SMTP, not the gateway: a picture or clip travels as an attachment, in one mail.',
        ),
        requires=(
            'the OpenClaw gateway container (chat channels)',
            'MORA02_SIGNAL_TARGET, unless ?target= is given',
            'for channel=email: MORA02_SMTP_HOST/USER/PASSWORD and MORA02_EMAIL_TARGET',
        ),
        params=(
            Param("channel", type="enum", default="signal", choices=("signal", "email"), desc="notify channel: signal (gateway) or email (SMTP)"),
            Param("target", desc="recipient (number or mail address); falls back to env MORA02_<CHANNEL>_TARGET"),
            Param("message", takes="text", desc="optional caption / text body"),
            Param("title", desc="optional title prepended to message"),
            Param("link", desc="optional link appended to message"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="any",
        output_type="any",  # passthrough
    ),
    # ----- LLM model switch (local control-plane) --------------------------
    Op(
        name="llm.switch",
        summary="Switch the active local LLM (llama.cpp profile), like the Pilot "
                "model switcher. Takes ~10-20s; the swap is global and persistent "
                "across the whole box. Passes stdin through unchanged.",
        plain="Swaps which local AI model is running (a bigger or smaller brain), then continues the chain.",
        bucket="llm",
        group="switch",
        label="Switch Local Model",
        runs_on='local-service',
        service='llama.cpp profile switcher',
        effect='writes',
        caveats=(
            'Takes the local model down for about a minute; no llm.* op can answer meanwhile.',
            'Passes its input through unchanged, so the chain continues.',
        ),
        requires=(
            'the profile watcher on the host (/opt/mora02/llm-switch)',
        ),
        params=(
            Param("profile", type="enum", required=True, choices=_LLM_PROFILES,
                  desc="target llama.cpp profile to load"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="any",
        output_type="any",  # passthrough: emits its stdin unchanged
    ),

    # ----- Music generation (local, ComfyUI ACE-Step) ----------------------
    Op(
        name="music.generate",
        summary="Generate music/song audio from style tags + optional lyrics via "
                "ComfyUI ACE-Step 1.5 (local).",
        plain="Composes an original piece of music from a description (mood, tempo, optional lyrics).",
        bucket="audio",
        group="generate",
        label="Generate Music",
        runs_on='local-gpu',
        service='ComfyUI (music flow)',
        caveats=(
            'Style tags carry further than full sentences; lyrics are optional.',
        ),
        requires=(
            'ComfyUI running',
        ),
        params=(
            Param("prompt", takes="text", desc="music style/genre tags; falls back to the stdin value"),
            Param("lyrics", takes="text", desc="lyrics text; empty = instrumental"),
            Param("duration", type="int", default="30", desc="length in seconds", step=1, unit="s"),
            Param("bpm", type="int", default="120", desc="tempo in beats per minute", step=1, unit="bpm"),
            Param("key", type="enum", default="C major", choices=_MUSIC_KEYS, desc="musical key and scale",
                  more="more available"),
            Param("time_signature", type="enum", default="4/4", choices=tuple(MUSIC_TIME_SIGNATURES),
                  desc="time signature: 4/4 is the usual one, 3/4 a waltz, 6/8 swaying"),
            # A short list by choice (user 2026-12-08): the model takes 50 languages,
            # a pulldown of 50 helps nobody. Another one is one more entry here; the
            # full list is the `language` input of TextEncodeAceStepAudio1.5.
            Param("language", type="enum", default="en",
                  choices=("en", "de", "fr", "es", "it", "sv", "zh", "ko"),
                  desc="lyrics language", more="more available"),
            Param("steps", type="int", default="8", desc="sampler steps (turbo default 8)", advanced=True),
            Param("seed", type="int", advanced=True),
            # Ranges: what the encoder node takes, narrowed where its own limit says
            # nothing (cfg up to 100, top_p up to 2000). cfg_scale and temperature have
            # no start: empty = the flow's own. The three sieves show the flow's values
            # (user 2026-12-09); test_vocab_defaults holds them against ace_music.json.
            Param("cfg_scale", desc="how strictly the piece follows prompt and lyrics (flow: 2.0)", advanced=True, min=1, max=10, step=0.5),
            Param("temperature", desc="how much chance the model allows (flow: 0.85)", advanced=True, min=0, max=2, step=0.05),
            Param("top_p", default="0.9", desc="only the likeliest continuations, up to this share", advanced=True, min=0, max=1, step=0.05),
            Param("top_k", type="int", default="0", desc="only the k likeliest continuations (0 = off)", advanced=True, min=0, max=100, step=1),
            Param("min_p", default="0", desc="drops what is far less likely than the best candidate (0 = off)", advanced=True, min=0, max=1, step=0.05),
            Param("ref_audio", takes="audio", desc="optional reference-audio ref for timbre transfer"),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="audio",
    ),

    # ----- Publishing (external channels) ----------------------------------
    Op(
        name="publish.linkedin",
        summary="Publish an image or text post to LinkedIn (UGC API). Stdin takes "
                "either an image ref or the post text (optional — omit both and "
                "pass ?text=). Returns the post URL.",
        plain="Posts text (and optionally an image) to LinkedIn and returns the post link.",
        bucket="publish",
        group="write",
        label="Post to LinkedIn",
        runs_on='cloud',
        service='LinkedIn UGC API',
        effect='outward',
        caveats=(
            'Publishes publicly, and nothing here can take it back.',
            'An asset ref on stdin becomes an image post; any other value becomes the text.',
        ),
        requires=(
            'MORA02_LINKEDIN_TOKEN (expires after about 60 days)',
            'MORA02_LINKEDIN_AUTHOR',
        ),
        params=(
            Param("text", takes="text", desc="post caption/body text (often a {\"from\": <llm step>} ref)"),
            Param("media", takes="any", desc="asset ref of the picture to post when none arrives on stdin "
                                "(a scheduled run hands it in as {\"arg\": \"media\"})"),
            Param("author", desc="author URN urn:li:person:…; falls back to env MORA02_LINKEDIN_AUTHOR"),
            Param("visibility", type="enum", default="PUBLIC",
                  choices=("PUBLIC", "CONNECTIONS"), desc="post visibility"),
        ),
        consumes="one",
        consumes_optional=True,
        # "any", not "image": an asset ref on stdin becomes an image share, any
        # other value becomes the post text (the handler discriminates on the
        # asset:// prefix, exactly as notify does). Declaring "image" made the
        # builder refuse the commonest wiring of all - an llm step into a post.
        input_type="any",
        output_type="text",  # the post URL
    ),

    # ----- 3D typography (Blender PixelText worker) ------------------------
    Op(
        name="pixeltext.render",
        summary="Render a 3D pixel-cube text/word animation via the Blender "
                "PixelText worker (GPU). Text on stdin or ?text=. Returns an "
                "MP4 (or PNG) asset ref.",
        plain="Renders your word(s) as chunky 3D pixel-cube typography, as a short animated video.",
        bucket="blender",
        group="generate",
        label="Render Pixel Text",
        runs_on='local-gpu',
        service='Blender PixelText worker',
        caveats=(
            'Minutes per render — one of the two slowest ops.',
        ),
        requires=(
            'the Blender worker container',
        ),
        params=(
            # Everything the Pilot's PixelText page sets (pages/pixeltext.html, pxBuildConfig) and
            # the Blender script reads (apps/blender-worker/scripts/pixeltext_blender.py): the
            # form shows what the op can do (user 2026-12-11). Starts and ranges are the page's
            # and the script's own, so a step that says nothing renders as before. `only_when`
            # repeats what the page hides and the script ignores: timing per mode, and the look
            # a .blend template brings along itself.
            Param("text", takes="text", desc="the word(s) to render; falls back to stdin. In "
                  "multi mode, split on '/' into a word sequence"),
            Param("mode", type="enum", default="single", choices=("single", "multi"),
                  desc="single word, or a multi-word transition sequence (split "
                  "text on '/'). multi animates on its own; single is static "
                  "unless an effect_* below is on"),
            Param("template", type="enum", default="", choices=_PIXELTEXT_TEMPLATES,
                  desc="Blender .blend template (empty = worker procedural default); a template "
                       "brings its own colours, material, camera and render quality"),
            Param("transition", type="enum", default="shuffle", choices=("shuffle", "fade", "wave"),
                  only_when={"mode": ("multi",)}, desc="how one word gives way to the next: random in/out, random stagger, or a wave"),
            Param("hold_time", default="2", min=0.5, max=10, step=0.5, unit="s", only_when={"mode": ("multi",)},
                  desc="how long each word stays, in seconds"),
            Param("transition_time", default="1", min=0.3, max=5, step=0.1, unit="s", only_when={"mode": ("multi",)},
                  desc="how long the change from word to word takes, in seconds"),
            Param("duration", type="int", default=5, min=1, max=30, step=1, unit="s", only_when={"mode": ("single",)},
                  desc="length of the clip in seconds (single mode)"),
            Param("cube_color", type="color", default="#FFFFFF", only_when={"template": ("",)}, desc="pixel cube color (hex)"),
            Param("bg_color", type="color", default="#000000", only_when={"template": ("",)}, desc="background color (hex)"),
            Param("size", pair="x", default="1080x1080", shapes=SIZE_ONLY,
                  desc="the picture, WIDTHxHEIGHT in px (320-3840 wide, 240-2160 high)"),
            Param("fps", type="enum", default="30", choices=("24", "30", "60"), desc="frames per second"),
            Param("render_format", type="enum", default="MP4", choices=("MP4", "PNG"),
                  desc="animated MP4 or single-frame PNG"),
            Param("quality", type="enum", default="mid", choices=("low", "mid", "high"), only_when={"template": ("",)},
                  desc="render samples: low is quick and grainy, high takes longest"),
            Param("camera", type="enum", default="PERSP", choices=("PERSP", "ORTHO"), advanced=True, only_when={"template": ("",)},
                  desc="perspective or flat (orthographic) view"),
            Param("loop", type="bool", default=False, advanced=True, only_when={"mode": ("multi",)},
                  desc="the last word gives way to the first again, so the clip can run in a loop"),
            Param("camera_distance", default="0", min=0, max=100, step=1, advanced=True,
                  desc="how far the camera stands back; 0 = fitted to the text"),
            Param("emission", default="0", min=0, max=10, step=0.5, advanced=True, only_when={"template": ("",)},
                  desc="how strongly the cubes glow by themselves (0 = lit by the lamps only)"),
            Param("gap", default="0", min=0, max=1, step=0.05, advanced=True, only_when={"template": ("",)},
                  desc="space between the cubes; 1 = one full cube apart"),
            Param("spread", default="1", min=0.5, max=5, step=0.5, advanced=True,
                  desc="how far the cubes fly apart in a shuffle (1 = as built)"),
            Param("motion_blur", type="bool", default=False, advanced=True, desc="blur moving cubes as a camera would"),
            # Motion while a word stands: without one of these a single word renders as a
            # motionless clip. multi mode animates via word transitions regardless.
            Param("effect_pulse", type="bool", default=False,
                  desc="pulse the cube size while a word stands - adds motion", advanced=True),
            Param("effect_float", type="bool", default=False,
                  desc="bob/float the cubes while a word stands - adds motion", advanced=True),
            Param("motion_blur_shutter", default="0.5", min=0.1, max=2, step=0.1, advanced=True,
                  only_when={"motion_blur": ("true",)}, desc="how long the shutter stays open: more = longer streaks"),
            Param("pulse_min", default="0.7", min=0.3, max=1, step=0.05, advanced=True, only_when={"effect_pulse": ("true",)},
                  desc="smallest cube size of a pulse (1 = full size)"),
            Param("pulse_max", default="1.3", min=1, max=2, step=0.05, advanced=True, only_when={"effect_pulse": ("true",)},
                  desc="largest cube size of a pulse (1 = full size)"),
            Param("float_amplitude", default="0.3", min=0.1, max=1, step=0.05, advanced=True, only_when={"effect_float": ("true",)},
                  desc="how far the cubes bob"),
            Param("effect_shuffle", type="bool", default=False, only_when={"mode": ("single",)},
                  desc="single mode: random blink in/out loop — adds motion", advanced=True),
        ),
        consumes="one",
        consumes_optional=True,
        input_type="text",
        output_type="video",
    ),

    Op(
        name="image.edit",
        family="image.edit",
        summary="Edit an existing image from a prompt (Gemini image models).",
        plain="Changes a picture you already have — e.g. put a blue hat on the rabbit — instead of drawing a new one.",
        bucket="image",
        group="transform",
        label="Prompt Edit",
        runs_on='cloud',
        service='ComfyUI → Gemini image models',
        cost='paid',
        cost_note='Per image, by the flow it uses. The default nanban (Nano Banana 2) '
                  'is ~0,063 € at 1K and ~0,094 € at 2K; nanban-pro ~0,125 € at 1K and '
                  '2K, ~0,224 € at 4K. List prices of 2026-12-25.',
        requires=(
            'ComfyUI running',
            'GOOGLE_API_KEY',
        ),
        status="wired",
        params=(
            Param("prompt", takes="text", required=True,
                  desc="what to change about the incoming image, e.g. 'add a blue hat'"),
            Param("model", type="enum", default="nanban", was=("flow",),
                  choices=("nanban", "nanban-pro"), desc="editing model (external API)"),
            Param("ratio", type="enum", choices=("square", "portrait", "landscape"), shapes=IMAGE_SHAPES, was=("format",),
                  desc="the proportions of the result; empty = keep the source's"),
            Param("temperature", desc="how freely the model reinterprets, 0.0-2.0", min=0, max=2, step=0.1),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="image.cutout",
        family="image.edit",
        summary="Cut the subject out of an image and return a PNG with an alpha channel.",
        plain="Frees the main subject from its background and hands on a picture with a see-through background.",
        bucket="image",
        group="transform",
        label="Remove Background",
        runs_on='local-gpu',
        service='ComfyUI',
        requires=(
            'ComfyUI running',
        ),
        status="wired",
        params=(
            Param("model", type="enum", default="isnet", choices=("isnet", "u2net", "human", "anime", "silueta", "inspyrenet",), desc="matting model; 'human' for people, 'inspyrenet' is finer on hair and fur but slower"),
            Param("device", type="enum", default="CUDA", choices=("CUDA", "CPU",), desc="where the matting model runs; ignored by inspyrenet", advanced=True),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="image.erase",
        family="image.edit",
        summary="Remove the subject from an image and fill the gap with the surrounding scene (Flux Fill).",
        plain="Takes the main subject out of a picture and paints the background back in where it stood.",
        bucket="image",
        group="transform",
        label="Erase Subject",
        runs_on='local-gpu',
        service='ComfyUI',
        caveats=(
            'Needs a recognisable subject; on an empty scene it has nothing to remove.',
        ),
        requires=(
            'ComfyUI running',
        ),
        status="wired",
        params=(
            Param("prompt", takes="text", desc="what the emptied area should show; omit for a plain continuation of the scene"),
            Param("model", type="enum", default="isnet", choices=("isnet", "u2net", "human", "anime", "silueta",), desc="which model decides where the subject is"),
            Param("grow", type="int", default="90",
                  desc="how many pixels the hole is widened. Not cosmetic: at a small "
                       "value the subject's silhouette stays readable, and a fill model "
                       "reads a subject-shaped hole as an invitation to paint one"),
            Param("seed", type="int", desc="fix the noise to repeat the same fill"),
            Param("steps", type="int", desc="sampling steps; more is slower and slightly cleaner"),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="image.facefix",
        family="image.edit",
        summary="Re-render the faces in an image at higher detail, leaving the rest untouched.",
        plain="Sharpens the faces in a picture — useful when people stand far enough away that their features came out mushy.",
        bucket="image",
        group="transform",
        label="Fix Faces",
        runs_on='local-gpu',
        service='ComfyUI',
        caveats=(
            'Touches faces only; the rest of the picture is left alone.',
        ),
        requires=(
            'ComfyUI running',
        ),
        status="wired",
        params=(
            Param("prompt", takes="text", desc="what the refined face should look like; omit for a plain detail pass"),
            Param("denoise", default="0.4", desc="how far the face may change, 0.1-0.6; past roughly 0.6 it stops being the same person",
                  min=0.1, max=0.6, step=0.05),
            Param("seed", type="int", desc="fix the noise to repeat the same pass"),
            Param("steps", type="int", desc="sampling steps for the face crop"),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="source.find",
        summary="Pick a named file out of a store by path or pattern, never by date.",
        plain="Fetches exactly the file you asked for - the product photo for SKU 4711 - instead of whatever happened to be made last.",
        bucket="source",
        group="read",
        label="Find File",
        runs_on="local-cpu",
        service="the asset stores",
        caveats=(
            "pick=one is the default and refuses an ambiguous match: it lists the candidates instead of choosing one for you.",
            "Sorting for first/last is alphabetical by path, not by modification date - that is the whole difference to source.file.",
            "Without ?project= a store has no customer border: asset://library/kunde-b/... is a valid ref for anyone who can reach the store. With ?project=kunde-a the library is narrowed to that folder - foreign hits vanish from a pattern rather than being refused by name, and an explicitly named foreign path is refused.",
        ),
        status="wired",
        params=(
            Param("store", default="library", desc="logical store to look in", choices_from="stores"),
            Param("path", desc="exact path inside the store, e.g. kunde-a/produktfotos/4711.png"),
            Param("match", desc="glob instead of an exact path, e.g. kunde-a/produktfotos/*.png"),
            Param("pick", type="enum", default="one", choices=("one", "first", "last", "all",), desc="what to do when the pattern matches more than one file"),
        ),
        consumes="none",
        output_type="any",
    ),
    Op(
        name="image.render",
        summary="Work a sketch up into a finished image with ControlNet (local SDXL): the lines stay, the prompt decides the look.",
        plain="Takes a drawing as the skeleton and paints a finished picture over it. What it looks like comes from your prompt, the composition from your lines.",
        bucket="image",
        group="transform",
        label="Render Sketch",
        runs_on="local-gpu",
        service="ComfyUI (SDXL + ControlNet Union)",
        requires=(
            "ComfyUI running",
            "controlnet-union-sdxl-1.0-promax.safetensors in models/controlnet",
        ),
        status="wired",
        params=(
            Param("prompt", takes="text", required=True, desc="the look: style, colours, mood, materials - the composition comes from the sketch"),
            # concept: what the handler ran on while this said "photo" (audit 2026-12-04)
            Param("model", type="enum", default="concept", choices=("photo", "epic", "concept",), was=("flow",),
                  desc="the SDXL checkpoint = the look family: photo, epic realism, concept art"),
            Param("strength", default="0.7", desc="how firmly the model keeps to the lines, 0-1", min=0, max=1, step=0.05),
            Param("control", type="enum", default="scribble", choices=("scribble", "lineart", "canny", "auto"),
                  desc="which head of the Union model reads the drawing: scribble for loose strokes, lineart for clean lines"),
            Param("prepare", type="bool", default="true", advanced=True,
                  desc="turn the sketch into white lines on black first (what the control heads expect); off for a map you made yourself"),
            Param("end_percent", default="0.7", desc="after this share of the denoising the lines may be let go, 0-1", advanced=True, min=0, max=1, step=0.05),
            Param("style", choices_from="styles", desc="a style pack name (volumes/styles/<name>): up to four reference images feed the IPAdapter", advanced=True),
            Param("style_weight", default="0.7", desc="how strongly the reference images pull, 0-1", advanced=True, min=0, max=1, step=0.05),
            Param("ratio", type="enum", choices=("square", "portrait", "landscape"), shapes=IMAGE_SHAPES, was=("format",),
                  desc="the proportions of the canvas; empty = the sketch's own"),   # with the other ratios, not under advanced (user 2026-12-14)
            Param("seed", type="int", desc="fixed seed for a repeatable result", advanced=True),
            Param("steps", type="int", desc="sampler steps; empty = the flow's own", advanced=True,
                  shown=_model_shown("steps", ("photo", "epic", "concept"))),
            Param("cfg", advanced=True, min=1, max=15, step=0.5, desc="how strictly the picture follows the prompt; empty = the flow's own",
                  shown=_model_shown("cfg", ("photo", "epic", "concept"))),
        ),
        consumes="one",
        input_type="image",
        output_type="image",
    ),
    Op(
        name="llm.vision",
        summary="Describe / analyze an image with an optional question (local qwen, vision projector).",
        plain="Shows the local AI an image and asks it to describe or analyze it. Nothing leaves the machine.",
        bucket="llm",
        group="analyze",
        label="Describe Image (local)",
        runs_on="local-gpu",
        service="llama.cpp (local qwen + mmproj)",
        caveats=(
            "Its parameter is called query, like cloud.vision - the two are drop-in replacements for each other.",
            "Thinking is off for this op: a long think would eat the token budget before the answer.",
        ),
        requires=(
            "llama-server started with LLAMA_ARG_MMPROJ - /props must report vision: true",
        ),
        status="wired",
        params=(
            Param("query", takes="text", desc="what to ask about the image; empty = describe it in detail"),
            Param("max_tokens", type="int", desc="optional ceiling; empty = the model stops where the answer ends"),
            Param("temperature", advanced=True, min=0, max=2, step=0.1, desc="how freely the model words its answer; empty = 0.7"),
        ),
        consumes="one",
        input_type="image",
        output_type="text",
    ),
    # <<< add-vocab: scripts/add-vocab.py inserts new Op() entries above this line >>>
)


# ============================================================================
# Defaults the drawn forms decide
# ============================================================================
# Which of its allowed values a parameter STARTS on is decided where its form is
# drawn: a row named `row-pulldown-half (animation=none)` in Penpot. The gallery
# compiler (scripts/penpot-to-gallery.py) checks such a start against this
# registry and writes the valid ones to defaults/vocab_defaults.json next to this
# module: {"<op>": {"<param>": <value>}}. That file is laid over the defaults
# declared above, so there is one place a default is read from - here - whoever
# set it.
#
# The file is read again whenever it changes, so a start drawn in Penpot holds
# from the next compile on, without building or restarting anything. For that
# a container mounts the folder and names it in MORA02_VOCAB_DEFAULTS_DIR (the
# folder, not the file: the compiler replaces the file, and a mounted file
# would keep showing the old one). Without the variable the copy that shipped
# with the package is read - a fresh clone works, it just is not live.
#
# What a parameter IS (type, choices) stays declared above; the file can only
# pick among what the declaration allows. An entry that does not fit (unknown
# op or param, a value outside the choices, the wrong type) is skipped and
# listed in skipped_defaults(): a stale file must not keep the runner from
# starting, and must not smuggle in a value the handler never saw.

_DEFAULTS_DIR = os.environ.get("MORA02_VOCAB_DEFAULTS_DIR")
_DEFAULTS_FILE = (Path(_DEFAULTS_DIR) if _DEFAULTS_DIR else Path(__file__).with_name("defaults")) / "vocab_defaults.json"


def _fits(param: Param, value: Any) -> bool:
    """Whether `value` is one this parameter can start on."""
    if param.choices and param.multi:
        return isinstance(value, str) and value != "" and all(v.strip() in param.choices for v in value.split(","))
    if param.choices:
        return value in param.choices
    if param.min is not None or param.max is not None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return False
        if isinstance(value, bool) or (param.min is not None and number < param.min) or (param.max is not None and number > param.max):
            return False
    if param.type == "bool":
        return isinstance(value, bool)
    if param.type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, str) and value != ""


def _with_defaults(ops: tuple[Op, ...], table: Any) -> tuple[tuple[Op, ...], list[str]]:
    """`ops` with the defaults of `table` laid over, and the entries that did not fit."""
    skipped: list[str] = []
    if not isinstance(table, dict):
        return ops, ["the file holds no table of ops"]
    by_name = {op.name: op for op in ops}
    for op_name, entries in table.items():
        op = by_name.get(op_name)
        if op is None or not isinstance(entries, dict):
            skipped.append(f"{op_name}: no such op")
            continue
        params = {p.name: p for p in op.params}
        for name, value in entries.items():
            if name not in params:
                skipped.append(f"{op_name}.{name}: no such param")
            elif params[name].shown:
                # it hangs on the model or mode; one value for all would overrule each one's own
                skipped.append(f"{op_name}.{name}: every flow brings its own")
            elif not _fits(params[name], value):
                skipped.append(f"{op_name}.{name}: {value!r} is no value of it")
            else:
                params[name] = replace(params[name], default=value)
        by_name[op_name] = replace(op, params=tuple(params.values()))
    return tuple(by_name[op.name] for op in ops), skipped


def _read_defaults() -> Any:
    """The table in the defaults file; {} where there is none, None where it cannot be read."""
    try:
        return json.loads(_DEFAULTS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None


def _stamp() -> Any:
    """What tells one state of the defaults file from the next (None: no file)."""
    try:
        st = _DEFAULTS_FILE.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


_DECLARED = _OPS   # as written above, before any drawn form had its say
# (stamp of the file, ops, ops by name, skipped entries): replaced as a whole, never changed
_STATE: tuple[Any, tuple[Op, ...], dict[str, Op], list[str]] = (object(), _DECLARED, {op.name: op for op in _DECLARED}, [])


def _live() -> tuple[Any, tuple[Op, ...], dict[str, Op], list[str]]:
    """The vocabulary as it holds now: the declaration with the current defaults file over it.

    One stat per call; the file is read again only when it changed. A file that
    cannot be read just then (half-written, broken) changes nothing: the defaults
    that held go on holding, and the next change of the file is looked at again."""
    global _STATE
    stamp = _stamp()
    if stamp != _STATE[0]:
        table = _read_defaults()
        if table is None:
            _STATE = (stamp, *_STATE[1:])
        else:
            ops, skipped = _with_defaults(_DECLARED, table)
            _STATE = (stamp, ops, {op.name: op for op in ops}, skipped)
    return _STATE


def defaults_for(name: str) -> dict[str, str]:
    """What an op runs on where a flow says nothing: {param: value}, as a flow would send it.

    The ONE place a default is taken from at run time (the step dispatcher of the
    script-runner fills a step's missing params with it), so the flow builder, a batch
    run, an agent and a slash command all get the same value. Values are strings, the
    way they arrive in a step's query; a param without a default, or with an empty one,
    is left out - "not said" stays "not said" for the handler."""
    op = _live()[2].get(name)
    out: dict[str, str] = {}
    for p in op.params if op else ():
        if p.default is None or p.default == "":
            continue
        out[p.name] = str(p.default).lower() if isinstance(p.default, bool) else str(p.default)
    return out


def skipped_defaults() -> list[str]:
    """Entries of the defaults file that were not taken, with the reason."""
    return list(_live()[3])


# ============================================================================
# Lookup + validation
# ============================================================================


def all_ops() -> tuple[Op, ...]:
    """Every registered op, in declaration order."""
    return _live()[1]


def op_names() -> set[str]:
    """The set of ALL registered op names (wired + planned)."""
    return set(_live()[2])


def wired_op_names() -> set[str]:
    """Names of ops that must have a script-runner handler (drift-check target)."""
    return {op.name for op in _DECLARED if op.status == "wired"}


def get_op(name: str) -> Op | None:
    return _live()[2].get(name)


def is_wired(name: str) -> bool:
    """True if the op is registered AND runnable today (has a handler)."""
    op = _live()[2].get(name)
    return op is not None and op.status == "wired"


def to_dict() -> dict[str, Any]:
    """Serialize the whole vocabulary (for ``GET /pipeline/ops`` / front-ends)."""
    # `groups` goes along so a front-end lists the vocabulary in the declared
    # order without keeping a copy of that order itself.
    # `families` likewise: a family's name, and its ops in the order of its mode.
    names = {op.name for op in _live()[1]}
    families = {key: {"label": fam["label"], "ops": [n for n in fam["ops"] if n in names]} for key, fam in FAMILIES.items()}
    return {"groups": list(GROUPS), "families": families, "ops": [op.to_dict() for op in _live()[1]]}


def slim(after: str | None = None) -> list[dict[str, Any]]:
    """The vocabulary as a model can hold it: the runnable ops, one entry each.

    The full table (``to_dict``) is twelve thousand tokens; this is under three.
    What a model needs to CHOOSE a step is the op's name, what it does in plain
    words, what goes in and comes out, and which parameters it must fill; what
    it may fill is named, not described. ``after`` narrows the list to the ops
    that can follow a given op: those reading nothing on stdin, or whose input
    type matches its output. That turns "write a flow" into "which of these
    fits here" - a choice, which a small model makes well; authorship, which it
    does not (analysis of 2026-08-28).
    """
    _, ops_now, by_name, _ = _live()
    prev = by_name.get(after) if after else None
    out: list[dict[str, Any]] = []
    for op in ops_now:
        if op.status != "wired":
            continue
        if prev is not None and op.consumes != "none" and op.input_type not in ("any", prev.output_type):
            continue
        needs = []
        for p in op.params:
            if p.required:
                d: dict[str, Any] = {"name": p.name, "desc": p.desc}
                if p.choices:
                    d["choices"] = list(p.choices)
                needs.append(d)
        may = []
        for p in op.params:
            if not p.required and not p.advanced:
                d = {"name": p.name}
                if p.choices:
                    d["choices"] = list(p.choices)
                if p.default not in (None, ""):
                    d["default"] = p.default
                may.append(d)
        entry: dict[str, Any] = {
            "op": op.name,
            "does": op.plain or op.summary,
            "in": op.input_type if op.consumes != "none" else "nothing",
            "out": op.output_type,
            "cost": op.cost,
            "effect": op.effect,
        }
        if op.consumes == "many":
            entry["in"] = f"several {op.input_type}"
        if needs:
            entry["needs"] = needs
        if may:
            entry["may"] = may
        out.append(entry)
    return out


def current_names(name: str, params: dict[str, Any]) -> dict[str, Any]:
    """`params` with every former parameter name (Param.was) replaced by today's.

    Where one former name now belongs to several parameters (format -> ratio, size)
    the VALUE decides: a parameter with choices takes the values among its choices
    (or its was_values, translated), the free one takes the rest - also a value
    only known at run time ({"from": ...}, {"arg": ...}), which is why the handlers
    still read a name in the free field. An unknown op or key is left as it is:
    saying so is validate_op's job. Writing the old and the new name side by side
    is refused - nobody can tell which counts.
    """
    op = _live()[2].get(name)
    if op is None:
        return params
    heirs: dict[str, list[Param]] = {}
    for p in op.params:
        for old in p.was:
            heirs.setdefault(old, []).append(p)
    out: dict[str, Any] = {}
    for key, value in params.items():
        new = key
        if key in heirs:
            word = value.strip().lower() if isinstance(value, str) else None
            picky = [p for p in heirs[key] if p.choices]
            free = [p for p in heirs[key] if not p.choices]
            heir = next((p for p in picky if word is not None and (word in p.choices or word in (p.was_values or {}))), None)
            heir = heir or (free or picky)[0]
            if heir.choices and word is not None:
                value = (heir.was_values or {}).get(word, word)
            new = heir.name
        if new in out or (new != key and new in params):
            raise PipelineError(f"op {name!r}: {key!r} is the former name of {new!r}; write only {new!r}")
        out[new] = value
    return out


def validate_op(
    name: str, params: dict[str, Any], *, ref_params: "set[str] | frozenset[str]" = frozenset()
) -> None:
    """Validate one op invocation against the vocabulary. Raises PipelineError.

    Checks: the op exists, every supplied param is known (catches typos), required
    params are present, and enum params hold an allowed value. Stdin/env fallbacks
    mean most params are not hard-required — that is intentional.

    Params supplied as step-output references (a spec value ``{"from": "<id>"}``)
    pass their NAMES in ``ref_params``: they count as present (satisfy required)
    but are not enum/value-checked, since their value is only known at run time.
    """
    by_name = _live()[2]
    op = by_name.get(name)
    if op is None:
        known = ", ".join(sorted(by_name)) or "(none)"
        raise PipelineError(f"unknown op {name!r}; known ops: {known}")

    known_params = {p.name for p in op.params}
    for key in (*params, *ref_params):
        if key not in known_params:
            allowed = ", ".join(sorted(known_params)) or "(none)"
            raise PipelineError(
                f"op {name!r}: unknown param {key!r}; allowed: {allowed}"
            )
    for p in op.params:
        if p.required and p.name not in params and p.name not in ref_params:
            raise PipelineError(f"op {name!r}: missing required param {p.name!r}")
        said = [v.strip() for v in str(params[p.name]).split(",")] if p.multi and p.name in params else [str(params.get(p.name))]
        if p.choices and p.name in params and not all(v in p.choices for v in said):
            raise PipelineError(
                f"op {name!r}: param {p.name!r}={params[p.name]!r} not in "
                f"{list(p.choices)}"
            )
    # What hangs on another parameter (only_when, choices_when). The other one's value
    # is the literal that is set, else its default; where it comes from a step before
    # (ref_params) nothing is known yet and the handler stays the one that refuses.
    for p in op.params:
        if p.name not in params or _blank(params[p.name]):
            continue
        for other, counts_for in (p.only_when or {}).items():
            if other in ref_params:
                continue
            now = _held(op, other, params)
            if now not in counts_for:
                raise PipelineError(
                    f"op {name!r}: param {p.name!r} does not count while {other}={now!r}; "
                    f"it counts for {other} in {list(counts_for)}"
                )
        for other, offers in (p.choices_when or {}).items():
            if other in ref_params:
                continue
            now = _held(op, other, params)
            if str(params[p.name]) not in offers.get(now, ()):
                raise PipelineError(
                    f"op {name!r}: param {p.name!r}={params[p.name]!r} is not offered while "
                    f"{other}={now!r}; offered: {list(offers.get(now, ()))}"
                )


def _blank(value: Any) -> bool:
    """Said, but nothing said: an emptied field, or a switch left off."""
    return value is None or value is False or str(value).strip().lower() in ("", "false", "0")


def _held(op: "Op", name: str, params: dict[str, Any]) -> str:
    """The value a parameter holds in an invocation, as the vocabulary writes values:
    what is set, else its default; a switch reads "true"/"false", nothing reads ""."""
    other = next((q for q in op.params if q.name == name), None)
    value = params.get(name)
    if value is None and other is not None:
        value = other.default
    if isinstance(value, bool) or (other is not None and other.type == "bool"):
        return "false" if _blank(value) else "true"
    return "" if value is None else str(value)
