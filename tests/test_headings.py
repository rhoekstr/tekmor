"""Headings of one or two words, and short names, with and without a model."""

import json

import pytest

from tekmor.items import Entry
from tekmor.language import ENGLISH, count_words
from tekmor.names import Shortener
from tekmor.titles import ExampleTitler, ModelTitler
from toys import embed, entry


@pytest.mark.parametrize("good", ["Baking", "Pet Food", "Food & Drink", "Self-Care"])
def test_headings_that_fit_an_app(good):
    assert not ENGLISH.heading_problem(good)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "Ready meals and soups",
        "Milk, Eggs",
        "Food/Drink",
        "Other",
        "Other Foods",
        "x" * 25,
        "&",
        "--",
        "Misc. Items",
        '"Other"',
    ],
)
def test_headings_that_do_not(bad):
    assert ENGLISH.heading_problem(bad)
    assert ENGLISH.heading_problem(ENGLISH.tidy(bad))


def test_and_becomes_a_sign_that_is_not_counted_as_a_word():
    assert ENGLISH.tidy(" Food  and drink. ") == "Food & drink"
    assert count_words("Food & drink") == 2
    assert ENGLISH.heading_problem(ENGLISH.tidy("and"))


def test_a_short_name_has_real_words_and_at_most_four():
    assert ENGLISH.name_problem("one two three four five")
    assert ENGLISH.name_problem("&")
    assert not ENGLISH.name_problem("one two three four")


def three(name):
    return [entry(f"{name} {n}") for n in range(3)]


def says(*titles):
    """A model that gives the categories these titles, whatever it is asked."""
    rows = [{"category": n, "title": title} for n, title in enumerate(titles, 1)]
    return lambda *_: json.dumps({"titles": rows})


def test_a_titler_is_asked_again_only_for_the_headings_that_broke_a_rule():
    asked = []
    rounds = [
        [(1, "Baking"), (2, "Things for the garden"), (3, "Baking")],
        [(1, "Ignored"), (2, "Garden"), (3, "Cakes")],
        [(1, "Bread")],
    ]

    def complete(system, prompt, shape):
        asked.append(prompt)
        rows = rounds[len(asked) - 1]
        return json.dumps({"titles": [{"category": c, "title": t} for c, t in rows]})

    groups = [[entry(f"{n}{m}") for m in range(3)] for n in range(3)]
    titles = ModelTitler(complete, ExampleTitler()).titles(groups, above=("Home",))
    # Two were called Baking, so both were written again.
    assert titles == ["Ignored", "Garden", "Cakes"]
    assert len(asked) == 2
    assert "Home" in asked[0]
    assert "more than 2 words" in asked[1]


def test_a_model_that_never_keeps_the_rules_still_gives_good_headings():
    groups = [three("red apple"), three("steel saw"), three("oak shelf"), three("wool hat")]
    titler = ModelTitler(says("Same", "Same", "far too many words", "Good"), ExampleTitler())
    titles = titler.titles(groups)
    assert not any(map(ENGLISH.heading_problem, titles))
    assert len(set(titles)) == 4
    assert titles[3] == "Good"


def test_a_spare_heading_never_repeats_one_the_model_wrote():
    groups = [three("green pear"), three("red fig")]
    spare = ExampleTitler().titles(groups)[1]
    titles = ModelTitler(says(spare, "far too many words"), ExampleTitler()).titles(groups)
    assert titles[0] == spare
    assert titles[1].casefold() != spare.casefold()


def test_headings_without_a_model_are_brief_and_different():
    titles = ExampleTitler().titles([three("red apple") for _ in range(4)])
    assert len(set(titles)) == 4
    assert not any(map(ENGLISH.heading_problem, titles))


@pytest.mark.parametrize(
    "texts",
    [["word " * 5], ["word " * 200], ["other things happen", "more stuff happens"]],
    ids=["five words", "200 words", "vague words"],
)
def test_headings_without_a_model_keep_the_rules_whatever_the_text(texts):
    groups = [
        [Entry(f"{n}{m}", text.replace("word", f"word{m}"), text, (), "1999") for m in range(3)]
        for n, text in enumerate(texts)
    ]
    assert not any(map(ENGLISH.heading_problem, ExampleTitler().titles(groups)))


def test_a_name_with_a_comma_beats_a_number_as_a_heading():
    groups = [[entry(f"{name} {n}") for n in range(3)] for name in ("Li, Bo", "Wu, Al")]
    assert ExampleTitler().titles(groups) == ["Li, Bo", "Wu, Al"]


def test_what_is_easily_confused_never_comes_from_the_category_itself():
    prompts = []

    def complete(system, prompt, shape):
        prompts.append(prompt)
        rows = [{"category": 1, "title": "Whales"}, {"category": 2, "title": "Bread"}]
        return json.dumps({"titles": rows})

    groups = [[entry(f"whale {n}") for n in range(9)], [entry(f"bread {n}") for n in range(2)]]
    ModelTitler(complete, ExampleTitler(), embed=embed).titles(groups)
    [first, second] = [line for line in prompts[0].splitlines() if line.startswith("Easily")]
    assert "whale" not in first
    assert "bread" not in second


def test_only_long_names_are_shortened_and_no_two_end_up_the_same():
    long = [entry(key, f"a very long official name {key}") for key in "abc"]
    tries = []

    def complete(system, prompt, shape):
        tries.append(prompt)
        lines = [line for line in prompt.splitlines() if line[0].isdigit()]
        if len(tries) == 1:
            names = ["Same", "same", "Taken"]
        else:
            names = [f"Name {line[-1]}" for line in lines]
        return json.dumps({"names": [{"thing": n, "name": x} for n, x in enumerate(names, 1)]})

    names = Shortener(complete).names([*long, entry("d", "Short one")], {}, ["taken"])
    assert names == {"a": "Name a", "b": "Name b", "c": "Name c"}
    assert "also the name" in tries[1]


def test_four_long_words_are_too_long_for_a_menu_as_well():
    def complete(*_):
        return json.dumps({"names": [{"thing": 1, "name": "Signed Football Gear"}]})

    long = entry("a", "American Football Autographed Paraphernalia")
    names = Shortener(complete).names([long, entry("b", "Signed Football Balls")], {}, [])
    assert names == {"a": "Signed Football Gear"}


def test_a_thing_that_gets_no_good_name_keeps_its_own():
    def complete(*_):
        return json.dumps({"names": [{"thing": 1, "name": "this is still much too long"}]})

    assert Shortener(complete).names([entry("a", "one two three four five")], {}, []) == {}
