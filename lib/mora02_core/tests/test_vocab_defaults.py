"""The defaults file laid over the vocabulary (pipeline/vocab.py, _with_defaults).

The file is written by the gallery compiler from the forms drawn in Penpot. It
changes how flows run that do not set a parameter, so what it may and may not do
is pinned here: pick among the declared values, never invent one, never break
the import.
"""

from mora02_core.pipeline import vocab
from mora02_core.pipeline.vocab import Op, Param, _with_defaults

OPS = (
    Op(name="a.one", summary="", params=(
        Param("mode", type="enum", default="x", choices=("x", "y")),
        Param("on", type="bool", default=False),
        Param("count", type="int", default=3),
        Param("text", default="hello"),
        Param("share", default="0.7", min=0, max=1, step=0.05),
    )),
    Op(name="a.two", summary="", params=(Param("mode", type="enum", default="x", choices=("x", "y")),)),
)


def default(ops, op, param):
    return next(p.default for o in ops if o.name == op for p in o.params if p.name == param)


def test_an_entry_replaces_the_declared_default():
    ops, skipped = _with_defaults(OPS, {"a.one": {"mode": "y", "on": True, "count": 7, "text": "bye"}})
    assert skipped == []
    assert [default(ops, "a.one", p) for p in ("mode", "on", "count", "text")] == ["y", True, 7, "bye"]


def test_only_the_named_op_changes_and_the_order_holds():
    ops, _ = _with_defaults(OPS, {"a.one": {"mode": "y"}})
    assert default(ops, "a.two", "mode") == "x"
    assert [o.name for o in ops] == ["a.one", "a.two"]
    assert [p.name for p in ops[0].params] == ["mode", "on", "count", "text", "share"]


def test_what_does_not_fit_is_skipped_and_named():
    table = {"a.one": {"mode": "z", "on": "true", "count": "7", "text": "", "nope": 1}, "a.none": {"mode": "y"}}
    ops, skipped = _with_defaults(OPS, table)
    assert [default(ops, "a.one", p) for p in ("mode", "on", "count", "text")] == ["x", False, 3, "hello"]
    assert len(skipped) == 6


def test_a_start_must_lie_inside_the_declared_range():
    ops, skipped = _with_defaults(OPS, {"a.one": {"share": "0.25"}})
    assert default(ops, "a.one", "share") == "0.25" and skipped == []
    for bad in ("1.5", "-0.1", "much", True):
        ops, skipped = _with_defaults(OPS, {"a.one": {"share": bad}})
        assert default(ops, "a.one", "share") == "0.7" and len(skipped) == 1


def test_a_range_is_declared_whole_and_holds_its_default():
    for op in vocab._DECLARED:
        for p in op.params:
            if p.min is not None and p.max is not None:
                assert p.min < p.max, f"{op.name}.{p.name}"
            if p.default not in (None, "") and (p.min is not None or p.max is not None):
                assert (p.min is None or float(p.default) >= p.min) and (p.max is None or float(p.default) <= p.max), f"{op.name}.{p.name}"
            assert p.step is None or p.step > 0, f"{op.name}.{p.name}"


def test_the_named_shapes_are_the_ones_the_code_sizes_by():
    from fractions import Fraction

    from mora02_core.media.clipper import RESOLUTION_PRESETS

    def same(shapes, sizes):
        assert set(shapes) == set(sizes)
        for name, (w, h) in sizes.items():
            a, b = (int(x) for x in shapes[name].split("/"))
            assert Fraction(a, b) == Fraction(w, h), name

    # every one-word resolution of old lands, split into ratio and preset, on the pixels it meant
    for old, (w, h) in RESOLUTION_PRESETS.items():
        now = vocab.current_names("clip.generate", {"resolution": old})
        assert set(now) <= {"ratio", "size_preset"}, old
        assert vocab.clip_size(now.get("ratio"), now.get("size_preset")) == f"{w}x{h}", old
    try:   # the ComfyUI side pulls in its HTTP client; where that is missing the table is checked by hand below
        from mora02_core.comfyui.builders import FORMATS
    except ImportError:
        FORMATS = {"portrait": (768, 1152), "landscape": (1152, 768), "square": (1024, 1024)}
    same(vocab.IMAGE_SHAPES, FORMATS)
    # the pixels a form shows for a ratio are the ones the generator makes
    assert vocab.IMAGE_SIZES == {name: f"{w}x{h}" for name, (w, h) in FORMATS.items()}


