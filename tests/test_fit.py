"""The menu builder: how big menus get, where things are filed, and rules that always hold."""

import gc
import json

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tekmor.effort import EffortModel, MenuSizer
from tekmor.filing import NOWHERE, ModelFiler
from tekmor.fit import Fitter
from tekmor.menu import MIN_CATEGORY_SIZE, Category, rule_breaks
from tekmor.place import Placer
from tekmor.split import absorb_small, nearest_with_room
from tekmor.titles import ExampleTitler
from tekmor.tuning import Tuning
from toys import embed, entry


def catalog(size, kinds=9):
    return [entry(str(n), f"kind{n % kinds} thing{n}") for n in range(size)]


def fitter(**options):
    return Fitter(embed, ExampleTitler(), **options)


@settings(max_examples=25, deadline=None)
@given(size=st.integers(1, 260), kinds=st.integers(1, 12))
def test_every_menu_keeps_the_hard_rules(size, kinds):
    entries = catalog(size, kinds)
    assert rule_breaks(fitter().fit(entries), entries, max_homes=1).total() == 0


def test_the_same_catalog_gives_the_same_menu():
    assert fitter().fit(catalog(150)) == fitter().fit(catalog(150))


def test_a_short_list_stays_flat():
    assert len(fitter().fit(catalog(10)).options) == 10


def test_a_small_catalog_has_headings_but_a_category_of_that_size_is_one_list():
    assert MenuSizer(EffortModel()).ways(60) == 0
    assert any(isinstance(option, Category) for option in fitter().fit(catalog(60)).options)
    for inner in fitter().fit(catalog(250)).options:
        assert isinstance(inner, Category)
        assert len(inner.options) == len(inner.distinct())


def test_a_dearer_wrong_turn_calls_for_longer_lists():
    cheap, dear = (MenuSizer(EffortModel(), lost=lost) for lost in (1.0, 3.4))
    assert cheap.ways(60) > 0
    assert dear.ways(60) == 0
    assert dear.ways(100) > 0


def levels(sizer, items):
    count = 1
    while ways := sizer.ways(items):
        items = -(-items // ways)
        count += 1
    return count


def test_more_misses_call_for_fewer_levels():
    careful, careless = (MenuSizer(EffortModel(), miss_rate=rate) for rate in (0.0, 0.5))
    assert levels(careful, 754) == 3
    assert levels(careless, 754) == 2


def test_sizers_do_not_pile_up():
    for _ in range(20):
        MenuSizer(EffortModel(open_cost=7.25), 0.25).cost(100)
    gc.collect()
    alive = [p for p in gc.get_objects() if type(p) is MenuSizer and p.effort.open_cost == 7.25]
    assert len(alive) <= 2


def test_nobody_is_put_in_a_full_group():
    scores = np.tile(np.array([[0.9, 0.1]], dtype=np.float32), (10, 1))
    assert np.bincount(nearest_with_room(scores, 6)).tolist() == [6, 4]


def test_small_groups_are_absorbed():
    groups = np.array([0] * 5 + [1] * 2 + [2] * 4)
    scores = np.tile(np.array([[0.2, 0.9, 0.5]], dtype=np.float32), (11, 1))
    sizes = np.bincount(absorb_small(groups, scores))
    assert all(size == 0 or size >= MIN_CATEGORY_SIZE for size in sizes)


def test_a_start_screen_has_no_repeats_and_always_leads_to_everything():
    entries = catalog(200)
    menu = fitter().fit(entries)
    placer = Placer(menu, embed)
    start = placer.screen(placer.chances("kind3 thing3"))
    assert len(start.options) <= Tuning().longest
    assert len({option.id for option in start.options}) == len(start.options)
    assert {entry.id for entry in start.options[-1].entries()} == {entry.id for entry in entries}
    assert "3" in {option.id for option in start.options}


def filed_by(answer_for):
    """A filer whose model plans two categories, then files each thing with ``answer_for``."""

    def complete(system, prompt, shape):
        if system == ModelFiler.PLAN:
            titles = ("Even", "Odd", "Even")
            return json.dumps({"categories": [{"title": t, "covers": ""} for t in titles]})
        things = prompt.split("Things:\n")[1].splitlines()
        rows = [(int(line.split(". ")[0]), answer_for(line)) for line in things]
        return json.dumps({"filed": [{"thing": n, "category": c} for n, c in rows]})

    return ModelFiler(complete)


def odd_or_even(line):
    return 1 + int(line.split("thing")[1]) % 2


def test_the_filer_decides_where_things_go():
    filed = filed_by(odd_or_even).file([catalog(100)])
    assert all(filed[str(n)] == n % 2 for n in range(100))


def test_numbers_the_filer_was_not_given_are_ignored():
    filed = filed_by(lambda line: 99).file([catalog(50)])
    assert set(filed.values()) == {NOWHERE}


def test_an_empty_second_plan_keeps_the_first():
    plans = iter([["Even", "Odd"], []])

    def complete(system, prompt, shape):
        if system == ModelFiler.PLAN:
            return json.dumps({"categories": [{"title": t, "covers": ""} for t in next(plans)]})
        count = len(prompt.split("Things:\n")[1].splitlines()) if "1. Even" in prompt else 0
        return json.dumps(
            {"filed": [{"thing": n + 1, "category": 1 + n % 2} for n in range(count)]}
        )

    filed = ModelFiler(complete).file([[entry(str(n)) for n in range(20)]])
    assert set(filed.values()) == {0, 1}


@pytest.mark.parametrize("answer", [odd_or_even, lambda line: 1, lambda line: 0, lambda line: 99])
def test_whatever_the_filer_says_the_hard_rules_hold(answer):
    entries = catalog(150)
    top = fitter(filer=filed_by(answer)).fit(entries)
    assert rule_breaks(top, entries).total() == 0


def test_items_without_a_home_join_the_closest_category():
    entries = catalog(120)

    def leaves_some_out(line):
        return 0 if line.endswith("thing7") else odd_or_even(line)

    top = fitter(filer=filed_by(leaves_some_out)).fit(entries)
    assert "7" in {entry.id for entry in top.entries()}


def test_items_move_to_where_the_titles_draw_them():
    """Three things are described wrongly. The titles draw them back to their own kind."""
    entries = catalog(30)
    drawn = {e.id: int(e.id) % 3 for e in entries}

    class Fixed:
        def file(self, groups, above=()):
            return drawn | {"0": 1, "3": 1, "6": 1}

        def follow(self, titles, entries, above=()):
            return drawn

    class Plain:
        def titles(self, siblings, drafts=(), strays=(), above=()):
            return [f"Title {n}" for n in range(len(siblings))]

    members, _, _ = Fitter(embed, Plain(), filer=Fixed())._divide(entries, 3, ())
    assert sorted(len({int(e.id) % 3 for e in group}) for group in members) == [1, 1, 1]
