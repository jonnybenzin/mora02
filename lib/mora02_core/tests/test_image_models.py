"""image.generate follows the registry of the ComfyUI flows: its models, the one it
starts on, which setting counts for which model, and what a model cannot make."""

import json
from pathlib import Path

import pytest

from mora02_core.pipeline import vocab

WORKFLOWS = Path(vocab.__file__).parent.parent / "comfyui" / "workflows"
REGISTRY = json.loads((WORKFLOWS / "_registry.json").read_text())
OP = next(o for o in vocab._DECLARED if o.name == "image.generate")
MODELS = {name: flow for name, flow in REGISTRY["flows"].items() if flow.get("vocab") == "image.generate"}


def when(param: str) -> tuple:
    rule = OP.param(param).only_when
    return tuple(MODELS) if rule is None else rule["model"]


def test_the_models_are_the_registrys():
    model = OP.param("model")
    assert set(model.choices) == set(MODELS) and len(MODELS) >= 8
    assert model.default == REGISTRY["default_flow"]
    # the paid ones stand behind the local ones and say where they run
    paid = [name for name in model.choices if MODELS[name].get("type") == "api"]
    assert list(model.choices)[-len(paid):] == paid
    assert model.runs_on == {name: "cloud" for name in paid}


def test_the_vocabulary_reads_the_file_the_generator_reads():
    comfyui = pytest.importorskip("mora02_core.comfyui._config")
    assert comfyui._DEFAULT_WORKFLOWS_DIR == WORKFLOWS


def test_a_setting_counts_where_the_workflow_has_it():
    for name, flow in MODELS.items():
        nodes = flow["node_map"]
        assert (name in when("size")) == ("width" in nodes and "height" in nodes), name
        for setting in ("seed", "steps", "cfg", "negative"):
            assert (name in when(setting)) == (setting in nodes), (name, setting)
        assert (name in when("style")) == bool(flow.get("ipadapter_compatible")), name
        assert when("style") == when("style_weight") == when("style_type")
    # what every model takes carries no condition
    for always in ("prompt", "model", "ratio"):
        assert OP.param(always).only_when is None


def test_the_flags_of_the_registry_are_what_the_workflows_hold():
    # builders.build_workflow cuts these nodes out when the switch is off; a flow flagged
    # for the switch must have them, and one that has them must be flagged
    for name, flow in MODELS.items():
        wf = json.loads((WORKFLOWS / flow["file"]).read_text())
        assert bool(flow.get("upscale")) == all(n in wf for n in ("313", "314", "315", "326", "455")), name
        assert bool(flow.get("facedetail")) == all(n in wf for n in ("462", "475", "478", "456")), name
        if flow.get("sizes"):
            assert "image_size" in flow["node_map"], name
            assert flow["image_size_full"].lower() == flow["sizes"][-1], name


def test_a_size_tier_shows_for_the_model_that_makes_it():
    preset = OP.param("size_preset")
    several = {name: tuple(flow["sizes"]) for name, flow in MODELS.items() if len(flow.get("sizes") or ()) > 1}
    assert several and preset.choices_when == {"model": several}
    assert set(preset.only_when["model"]) == set(several)
    assert set(preset.choices) == {tier for tiers in several.values() for tier in tiers}
    assert preset.default in (None, "")   # empty = the model's largest, as before there was a choice


def test_ratio_size_preset_and_size_stand_in_one_order():
    for name in ("image.generate", "video.generate", "clip.generate"):
        params = [p.name for p in next(o for o in vocab._DECLARED if o.name == name).params]
        at = [params.index(n) for n in ("ratio", "size_preset", "size")]
        assert at == sorted(at) and at[2] - at[0] == 2, name
        assert not any(p.advanced for p in next(o for o in vocab._DECLARED if o.name == name).params if p.name in ("ratio", "size_preset", "size")), name


def test_what_a_model_cannot_make_is_an_error():
    assert vocab.image_format({}) == (REGISTRY["default_flow"], None, None)
    assert vocab.image_format({"model": "photo", "ratio": "portrait"}) == ("photo", "portrait", None)
    assert vocab.image_format({"model": "photo", "ratio": "portrait", "size": "1024 x 768"}) == ("photo", "1024x768", None)
    assert vocab.image_format({"model": "nanban-pro", "size_preset": "4k"}) == ("nanban-pro", None, "4k")
    for params, word in (
        ({"model": "photo", "size": "4000x4000"}, "outside"),      # came back as 1024x1024 without a word
        ({"model": "photo", "size": "100x100"}, "outside"),
        ({"model": "photo", "size": "large"}, "WIDTHxHEIGHT"),
        ({"model": "nanban", "size": "1024x768"}, "no size in pixels"),   # came back as a square
        ({"model": "nanban", "size_preset": "4k"}, "makes no"),
        ({"model": "photo", "size_preset": "2k"}, "one size only"),
        ({"model": "nope"}, "no model"),
    ):
        with pytest.raises(ValueError, match=word):
            vocab.image_format(params)


def test_the_size_tier_reaches_the_workflow():
    builders = pytest.importorskip("mora02_core.comfyui.builders")
    node = MODELS["nanban-pro"]["node_map"]["image_size"]

    def tier(**kw):
        return builders.build_workflow("a fox", flow="nanban-pro", **kw)[node["node"]]["inputs"][node["field"]]

    assert tier() == MODELS["nanban-pro"]["image_size_full"]
    assert tier(testrun=True) == "1K"
    assert tier(image_size="2k") == "2K"
    assert tier(image_size="2k", testrun=True) == "2K"   # what is asked for by name wins over the test run


def test_a_flow_is_told_what_does_not_count_before_it_runs():
    """validate_op reads only_when and choices_when: a setting that says nothing to the
    chosen model, or a tier it does not make, is refused when the flow is checked - not
    ignored (or refused) when it runs."""
    ok = vocab.validate_op
    ok("image.generate", {"prompt": "a", "model": "photo", "style": "noir"})
    ok("image.generate", {"prompt": "a", "model": "nanban-pro", "size_preset": "4k"})
    ok("image.generate", {"prompt": "a", "model": "flux", "upscale": False, "negative": ""})   # said, but nothing said
    # the model comes from a step before: nothing is known yet, the handler decides at run time
    ok("image.generate", {"prompt": "a", "style": "noir", "size_preset": "4k"}, ref_params={"model"})
    for params, word in (
        ({"prompt": "a", "model": "flux", "style": "noir"}, "does not count while model='flux'"),
        ({"prompt": "a", "model": "nanban", "size": "1024x768"}, "does not count while model='nanban'"),
        ({"prompt": "a", "size_preset": "1k"}, f"does not count while model='{REGISTRY['default_flow']}'"),   # the default model
        ({"prompt": "a", "model": "nanban", "size_preset": "4k"}, "is not offered while model='nanban'"),
    ):
        with pytest.raises(vocab.PipelineError, match=word):
            ok("image.generate", params)
    # a switch reads true/false however it was written
    ok("pixeltext.render", {"text": "a", "motion_blur": "1", "motion_blur_shutter": "0.8"})
    with pytest.raises(vocab.PipelineError, match="does not count while motion_blur='false'"):
        ok("pixeltext.render", {"text": "a", "motion_blur_shutter": "0.8"})