def test_the_shown_music_starts_are_the_flows_own():
    # A start shown in the form is written twice: here and in the ComfyUI flow.
    import json
    from pathlib import Path
    import mora02_core.comfyui as comfyui
    flow = json.loads((Path(comfyui.__file__).parent / "workflows" / "ace_music.json").read_text())
    node = next(n["inputs"] for n in flow.values()
                if isinstance(n, dict) and n.get("class_type") == "TextEncodeAceStepAudio1.5")
    op = next(o for o in vocab._DECLARED if o.name == "music.generate")
    for p in op.params:
        if p.name in ("cfg_scale", "temperature", "top_p", "top_k", "min_p") and p.default:
            assert float(p.default) == float(node[p.name]), p.name


def test_a_param_is_needed_only_while_it_counts():
    # required_when names a parameter of the op and values it can hold, and never asks
    # for a parameter in a state in which its row is not there (only_when)
    for op in vocab._DECLARED:
        for p in op.params:
            for other, values in (p.required_when or {}).items():
                holder = op.param(other)
                assert holder is not None, f"{op.name}.{p.name}"
                assert not holder.choices or set(values) <= set(holder.choices), f"{op.name}.{p.name}"
                if p.only_when and other in p.only_when:
                    assert set(values) <= set(p.only_when[other]), f"{op.name}.{p.name}"
    start = next(o for o in vocab._DECLARED if o.name == "video.generate").param("start_image")
    assert start.required_when == {"mode": ("i2v", "i2i2v")}


def test_at_most_one_param_of_an_op_decides_its_shape():
    for op in vocab._DECLARED:
        # a free size beside it (SIZE_ONLY, no names) is the same question asked in pixels
        assert sum(1 for p in op.params if p.shapes) <= 1, op.name


def test_a_file_that_is_no_table_changes_nothing():
    ops, skipped = _with_defaults(OPS, ["a.one"])
    assert ops == OPS and skipped


def test_the_declaration_is_not_touched():
    _with_defaults(OPS, {"a.one": {"mode": "y"}})
    assert default(OPS, "a.one", "mode") == "x"


def test_the_shipped_file_fits_the_vocabulary():
    assert vocab.skipped_defaults() == []


def test_defaults_for_reads_like_a_flow_would_send_it():
    got = vocab.defaults_for("pixeltext.render")
    assert got["effect_pulse"] == "false" and got["duration"] == "5" and "template" not in got
    assert all(isinstance(v, str) and v for op in vocab.all_ops() for v in vocab.defaults_for(op.name).values())
    assert vocab.defaults_for("no.such.op") == {}


def test_an_effect_is_off_unless_asked_for():
    declared = {p.name: p for p in next(o for o in vocab._DECLARED if o.name == "clip.generate").params}
    assert declared["animation"].default == "none"


def test_a_changed_file_holds_from_the_next_call_on(tmp_path=None):
    import json
    import os
    import tempfile

    folder = tmp_path or tempfile.mkdtemp()
    path, keep = os.path.join(str(folder), "vocab_defaults.json"), vocab._DEFAULTS_FILE

    def animation():
        return next(p.default for p in vocab.get_op("clip.generate").params if p.name == "animation")

    def write(text):
        with open(path + ".tmp", "w") as fh:
            fh.write(text)
        os.replace(path + ".tmp", path)   # as the compiler writes it
    try:
        vocab._DEFAULTS_FILE = type(keep)(path)
        assert animation() == "none"                      # no file: the declaration
        write(json.dumps({"clip.generate": {"animation": "zoom_in"}}))
        assert animation() == "zoom_in" and vocab.defaults_for("clip.generate")["animation"] == "zoom_in"
        write("{ broken")
        assert animation() == "zoom_in"                   # unreadable: what held goes on holding
        write(json.dumps({"clip.generate": {"animation": "pan"}}))
        assert animation() == "pan"
        os.remove(path)
        assert animation() == "none"                      # taken away: the declaration again
    finally:
        vocab._DEFAULTS_FILE = keep


