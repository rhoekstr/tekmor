"""How ways of looking are walked, compared and reported."""

import json
from types import SimpleNamespace

import pytest

import tekmor
from tekmor.lab.people import COST, MAX_MOVES
from tekmor.menu import Category
from tekmor_bench import score, score_discovery, score_places
from tekmor_bench.contexts import KINDS, Context, Want
from tekmor_bench.goals import Goal
from tekmor_bench.score import compare, needs_of
from tekmor_bench.score_places import saving
from tekmor_bench.walks import MOST_SEARCHES, Try, screen_walk, search_walk
from toys import books, embedder, entry

GOAL = Goal("something to read", "book", frozenset({"book"}), "tuning")


class Picks:
    """Opens the first of these that is on the screen."""

    def __init__(self, *labels, refuses=()):
        self.labels, self.refuses, self.refused = labels, refuses, set()

    def choose(self, goal, options, way_out, path=()):
        if goal in self.refuses:
            self.refused.add(goal)
            return None
        return next((o for name in self.labels for o in options if o.label == name), None)


class Words:
    """Thinks of these other words, one after another."""

    def __init__(self, *words):
        self.words = list(words)

    def again(self, need, tried):
        return self.words.pop(0) if self.words else ""


def results(**found):
    return lambda words: [entry(key) for key in found.get(words, "").split()]


def test_searching_again_adds_the_reading_and_does_not_show_wrong_items_twice():
    search = results(first="pen ink cup", second="pen book")
    found = search_walk(GOAL, "first", search, Picks("book", "pen", "ink"), Words("second"))
    # Three lines and two wrong items, then one line, because the pen was tried.
    assert found == Try("book", GOAL.text, ("first", "second"), True, 2 * 18 + 3 + 1 + 2 * 36)
    assert found.rewordings == 1


def test_someone_who_never_finds_it_stops_after_four_searches_and_pays_for_giving_up():
    lost = search_walk(GOAL, "a", results(), Picks(), Words(*"bcdefg"))
    assert len(lost.typed) == MOST_SEARCHES
    assert not lost.found
    assert lost.effort == COST.giving_up(MAX_MOVES)


def test_the_start_screen_can_be_typed_at_again_and_remembers_wrong_items():
    shelf = Category("s", "Shelf", (entry("pen"), entry("book"), entry("ink")))
    screens = {
        "first": Category("x", "Screen", (entry("pen"), entry("ink"), entry("cup"))),
        "second": Category("x", "Screen", (entry("pen"), shelf)),
    }
    finder = Picks("book", "Shelf", "pen", "ink")
    found = screen_walk(GOAL, "first", screens.get, finder, Words("second"))
    assert found.typed == ("first", "second")
    assert found.found
    # The second screen has only the shelf left on it, and the shelf only the book.
    assert found.effort == (18 + 3 + 2 * 36) + (18 + 1) + (18 + 1)


def tries(*rows):
    return [
        Try(str(n), "need", ("w",) * typed, found, e) for n, (typed, found, e) in enumerate(rows)
    ]


def test_a_comparison_is_signed_from_our_side():
    ours = tries(*[(1, True, 50.0)] * 20)
    search = tries(*[(3, False, 40.0)] * 20)
    said = compare(ours, search)
    assert said.startswith("finds +100% [+100%, +100%], effort +10 [+10, +10]")
    # Ten more lines read, and two rewordings saved.
    assert "once a rewording costs 5 lines [5, 5]" in said
    assert "rewording" not in compare(ours, ours)


def test_the_saving_is_paired_and_signed():
    def visits(effort):
        return [SimpleNamespace(effort=e) for e in effort]

    mid, low, high = saving(visits([50, 60, 70]), visits([100, 120, 140]), ["a", "b", "b"])
    assert mid == low == high == pytest.approx(0.5)


def test_held_out_needs_are_only_read_when_asked_for(monkeypatch):
    def goal(split):
        return Goal(split, "i", frozenset("i"), split)

    monkeypatch.setattr(score, "load_goals", lambda name: [goal("tuning"), goal("held-out")])
    monkeypatch.setattr(score, "load_searches", lambda name, held_out: held_out)
    assert [n.goal.text for n in needs_of("x", goals=True, held_out=False)] == ["tuning"]
    assert [n.goal.text for n in needs_of("x", goals=True, held_out=True)] == ["held-out"]
    assert needs_of("x", goals=False, held_out=False) is False
    assert needs_of("x", goals=False, held_out=True) is True


def test_people_the_model_would_not_play_are_left_out_of_discovery(capsys):
    menu = tekmor.fit(books(), embedder=embedder())
    pairs = [
        score_discovery.Pair("whales", "sea animals", frozenset({"b0", "b5", "b10"})),
        score_discovery.Pair("clocks", "telling time", frozenset({"b3"})),
    ]
    refused = 'telling time (You typed "clocks".)'
    finder = Picks(*[e.label for e in menu.search("whales", 8)], refuses=[refused])
    score_discovery.discovery({"plain": menu}, pairs, finder)
    said = capsys.readouterr().out
    assert "1 people, 1 left out" in said
    assert said.count("found in the end 100%") == 2


def test_people_the_model_would_not_play_are_left_out_of_places(monkeypatch, tmp_path, capsys):
    finder = Picks("book", refuses=["refused"])
    monkeypatch.setattr(score_places, "people", lambda: None)
    monkeypatch.setattr(score_places, "ModelFinder", lambda model: finder)
    monkeypatch.setattr(score_places, "RESULTS", tmp_path)
    menus = {"tekmor": Category("top", "Top", (entry("book"), entry("pen"), entry("ink")))}
    cases = [
        (Context(kind, (("now", "x"),), (), "tuning"), Want(goal, "book", GOAL.answers), menus)
        for kind in KINDS
        for goal in ("asked", "refused")
    ]
    score_places.walk("toy", "tuning", cases, ["tekmor"])
    assert "found 100%" in capsys.readouterr().out
    kept = json.loads((tmp_path / "places-toy-tekmor-tuning.json").read_text(encoding="utf-8"))
    assert [visit["goal"] for visit in kept] == ["asked"] * len(KINDS)
