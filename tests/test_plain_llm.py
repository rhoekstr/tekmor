"""The menu that a language model writes when it is simply asked for one."""

import json
import re

import pytest

from tekmor.menu import Category
from tekmor_bench.plain_llm import PlainLLM
from tekmor_bench.rules import rule_breaks
from toys import embed, entry


def things(count):
    kinds = ("hammer", "scarf", "apple")
    return [entry(f"i{n}", f"{kinds[n % 3]} {n}") for n in range(count)]


OUTLINE = [(1, 0, "Tools"), (2, 0, "Living"), (3, 2, "Clothes"), (4, 2, "Food"), (5, 2, "Pets")]
PLACES = {"hammer": 1, "scarf": 2, "apple": 3}
"""The headings with nothing below them are numbered again: Tools, Clothes, Food and Pets."""


class Scripted:
    """Files by the first word, and passes over ``skips`` things the first time it sees them."""

    def __init__(self, outline=OUTLINE, skips=()):
        self.outline, self.skips, self.prompts = outline, set(skips), []

    def __call__(self, system, prompt, shape):
        self.prompts.append((system, prompt))
        if "headings" in shape["properties"]:
            rows = [
                {"number": n, "under": up, "title": title, "covers": "x"}
                for n, up, title in self.outline
            ]
            return json.dumps({"headings": rows})
        rows = []
        for number, name in re.findall(r"^(\d+)\. (\w+ \d+)", prompt.split("The things:")[1], re.M):
            if name in self.skips:
                self.skips.remove(name)
            else:
                rows.append({"thing": int(number), "heading": PLACES[name.split()[0]]})
        return json.dumps({"things": rows})


def menu(model, entries, *, repeats=False, rounds=1):
    asked = PlainLLM(model, model, embed, rounds)
    return asked, asked.menu(entries, repeats=repeats)


def test_everything_gets_a_place_and_an_empty_heading_goes():
    entries = things(30)
    asked, top = menu(Scripted(), entries)
    assert not rule_breaks(top, entries).total()
    assert "Pets" not in {category.title for category in top.categories()}
    assert (asked.unfiled, asked.lifted) == (0, 2)
    # "Living" is left with two headings, too few for a menu, so they stand one menu higher.
    assert [option.title for option in top.options] == ["Tools", "Clothes", "Food"]


def test_what_the_model_passes_over_is_asked_again():
    entries = things(30)
    model = Scripted(skips=[entry.name for entry in entries[:6]])
    asked, top = menu(model, entries)
    assert asked.unfiled == 0
    assert not rule_breaks(top, entries).total()


def test_a_revision_sees_what_the_draft_led_to():
    model = Scripted()
    menu(model, things(30), rounds=2)
    seen = [prompt for system, prompt in model.prompts if "drafted before" in system]
    assert len(seen) == 1
    assert "10 things, such as hammer 0" in seen[0]


@pytest.mark.parametrize("under", [9, 1])
def test_a_heading_under_itself_or_nothing_goes_to_the_top(under):
    outline = [(1, under, "Tools"), (2, 0, "Clothes"), (3, 0, "Food")]
    entries = things(30)
    _, top = menu(Scripted(outline), entries)
    assert not rule_breaks(top, entries).total()
    assert {o.title for o in top.options if isinstance(o, Category)} == {"Tools", "Clothes", "Food"}
