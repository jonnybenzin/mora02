"""Poems for the poetry page: reading an answer, turning down what must not be public, the list."""
import json
from datetime import datetime

import pytest

from mora02_core import poetry

def test_parse_title_and_stanzas_as_they_are():
    p = poetry.parse("<think>hm</think>**The Fan**\n\nIt turns,\nit turns \u2014\n\nIt stops!")
    assert p == {"title": "The Fan", "stanzas": [["It turns,", "it turns \u2014"], ["It stops!"]]}


def test_no_form_no_length_no_repetition_is_turned_down():
    for title, text in [("", "I"), ("A " * 60, "a\n" * 500), ("Rust.", "I am a machine\n" * 200)]:
        assert poetry.problems({"title": title, "stanzas": poetry.stanzas(text)}) == []
    assert poetry.stanzas("**a** \u2014\n  b\n\n\nc.") == [["**a** \u2014", "b"], ["c."]]   # as it was written
    assert poetry.problems({"title": "A", "stanzas": poetry.stanzas(" \n")})


@pytest.mark.parametrize("bad", ["see https://x.y now", "javascript:alert(1)", "www.moon", "call +491701234567", "go to moon.com",
                                 "me@moon", "WIFI:S:home;;", "tel:0170", "http://moon", "x" * 41])
def test_no_address_reaches_a_code(bad):
    assert poetry.problems({"title": "A", "stanzas": [["one.", bad, "three."]]})


@pytest.mark.parametrize("good", ["A <div> may hold", "Note: it hums.", "10 000 times", "at 11:59 it stops", "either/or", "e.g. a fan", "01001101 01101111", "@media (dark)", "// moon", "//moon"])
def test_ordinary_words_pass(good):
    assert poetry.problems({"title": "A", "stanzas": [["one.", good, "three."]]}) == []


def test_keep_lists_the_newest_first_and_only_what_is_shown(tmp_path):
    poem = {"title": "A", "stanzas": [["a."]], "model": "secret", "topic": "secret"}
    a = poetry.keep(tmp_path, poem, datetime(2026, 12, 31, 23, 0))
    b = poetry.keep(tmp_path, poem, datetime(2027, 1, 1, 0, 0))
    assert json.loads((tmp_path / "index.json").read_text()) == [b, a]
    assert "secret" not in (tmp_path / f"{a}.json").read_text()
    poetry.keep(tmp_path, {"title": "B", "stanzas": [["b,", "c."], ["d."]], "by": "Qwen"}, datetime(2026, 12, 31, 23, 59))
    assert (tmp_path / "poem.txt").read_text() == "B\n\nb,\nc.\n\nd.\n\npoem written by: Qwen\n"
    # the clock at winter time, or two in a second: still the newest
    assert poetry.keep(tmp_path, poem, datetime(2026, 12, 31, 23, 30)) == "20270101-000002"


def test_a_brief_for_today_ends_with_the_day(tmp_path):
    f, eve, new = tmp_path / "b" / "brief.json", datetime(2026, 12, 31, 12), datetime(2027, 1, 1, 0, 1)
    assert not any(poetry.read_brief(f).values())   # no form, no language, no style of our own
    poetry.change_brief(f, {"topic": "machines", "style": "dry"}, now=eve)
    b = poetry.change_brief(f, {"topic": "html", "form": "a list"}, only_today=True, now=eve)
    assert (b["topic"], b["form"], b["style"], b["only_today"]) == ("html", "a list", "dry", ["form", "topic"])
    b = poetry.read_brief(f, new)
    assert (b["topic"], b["form"]) == ("machines", "") and "only_today" not in b
    b = poetry.change_brief(f, {"topic": ""}, now=eve)   # said later and for good: it counts at once
    assert (b["topic"], b["form"]) == ("", "a list")


def test_the_prompt_says_what_the_brief_says_and_no_more():
    system, ask = poetry.prompt({"topic": "html", "form": "a list", "language": "German", "style": "dry"})
    assert all(w in ask for w in ("html", "a list", "German", "dry"))
    assert poetry.prompt(poetry.read_brief("/nowhere"))[1] == "Write a poem."
