"""The goals and contexts that simulated people are given, and how goals are written."""

import json

import pytest

from tekmor_bench.asker import NUMBER, TEXT, Asker, list_of
from tekmor_bench.catalogs import DATA, LOADERS, SOURCES
from tekmor_bench.contexts import CONTEXTS, KINDS, load_contexts
from tekmor_bench.goals import GOALS, giveaways, group_names, load_goals, widespread_words
from tekmor_bench.rows import read_rows
from tekmor_bench.rules import rule_breaks
from tekmor_bench.score_discovery import PAIRS, load_pairs
from tekmor_bench.searches import SEARCHES, load_searches
from tekmor_bench.write_contexts import works
from tekmor_bench.write_goals import make_goals


def test_giveaways_ignore_common_words_and_endings():
    assert giveaways("somewhere to put coconut", "Coconuts")
    assert giveaways("a hot tea", "Tea")
    assert not giveaways("people who moved last year", "Mobility in the Past Year")


def test_a_word_in_many_names_gives_nothing_away():
    names = [
        "Rent by Age",
        "Income by Age",
        "Commute by Age",
        *(f"Table {'x' * n}" for n in range(3, 40)),
    ]
    common = widespread_words(names)
    assert not giveaways("how old, by age", "Rent by Age", common)
    assert giveaways("what rent costs, by age", "Rent by Age", common) == {"rent"}


@pytest.mark.parametrize("path", sorted(GOALS.glob("*.jsonl")), ids=lambda p: p.stem)
def test_goal_files_are_well_formed(path):
    rows = read_rows(path)
    assert len({row["goal"] for row in rows}) == len(rows)
    assert all(row["answers"] and row["split"] in {"tuning", "held-out"} for row in rows)


@pytest.mark.parametrize("path", sorted(SEARCHES.glob("*.jsonl")), ids=lambda p: p.stem)
def test_searches_stay_in_the_split_of_their_items(path):
    split = {goal.item: goal.split for goal in load_goals(path.stem)}
    for held_out in (False, True):
        needs = load_searches(path.stem, held_out=held_out)
        assert needs
        assert all(need.typed and split[need.goal.item] == need.goal.split for need in needs)


@pytest.mark.parametrize("path", sorted(PAIRS.glob("*.jsonl")), ids=lambda p: p.stem)
def test_every_discovery_pair_leads_somewhere(path):
    pairs = load_pairs(path.stem)
    assert all(pair.typed and pair.cares_about and pair.better for pair in pairs)
    assert len({pair.need for pair in pairs}) == len(pairs)


@pytest.mark.parametrize("name", sorted(LOADERS))
def test_goals_match_the_downloaded_catalog(name):
    if not all((DATA / source).exists() for source in SOURCES):
        pytest.skip("The catalogs have not been downloaded.")
    catalog = LOADERS[name]()
    names = {entry.id: entry.name for entry in catalog.entries}
    assert not rule_breaks(catalog.human_menu, catalog.entries).lost
    common = widespread_words(list(names.values())) | group_names(name)
    for row in read_rows(GOALS / f"{name}.jsonl"):
        assert set(row["answers"]) <= names.keys()
        # The first answer is the item the goal was written for. Others were found later.
        assert not giveaways(row["goal"], names[row["answers"][0]], common), row["goal"]


def test_rows_about_things_that_were_not_asked_for_are_dropped():
    class Model:
        def complete(self, system, user, schema=None):
            rows = [{"item": n, "goal": f"goal {n}"} for n in (2, 0, 7, -1)]
            return json.dumps({"goals": rows}) if user == "1. a\n2. b" else "no JSON"

    asker, shape = Asker(Model()), list_of("goals", {"item": NUMBER, "goal": TEXT})
    found = asker.rows_about(["a", "b"], "Write goals.", ["1. a", "2. b"], shape)
    assert found == [("b", {"item": 2, "goal": "goal 2"})]
    assert asker.rows_about(["a"], "Write goals.", ["1. a"], shape) == []
    assert asker.failed_calls == 1


class Writer:
    """Writes whatever ``drafts`` says for an item and a round, and finds everything fair and right."""

    def __init__(self, drafts):
        self.drafts, self.rounds = drafts, 0

    def write(self, wanted, refused):
        self.rounds += 1
        return self.drafts(wanted, refused, self.rounds)

    def is_fair(self, key, goal):
        return True

    def check(self, goals):
        return {key: frozenset({key}) for key in goals}


def test_a_goal_is_kept_only_if_it_is_fair_and_leads_to_its_item():
    class Strict(Writer):
        def is_fair(self, key, goal):
            return "red" not in goal

        def check(self, goals):
            fits = {"a": {"a", "b"}, "b": {"a"}, "c": {"c"}}
            return {key: frozenset(fits[key]) for key in goals}

    def drafts(wanted, refused, rounds):
        said = {"a": "a red one" if rounds == 1 else "crunchy fruit", "b": "green fruit"}
        return {key: said.get(key, "purple") for key in wanted}

    kept, dropped = make_goals(Strict(drafts), ["a", "b", "c"], 2)
    assert kept == [
        {"goal": "crunchy fruit", "answers": ["a", "b"]},
        {"goal": "purple", "answers": ["c"]},
    ]
    assert dropped == 1  # "b" never led the checker to the pear, so "c" took its place.


def test_a_short_pool_gives_good_items_a_second_goal():
    def drafts(wanted, refused, rounds):
        return {key: f"{key} goal {len(refused.get(key, []))}" for key in wanted}

    kept, _ = make_goals(Writer(drafts), ["a", "b"], 3, second_goals=True)
    assert [row["goal"] for row in kept] == ["a goal 0", "b goal 0", "a goal 1"]


def test_a_failed_call_does_not_count_against_an_item():
    def drafts(wanted, refused, rounds):
        return {} if rounds <= 6 else {key: "fine" for key in wanted}

    assert make_goals(Writer(drafts), ["a"], 1) == ([{"goal": "fine", "answers": ["a"]}], 0)


@pytest.mark.parametrize("path", sorted(CONTEXTS.glob("*.jsonl")), ids=lambda path: path.stem)
def test_contexts_stay_in_the_split_of_their_goals(path):
    split = {goal.text: goal.split for goal in load_goals(path.stem)}
    contexts = load_contexts(path.stem)
    assert {c.kind for c in contexts} == set(KINDS)
    for context in contexts:
        assert len(context.wants) == (2 if context.kind == "two meanings" else 1)
        assert all(split[want.goal] == context.split for want in context.wants)


def test_each_kind_of_context_has_to_behave_like_its_kind():
    a, b = {"answers": ["a"]}, {"answers": ["b"]}
    assert works("clear", [a], {"a", "b"}, "a")
    assert not works("misleading history", [a], {"a", "b"}, "b")
    assert not works("vague", [a], {"a"}, "a")
    assert works("vague", [a], {"a", "b", "c", "d"}, "b")
    assert not works("two meanings", [a, b], {"a"}, "a")
