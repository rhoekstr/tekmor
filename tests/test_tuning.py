"""What an app may set its own way."""

import json
from dataclasses import fields

import pytest

import tekmor
from tekmor import Tuning, Visit
from tekmor.items import Entry
from toys import books, embedder


@pytest.fixture
def library():
    return tekmor.fit(books(), embedder=embedder())


def ids(entries):
    return [entry.id for entry in entries]


def visited(menu, found, times=5):
    for _ in range(times):
        menu.record(Visit(("x",), found=found, context="whales"))


# The settings themselves


@pytest.mark.parametrize(
    "wrong",
    [
        {"visits": -1},
        {"meaning": float("nan")},
        {"words": float("inf")},
        {"split": 1.1},
        {"alike": 1},
        {"longest": 0},
        {"shortest": 9, "longest": 8},
        {"guess": 0},
    ],
)
def test_a_setting_out_of_range_is_refused(wrong):
    with pytest.raises(ValueError, match=next(iter(wrong))):
        Tuning(**wrong)


@pytest.mark.parametrize("wrong", [{"visits": "8"}, {"visits": True}, {"longest": 9.5}])
def test_a_setting_of_the_wrong_kind_is_refused(wrong):
    with pytest.raises(TypeError, match=next(iter(wrong))):
        Tuning(**wrong)


def test_every_setting_has_a_range():
    for field in fields(Tuning):
        with pytest.raises(ValueError, match=field.name):
            Tuning(**{field.name: -5})


# Keeping them


def test_only_what_differs_is_saved_and_it_comes_back(tmp_path):
    path = tmp_path / "m.json"
    chosen = Tuning(visits=4, longest=8)
    tekmor.fit(books(), embedder=embedder(), tuning=chosen).save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["tuning"] == {"visits": 4, "longest": 8}
    menu = tekmor.Menu.load(path, embedder=embedder())
    menu.retrain().accept()
    assert menu.tuning == chosen
    other = tekmor.Menu.load(path, embedder=embedder(), tuning=Tuning(visits=0))
    assert other.tuning == Tuning(visits=0)


def test_a_menu_saved_without_settings_gets_the_defaults(library, tmp_path):
    path = tmp_path / "m.json"
    library.save(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    del body["tuning"]
    path.write_text(json.dumps(body))
    assert tekmor.Menu.load(path, embedder=embedder()).tuning == Tuning()


def test_tuning_works_at_once_and_leaves_the_menu_alone(library):
    before, top = ids(library.search("whales", 20)), library.top
    view = library.seen_by(lambda _: True)
    visited(library, before[-1])
    learned = ids(library.search("whales", 20))
    assert learned != before
    library.tune(Tuning(visits=0))
    assert ids(library.search("whales", 20)) == ids(view.search("whales", 20)) == before
    library.tune(Tuning())
    assert ids(library.search("whales", 20)) == learned
    assert library.top == top


def test_undo_goes_back_to_the_earlier_menu_and_keeps_the_settings(library):
    top = library.top
    library.retrain().accept()
    library.tune(Tuning(words=9))
    library.undo()
    assert library.top == top
    assert library.tuning == Tuning(words=9)


def test_fewer_visits_can_be_remembered(library):
    before = ids(library.search("whales", 20))
    visited(library, before[-2])
    alone = tekmor.fit(books(), embedder=embedder())
    for menu in (library, alone):
        visited(menu, before[-1])
    assert ids(library.search("whales", 20)) != ids(alone.search("whales", 20))
    library.tune(Tuning(remembered=5))
    assert ids(library.search("whales", 20)) == ids(alone.search("whales", 20))


# What they do


def test_visits_count_for_as_much_as_they_are_given(library):
    last = ids(library.search("whales", 20))[-1]
    visited(library, last, 1)

    def place(weight):
        library.tune(Tuning(visits=weight))
        return ids(library.search("whales", 50)).index(last)

    assert place(0) >= place(8) >= place(100) == 0
    assert place(0) > 0


def test_likes_can_outweigh_the_words_or_count_for_nothing(library):
    before = ids(library.search("whales", 20))
    likes = {before[-1]: 1.0}
    library.tune(Tuning(likes=0))
    assert ids(library.search("whales", 20, likes=likes)) == before
    library.tune(Tuning(likes=1000))
    assert ids(library.search("whales", 1, likes=likes)) == [before[-1]]


def test_a_start_screen_is_as_long_as_it_is_told(library):
    for longest in (1, 4, 9):
        library.tune(Tuning(shortest=min(4, longest), longest=longest))
        assert len(library.place("whales").menu.options) <= longest
    library.tune(Tuning(shortest=12, longest=12))
    assert len(library.place("whales").menu.options) == 12


def test_a_start_screen_shows_more_things_or_more_headings(library):
    def share_of_things(things):
        library.tune(Tuning(things=things))
        options = library.place("something to read").menu.options[:-1]
        return sum(isinstance(option, Entry) for option in options) / len(options)

    assert share_of_things(0) == 0
    assert share_of_things(0) <= share_of_things(0.5) <= share_of_things(1) == 1
