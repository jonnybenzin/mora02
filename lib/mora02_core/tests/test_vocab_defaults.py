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
    assert [p.name for p in ops[0].params] == ["mode", "on", "count", "text"]


def test_what_does_not_fit_is_skipped_and_named():
    table = {"a.one": {"mode": "z", "on": "true", "count": "7", "text": "", "nope": 1}, "a.none": {"mode": "y"}}
    ops, skipped = _with_defaults(OPS, table)
    assert [default(ops, "a.one", p) for p in ("mode", "on", "count", "text")] == ["x", False, 3, "hello"]
    assert len(skipped) == 6


def test_a_file_that_is_no_table_changes_nothing():
    ops, skipped = _with_defaults(OPS, ["a.one"])
    assert ops == OPS and skipped


def test_the_declaration_is_not_touched():
    _with_defaults(OPS, {"a.one": {"mode": "y"}})
    assert default(OPS, "a.one", "mode") == "x"


def test_the_shipped_file_fits_the_vocabulary():
    assert vocab.skipped_defaults() == []


if __name__ == "__main__":   # the host has no pytest; the container suite runs it properly
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