def test_every_picture_model_keeps_its_own_steps_and_cfg():
    # One drawn start (25 steps, cfg 7) ran on every model for two weeks and blurred FLUX Schnell.
    # qwen has steps and no cfg: it is made for cfg 1, anything else leaves its official path.
    for name, models, no_cfg in (("image.generate", ("sd15", "photo", "concept", "epic", "flux", "qwen"), ("qwen",)),
                                 ("image.render", ("photo", "epic", "concept"), ())):
        op = next(o for o in vocab._DECLARED if o.name == name)
        for setting in ("steps", "cfg"):
            assert setting not in vocab.defaults_for(name), (name, setting)
            shown = {when["model"][0]: value for when, value in op.param(setting).shown}
            tuned = [m for m in models if setting == "steps" or m not in no_cfg]
            assert shown == {m: vocab.flow_own(m)[setting] for m in tuned}, (name, setting)
        ops, skipped = _with_defaults((op,), {name: {"steps": 25}})
        assert ops[0].param("steps").default is None and len(skipped) == 1


if __name__ == "__main__":   # the host has no pytest; the container suite runs it properly
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)


def test_the_shown_video_starts_are_the_flows_own():
    # What the form of video.generate shows in an untouched field is what the flow of
    # the chosen mode is built with - read off its workflow file, and never sent.
    import json
    from pathlib import Path
    import mora02_core.comfyui as comfyui
    folder = Path(comfyui.__file__).parent / "workflows"
    flows = json.loads((folder / "_registry.json").read_text())["flows"]
    op = next(o for o in vocab._DECLARED if o.name == "video.generate")

    def shown(name, **held):
        held = {"mode": "t2v", "motion": "fast", **held}
        return next(value for when, value in op.param(name).shown
                    if all(held[k] in allowed for k, allowed in when.items()))

    for held in ({}, {"mode": "i2v"}, {"mode": "i2v", "motion": "faithful"}, {"mode": "i2i2v"}):
        flow = flows[vocab.video_flow(held.get("mode"), held.get("motion"))]
        graph = json.loads((folder / flow["file"]).read_text())
        own = {k: graph[at["node"]]["inputs"][at["field"]] for k, at in flow["node_map"].items() if at["node"] in graph}
        for name in ("length", "fps", "steps"):
            assert shown(name, **held) == own[name], (held, name)
        # the ratio shown names the size the flow has (no ratio sent = the flow's own size)
        assert vocab.video_size(shown("ratio", **held), "480p") == f"{own['width']}x{own['height']}", held
    # shown is no default: the runner sends none of it
    assert not {"ratio", "length", "fps", "steps"} & set(vocab.defaults_for("video.generate"))
    # an op with one flow shows that flow's own values, whatever else is chosen
    for name, flow, settings in (("image.upscale", "upscale", ("denoise", "steps", "cfg")),
                                 ("image.expand", "expand", ("feathering", "steps"))):
        entry = flows[flow]
        graph = json.loads((folder / entry["file"]).read_text())
        o = next(o for o in vocab._DECLARED if o.name == name)
        for setting in settings:
            at = entry["node_map"][setting]
            assert o.param(setting).shown == (({}, graph[at["node"]]["inputs"][at["field"]]),), (name, setting)
            assert setting not in vocab.defaults_for(name)
    # a start shown lies inside the range the parameter declares
    for o in vocab._DECLARED:
        for p in o.params:
            for _, value in p.shown:
                if p.min is not None or p.max is not None:
                    assert (p.min is None or float(value) >= p.min) and (p.max is None or float(value) <= p.max), f"{o.name}.{p.name}"
                if p.choices:
                    assert str(value) in p.choices, f"{o.name}.{p.name}"
