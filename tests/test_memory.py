"""Learning from what other people opened."""

import pytest

import tekmor
from tekmor.memory import Memory
from tekmor.visits import Visit
from toys import books, embedder


@pytest.fixture
def library():
    return tekmor.fit(books(), embedder=embedder())


def ids(entries):
    return [entry.id for entry in entries]


def test_what_others_opened_comes_up_for_the_same_words(library):
    fifth = ids(library.search("whales", 5))[-1]
    for _ in range(3):
        library.record(Visit(("x",), found=fifth, context="whales"))
    assert ids(library.search("whales", 1)) == [fifth]
    assert fifth in ids(library.screen("whales").results)


def test_other_searches_stay_as_they_were(library):
    before = ids(library.search("clocks", 10))
    fifth = ids(library.search("whales", 5))[-1]
    library.record(Visit(("x",), found=fifth, context="whales"))
    assert ids(library.search("clocks", 10)) == before


@pytest.mark.parametrize(
    "visit",
    [
        Visit(("x",), found=None, context="whales"),
        Visit(("x",), found="b1", context=None),
        Visit(("x",), found="b1", context="  "),
        Visit(("x",), found="gone", context="whales"),
    ],
)
def test_visits_that_say_too_little_change_nothing(library, visit):
    before = ids(library.search("whales", 20))
    library.record(visit)
    assert ids(library.search("whales", 20)) == before


def test_a_perfect_match_is_not_pushed_aside_by_something_unrelated(library):
    first, *_, unrelated = ids(library.search("whales", 50))
    library.record(Visit(("x",), found=unrelated, context="whales"))
    assert ids(library.search("whales", 1)) == [first]


def test_what_was_learned_survives_saving_and_a_retrain(library, tmp_path):
    fifth = ids(library.search("whales", 5))[-1]
    for _ in range(3):
        library.record(Visit(("x",), found=fifth, context="whales"))
    library.save(tmp_path / "m.json")
    again = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    again.retrain().accept()
    assert ids(again.search("whales", 1)) == [fifth]


def test_only_the_latest_visits_count(monkeypatch):
    monkeypatch.setattr(Memory, "KEEP", 100)
    embed = embedder().vectors
    memory = Memory(embed, [Visit((), "old", "whales")] * 130)
    rows = {"old": 0, "new": 1}
    memory.add(*[Visit((), "new", "whales")] * 99)
    old, new = memory.shares(embed(["whales"])[0], rows, 2)
    assert 0 < old < 0.05 < new
    memory.add(Visit((), "new", "whales"))
    assert memory.shares(embed(["whales"])[0], rows, 2)[0] == 0
