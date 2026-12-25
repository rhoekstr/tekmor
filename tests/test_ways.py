"""The other ways people look, worked out from the catalog and never asked for by name."""

import json

import numpy as np
import pytest

import tekmor
from tekmor.described import Described, Description, Level
from tekmor.errors import RefusalError
from tekmor.items import Entry, Item
from tekmor.menu import Category
from tekmor.place import _shown_alone
from tekmor.saved import State
from tekmor.signposts import Signposts
from tekmor.wayfinder import WayFinder
from tekmor.ways import Way, branch, headings_of, planned, raw
from toys import MAKERS, embedder, entry, goods, novels, shelved

USES = ("cooking", "camping", "cleaning", "gifts")


def described(count=60):
    """A purpose that varies, and an audience that is nearly always the same."""
    levels = tuple(Level(k, "?", (), closed=False) for k in ("area", "family", "purpose", "for"))
    by_id = {
        f"i{n}": Description(("a", "b", USES[n // 3 % 4], "everyone" if n > 5 else f"p{n % 3}"))
        for n in range(count)
    }
    return Described(levels, by_id)


def letters(texts):
    """Counts letters, so that a word and its plural are close."""
    rows = np.zeros((len(texts), 26), dtype=np.float32)
    for row, text in enumerate(texts):
        for letter in text.lower():
            if letter.isalpha():
                rows[row, ord(letter) - 97] += 1
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)


class Judge:
    """Says how many of 100 people start each way, by the first word of its line."""

    def __init__(self, **people):
        self.people = people
        self.prompts = []

    def __call__(self, system, prompt, shape):
        self.prompts.append(prompt)
        rows = [(1, 100 - sum(self.people.values()), "Kind"), (99, 0, "Invented")]
        for line in prompt.split("Ways:\n")[1].splitlines()[1:]:
            number, word = (part.strip(".") for part in line.split()[:2])
            if word in self.people:
                rows.append((int(number), self.people[word], word.title()))
        keys = ("way", "people", "title", "by_name")
        ways = [dict(zip(keys, (*row, row[2] == "Maker"), strict=True)) for row in rows]
        return json.dumps({"ways": ways})


def find(judge, items=None, about=None):
    items = items or goods()
    return WayFinder(judge).find(shelved(items), items, about or described())


def test_the_model_says_which_ways_people_look_and_no_one_names_a_field():
    ways = find(Judge(maker=30, purpose=15))
    assert [(w.title, w.source, w.by_name) for w in ways] == [
        ("Maker", "field:maker", True),
        ("Purpose", "level:2", False),
    ]
    assert ways[0].share == pytest.approx(0.3)
    assert ways[0].headings == MAKERS


def test_a_way_that_few_people_use_is_left_out():
    assert [w.title for w in find(Judge(maker=30, purpose=5))] == ["Maker"]


def test_ways_that_narrow_nothing_down_are_never_even_offered():
    judge = Judge(maker=30)
    find(judge)
    assert len(judge.prompts) == WayFinder.ASKED
    for prompt in judge.prompts:
        offered = [line.split(". ")[1] for line in prompt.split("Ways:\n")[1].splitlines()[1:]]
        assert sorted(offered) == ["maker (recorded by the owner)", "purpose"]


def test_without_a_model_only_what_the_owner_recorded_counts():
    assert [w.source for w in find(None)] == ["field:maker"]


def test_ways_that_were_known_survive_a_retrain_without_a_model():
    known = find(Judge(maker=30, purpose=15))
    items = goods(80)
    again = WayFinder(None).find(shelved(items), items, described(80), known)
    assert [(w.title, w.share) for w in again] == [(w.title, w.share) for w in known]


def test_a_model_that_refuses_leaves_the_main_menu():
    def refuse(system, prompt, shape):
        raise RefusalError("no")

    assert find(refuse) == ()


# What a way is called


def titled(*titles, people=30):
    """Gives the ways after the first these titles, in the order it is asked about them."""

    def reply(system, prompt, shape):
        rows = [
            {"way": n, "people": people, "title": title, "by_name": True}
            for n, title in enumerate(titles, 2)
        ]
        return json.dumps({"ways": rows})

    return reply


def marked(*sizes, count=60):
    """Things with a field of each name, which holds as many different values as its size."""
    return [
        Item(f"i{n}", f"thing {n}", fields={name: f"{name}{n % size}" for name, size in sizes})
        for n in range(count)
    ]


def test_two_ways_with_one_title_each_get_a_branch():
    items = marked(("maker", 4), ("brand", 3))
    ways = WayFinder(titled("Maker", "Maker")).find(shelved(items), items, None)
    assert {way.title: way.source for way in ways} == {
        "Brand": "field:brand",
        "Maker": "field:maker",
    }
    top = shelved(items)
    ways = tuple(planned(way, headings_of(way, items, None, letters), top) for way in ways)
    library = tekmor.Menu(State(tuple(items), top, ways=ways), embedder())
    assert {o.title for o in library.top.options} >= {"Brand", "Maker"}


def test_no_way_vanishes_when_its_own_name_is_the_title_of_another():
    items = marked(("maker", 4), ("brand", 3), ("company", 5))
    ways = WayFinder(titled("Brand", "Company", "Company")).find(shelved(items), items, None)
    assert len({way.title for way in ways}) == len(ways) == 3


def test_a_title_is_kept_when_the_name_of_the_field_is_no_better():
    name = "who_would_want_this_kind_of_thing"
    items = marked((name, 4))
    ways = WayFinder(titled("Age/Grade")).find(shelved(items), items, None)
    assert [way.title for way in ways] == ["Age/Grade"]


def test_a_title_that_breaks_the_heading_rules_is_not_used():
    long = "Intended Audience and Reading Level"
    ways = WayFinder(titled(long, long)).find(shelved(goods()), goods(), described())
    assert sorted(way.title for way in ways) == ["Maker", "Purpose"]


def test_a_field_name_reads_like_a_heading():
    items = marked(("maker's_mark", 4))
    assert WayFinder(None).find(shelved(items), items, None)[0].title == "Maker's Mark"


def test_the_model_s_heading_stands_in_the_menu_as_it_wrote_it():
    items = marked(("maker", 4))
    top = shelved(items)
    (way,) = WayFinder(titled("Who Made It", "Labels")).find(top, items, None)
    assert way.title == "Maker", "three words are too many"
    (way,) = WayFinder(titled("Labels")).find(top, items, None)
    values = headings_of(way, items, None, letters)
    assert branch(planned(way, values, top), values, top).title == "Labels"


def test_a_way_never_repeats_a_heading_of_the_main_menu():
    items = marked(("maker", 4))
    ways = WayFinder(titled("shelf 0")).find(shelved(items), items, None)
    assert [way.title for way in ways] == ["Maker"]


def test_a_level_without_a_short_heading_gets_no_branch():
    about = described()
    levels = [Level(k, "?", (), closed=False) for k in ("a", "b", "place or time scope", "for")]
    about = Described(tuple(levels), about.by_id)
    ways = find(Judge(maker=30, place=20), about=about)
    assert [way.title for way in ways] == ["Maker", "Place"]

    class Wordy(Judge):
        def __call__(self, system, prompt, shape):
            return super().__call__(system, prompt, shape).replace('"Place"', '"Place Or Time"')

    assert [way.title for way in find(Wordy(maker=30, place=20), about=about)] == ["Maker"]


# The branch of a way


def test_a_rare_value_joins_the_closest_heading_but_a_name_never_does():
    items = [*goods(), Item("new", "new thing", fields={"maker": "Amez"})]
    about = described()
    about.by_id["new"] = Description(("a", "b", "cookings", "everyone"))
    maker = Way("Maker", "field:maker", 0.3, MAKERS, by_name=True, judged=0.3)
    purpose = Way("Purpose", "level:2", 0.2, USES, by_name=False, judged=0.2)
    assert headings_of(purpose, items, about, letters)["new"] == "cooking"
    values = headings_of(maker, items, about, letters)
    assert values["new"] == "Amez"
    shown = branch(planned(maker, values, shelved(items)), values, shelved(items))
    assert "new" in {o.id for o in shown.options if isinstance(o, Entry)}
    assert {o.title for o in shown.options if isinstance(o, Category)} == set(MAKERS)


def test_new_things_never_add_a_heading_until_a_retrain():
    library = tekmor.fit(goods(), embedder=embedder())
    more = [Item(f"n{n}", f"new {n}", fields={"maker": "Zorn"}) for n in range(5)]
    library.add(more)
    titles = {c.title for c in library.top.options[-1].categories()}
    assert titles >= set(MAKERS)
    assert "Zorn" not in titles
    assert {i.id for i in more} <= {e.id for e in library.top.options[-1].entries()}
    library.retrain().accept()
    assert "Zorn" in {c.title for c in library.top.options[-1].categories()}


def test_a_long_heading_is_split_up_like_the_main_menu():
    items = goods(160)
    way = Way("Maker", "field:maker", 0.3, MAKERS, by_name=True, judged=0.3)
    values = headings_of(way, items, None, letters)
    shown = branch(planned(way, values, shelved(items)), values, shelved(items))
    ames = shown.options[0]
    assert len(list(ames.entries())) == 40
    assert all(len(c.options) >= 3 for c in shown.categories())
    assert all(c.step for c in ames.options if isinstance(c, Category))


def test_things_that_are_nearly_all_alike_still_get_a_menu():
    """They once collapsed into fewer groups than planned, with no room left for the last ones."""
    library = tekmor.fit(novels(), embedder=tekmor.RememberingEmbedder("letters", letters))
    assert {e.id for e in library.top.entries()} == {f"b{n}" for n in range(150)}


@pytest.fixture(scope="module")
def library():
    return tekmor.fit(novels(), embedder=embedder())


def test_browsing_by_a_field_reaches_everything_that_has_one(library):
    branch = library.top.options[-1]
    assert branch.title == "Author"
    assert {e.id for e in branch.entries()} == {f"b{n}" for n in range(1, 150)}
    assert all(len(c.options) >= 3 for c in branch.categories())
    assert any(c.step for c in branch.options)
    # It is an index. The menu itself still has one home for everything.
    assert library.path("b5")[0] != "Author"


def test_the_index_follows_new_items_and_comes_back_from_a_file(tmp_path):
    library = tekmor.fit(novels(), embedder=embedder())
    library.add([{"id": "n", "text": "robot", "fields": {"author": "Writer01, Ann"}}])
    assert "n" in {e.id for e in library.top.options[-1].entries()}
    library.save(tmp_path / "m.json")
    again = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    assert again.top == library.top


def test_branches_shown_on_their_own_say_what_is_above_them(library):
    labels = {branch.label for branch in _shown_alone(library.top)}
    assert "Author › Writer07, Ann" in labels
    assert not any("–" in label for label in labels), "a stretch of the alphabet says nothing"


def by_maker(makers, count):
    """A menu of things by these makers in turn, that also has a branch by maker."""
    things = [
        {"id": f"t{n}", "text": f"thing {n}", "fields": {"maker": makers[n % len(makers)]}}
        for n in range(count)
    ]
    return tekmor.fit(things, embedder=embedder())


def made(menu):
    return [c.id for c in menu.top.options[-1].categories()]


@pytest.mark.parametrize(
    ("makers", "count", "maker"),
    [
        ([f"M{n:02}" for n in range(20)], 60, "Zed"),  # One more line than fits in one list.
        (MAKERS, 80, "Ames"),  # One more thing than fits under a heading.
        ([f"M{n:02}" for n in range(60)], 180, "Aa"),  # Before the first stretch.
    ],
)
def test_adding_and_removing_never_change_the_headings_of_a_branch(makers, count, maker):
    library = by_maker(makers, count)
    before = made(library)
    library.add([{"id": f"n{n}", "text": f"new {n}", "fields": {"maker": maker}} for n in range(9)])
    assert made(library) == before
    assert {f"n{n}" for n in range(9)} <= {e.id for e in library.top.options[-1].entries()}
    library.remove(["n0", "t0"])
    assert made(library) == before


def test_a_heading_outlives_the_loss_of_one_thing():
    library = by_maker(("Ames", "Boyd", "Cole"), 9)
    before = library.top
    library.remove(["t0"])
    assert [o.title for o in library.top.options[-1].options] == ["Ames", "Boyd", "Cole"]
    library.add([{"id": "t0", "text": "thing 0", "fields": {"maker": "Ames"}}])
    assert made(library) == [c.id for c in before.options[-1].categories()]


def test_no_name_is_spread_over_two_stretches():
    makers = [*MAKERS * 3, *(f"W{n:02}" for n in range(35) for _ in range(2))]
    stretches = by_maker(makers, len(makers)).top.options[-1].options
    assert len(stretches) >= 3
    inside = [{makers[int(e.id[1:])] for e in stretch.entries()} for stretch in stretches]
    assert sum(map(len, inside)) == len(set(makers))


def test_a_long_heading_loses_nothing_when_its_things_fall_in_two_halves():
    """Two shelves within one room: neither the room nor the shelves may go missing."""
    entries = [entry(f"i{n}") for n in range(30)]
    room = Category(
        "menu:r",
        "Room",
        (
            Category("menu:a", "A", tuple(entries[:12])),
            Category("menu:b", "B", tuple(entries[12:24])),
        ),
    )
    top = Category("menu", "Top", (room, Category("menu:c", "C", tuple(entries[24:]))))
    values = {e.id: "Ames" for e in entries} | {f"x{n}": f"M{n % 2}" for n in range(6)}
    more = Category("menu:x", "X", tuple(entry(f"x{n}") for n in range(6)))
    top = Category("menu", "Top", (*top.options, more))
    way = Way("Maker", "field:maker", 0.3, ("Ames", "M0", "M1"), by_name=True, judged=0.3)
    shown = branch(planned(way, values, top), values, top)
    assert {e.id for e in shown.entries()} == values.keys()


def test_no_two_categories_share_an_id_whatever_the_fields_are_called():
    names = {"a": "b:c", "a:b": "c", "p": "x/from:y", "p/from:x": "y", "q": "50%", "q.1": "é/ü"}
    things = [
        {
            "id": f"i{n}",
            "text": f"thing {n}",
            "fields": {k: f"{v}{n % 4}" for k, v in names.items()},
        }
        for n in range(40)
    ]
    library = tekmor.fit(things, embedder=embedder())
    ids = [c.id for c in library.top.categories()]
    assert len(library.top.options) > len(names)
    assert len(ids) == len(set(ids))


def test_what_a_model_wrote_must_be_short_and_say_something_to_be_a_heading():
    about = described(4)
    said = ("none", "a very long story about how this is used", "cooking", "N/A")
    for n, text in enumerate(said):
        about.by_id[f"i{n}"] = Description(("a", "b", text, ""))
    assert raw("level:2", [], about) == {"i2": "Cooking"}


def test_a_way_without_a_short_title_is_left_out_unless_the_owner_named_it():
    long = "What Someone Is Doing When They Want It"
    about = described()
    level = Level(long, "?", (), closed=False)
    about = Described((*about.levels[:2], level, about.levels[3]), about.by_id)
    ways = WayFinder(titled(long, long)).find(shelved(goods()), goods(), about)
    assert [way.source for way in ways] == ["field:maker"]


# What a screen makes of it


def test_every_way_is_weighed_by_the_same_rule():
    """A sure result brings its author along. A way that fewer people use must hold more."""
    entries = {k: entry(k) for k in "abcdefgh"}
    topic = Category("t", "Topic", tuple(entries[k] for k in "abcdef"))
    other = Category("u", "Other", tuple(entries[k] for k in "fgh"))
    author = Category("by", "Author", (Category("by:x", "X", tuple(entries[k] for k in "agh")),))
    top = Category("top", "Top", (topic, other, author))
    often = Signposts(top, {"by": 0.9}).around({"a": 1.0}, 2, 1, {"a": 0.1})
    assert [c.id for c in often] == ["by:x", "t"]
    seldom = Signposts(top, {"by": 0.2}).around({"a": 1.0, "f": 0.1}, 2, 1, {"a": 0.1})
    assert seldom[0].id != "by:x"


def test_a_makers_name_finds_what_they_made():
    library = tekmor.fit(goods(), embedder=embedder())
    screen = library.screen("Boyd")
    assert {int(e.id[1:]) % 4 for e in screen.results} == {1}
    assert screen.menus[0].label == "Maker › Boyd"
