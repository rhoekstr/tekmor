"""A misspelled word finds what was meant, and a name finds its thing before it is complete."""

import pytest

import tekmor
from toys import embedder

ROWS = {
    "Kindling": "A recommender that learns what people like",
    "The kind stranger": "A kind story about being kind to people",
    "Gravel": "How fragile road maps are, with satellite pictures",
    "Asteria": "A chart of the stars",
    "Morass": "A strategy game in a swamp, made in 2019",
    "Long lake": "Where to swim on warm days",
}


@pytest.fixture
def menu():
    rows = [{"id": name, "name": name, "text": text} for name, text in ROWS.items()]
    return tekmor.fit(rows, embedder=tekmor.words_embedder())


@pytest.mark.parametrize("typing", [False, True])
@pytest.mark.parametrize(
    ("text", "meant"),
    [
        ("satelite", "Gravel"),
        ("satellite pictuers", "Gravel"),
        ("kindeling", "Kindling"),
        ("ASTEREA", "Asteria"),
        ("stratgey game", "Morass"),
    ],
)
def test_a_misspelled_word_finds_what_was_meant(menu, text, meant, typing):
    screen = menu.screen(text, typing=typing)
    assert (screen.results[0].id, screen.matched) == (meant, True)
    assert meant not in screen.guesses
    assert menu.search(text, 1, typing=typing)[0].id == meant


def test_a_word_may_be_misspelled_before_it_is_complete(menu):
    assert menu.screen("sateli", typing=True).results[0].id == "Gravel"
    assert not menu.screen("sateli").matched


@pytest.mark.parametrize("text", ["cake", "lak", "2018", "zzzz", "mammoth"])
def test_another_word_is_not_taken_for_one_here(menu, text):
    assert not menu.screen(text).matched


def test_a_word_that_is_here_stays_as_it_is(menu):
    """Here "like" is no slip for "lake"."""
    screen = menu.screen("like")
    assert screen.results[0].id == "Kindling"
    assert "Long lake" not in {r.id for r in screen.results} - set(screen.guesses)


@pytest.mark.parametrize(
    ("text", "typing", "corrected"),
    [
        ("Satelite", False, {"satelite": "satellite"}),
        (
            "satelites over stratgey games",
            False,
            {"satelites": "satellite", "stratgey": "strategy"},
        ),
        ("pictuers", False, {"pictuers": "pictures"}),
        ("fragiel", False, {"fragiel": "fragile"}),
        ("swiming", False, {"swiming": "swim"}),
        ("sateli", True, {"sateli": "satellite"}),
        ("sateli", False, {}),
        ("satell", True, {}),
        ("satellite", False, {}),
        ("the zzzz", False, {}),
        ("", False, {}),
    ],
)
def test_a_screen_says_which_words_it_used(menu, text, typing, corrected):
    """In whole words, although words are compared without their endings."""
    assert menu.screen(text, typing=typing).corrected == corrected


@pytest.mark.parametrize("text", ["swimming", "swims"])
def test_a_word_without_its_ending_is_not_taken_for_a_distant_one(text):
    """ "swim" is one letter from "sim", and nobody who types it means that."""
    rows = [{"id": "a", "text": "A sim of a city"}, {"id": "b", "text": "Maps"}]
    menu = tekmor.fit(rows, embedder=tekmor.words_embedder())
    assert menu.screen(text).corrected == {}


def test_a_misspelled_name_still_comes_first():
    """Also when other things have that word more often."""
    rows = [{"id": "name", "name": "Gravel", "text": "Gravel. How fragile maps are, and much else"}]
    rows += [{"id": f"path{n}", "text": f"gravel gravel path{n}"} for n in range(5)]
    menu = tekmor.fit(rows, embedder=tekmor.words_embedder())
    for text, typing in [("gravel", False), ("gravvel", False), ("gravvel", True)]:
        assert menu.search(text, 1, typing=typing)[0].id == "name"


def test_the_meaning_of_the_corrected_word_counts():
    """Going by meaning alone, a misspelled word would find anything."""
    rows = [{"id": name, "name": name, "text": text} for name, text in ROWS.items()]
    menu = tekmor.fit(rows, embedder=embedder())
    menu.tune(tekmor.Tuning(words=0))
    right, slip = menu.screen("satellite pictures"), menu.screen("satelite picturs")
    assert right.results[0].id == slip.results[0].id == "Gravel"


def test_a_word_someone_may_not_see_is_not_given_away(menu):
    seen = menu.seen_by(lambda item: item != "Gravel")
    assert seen.screen("satelite").corrected == {}


def test_it_can_be_turned_off(menu):
    menu.tune(tekmor.Tuning(spelling=0))
    assert not menu.screen("satelite").matched
    assert menu.screen("satelite").corrected == {}
    assert menu.screen("satellite").matched


def test_the_start_of_a_name_comes_before_the_same_word_elsewhere(menu):
    assert menu.search("kind", 1, typing=True)[0].id == "Kindling"
    assert menu.search("kind", 1)[0].id == "The kind stranger"
