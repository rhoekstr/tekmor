"""Learning from what other people opened."""

import pytest

import tekmor
from tekmor.memory import Memory
from tekmor.tuning import Tuning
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


def test_only_the_latest_visits_count():
    embed = embedder().vectors
    memory = Memory(embed, [Visit((), "old", "whales")] * 130, keep=100)
    rows = {"old": 0, "new": 1}
    memory.add(*[Visit((), "new", "whales")] * 99)
    old, new = memory.shares(embed(["whales"])[0], rows, 2)
    assert 0 < old < 0.11 < new
    memory.add(Visit((), "new", "whales"))
    assert memory.shares(embed(["whales"])[0], rows, 2)[0] == 0


def shares(opened, **tuning):
    """What each of three things gets after these were opened for the same words."""
    embed = embedder().vectors
    memory = Memory(embed, [Visit((), key, "whales") for key in opened])
    return memory.shares(embed(["whales"])[0], {"a": 0, "b": 1, "c": 2}, 3, Tuning(**tuning))


def test_one_clear_answer_gets_the_same_however_split_visits_count():
    for split in (0, 0.5, 1):
        assert shares("a" * 8, split=split) == pytest.approx([0.8, 0, 0])


def test_split_says_how_much_several_good_answers_get():
    none, some, full = (shares("abc" * 6, split=split)[0] for split in (0, 0.5, 1))
    assert (none, full) == pytest.approx((0.3, 0.9))
    assert none < some < full
    assert shares("abc" * 6) == pytest.approx([some] * 3)


def test_what_was_opened_less_gets_less():
    for split in (0, 0.5, 1):
        a, b, c = shares("aaaaab", split=split)
        assert a > b > c == 0


def test_things_opened_equally_often_all_come_up(library):
    *_, one, two, three = ids(library.search("whales", 8))
    for found in (one, two, three) * 10:
        library.record(Visit(("x",), found=found, context="whales"))
    assert {one, two, three} <= set(ids(library.search("whales", 5)))
