"""A recommender's scores change the order of results, of headings, and of what is in a category."""

import math

import numpy as np
import pytest

import tekmor
from tekmor.likes import strengths
from toys import books, embedder


@pytest.fixture(scope="module")
def menu():
    return tekmor.fit(books(), embedder=embedder())


@pytest.fixture(scope="module")
def shelf(menu):
    """A category that holds only books."""
    return next(
        c
        for c in menu.top.categories()
        if len(c.options) > 5 and all(isinstance(o, tekmor.Entry) for o in c.options)
    )


def ids(entries):
    return [entry.id for entry in entries]


def test_only_the_order_of_the_scores_counts():
    row = {"a": 0, "b": 1, "c": 2, "d": 3}
    want = [0.75, 0.5, 0.25, 0]
    for scores in (
        {"a": 9, "b": 5, "c": 1},
        {"a": 0.03, "b": 0.02, "c": -7},
        {"a": 3, "b": 2, "c": 1, "d": -math.inf},
        {"a": 3, "b": 2, "c": 1, "gone": 99},
    ):
        assert strengths(scores, row, 4).tolist() == want
    assert strengths({"a": 1, "b": 1}, row, 4).tolist() == [0.5, 0.5, 0, 0]


def test_what_someone_likes_moves_up_among_things_that_fit(menu):
    plain = ids(menu.search("whales", 12))
    now = [ids(menu.search("whales", 12, likes=[key])).index(key) for key in plain]
    assert all(after <= before for before, after in enumerate(now))
    assert sum(now) < sum(range(12)) / 2


def test_what_was_typed_counts_for_more_than_likes(menu):
    bread = [book.id for book in menu.search("bread", 12)]
    assert not set(ids(menu.screen("whales", likes=bread).results)) & set(bread)


def test_a_screen_for_someone_who_typed_nothing_shows_what_they_like(menu):
    screen = menu.screen(None, likes={"b7": 0.9, "b3": 0.8, "b9": 0.1})
    assert ids(screen.results)[:3] == ["b7", "b3", "b9"]
    assert screen.matched
    assert screen.menus
    assert not menu.screen(None).matched


def test_the_app_s_own_search_is_not_asked_when_nothing_was_typed():
    asked = []
    menu = tekmor.fit(books(), embedder=embedder(), search=lambda text, n: asked.append(text) or [])
    menu.screen(None, likes=["b1"])
    assert asked == []


def test_a_start_screen_takes_likes_too(menu):
    start = menu.place(None, likes=["b7"])
    assert start.menu.options[0].id == "b7"


def test_a_category_opens_with_the_best_few_and_keeps_the_rest(menu, shelf):
    order = ids(shelf.options)
    opened = menu.open(shelf.id, limit=2, likes=order[::-1])
    assert ids(opened.items) == order[::-1][:2]
    assert sorted(ids([*opened.items, *opened.rest])) == sorted(order)
    assert opened.category is shelf


def test_a_category_stays_as_it_is_when_nothing_is_known(menu, shelf):
    opened = menu.open(shelf.id)
    assert opened.items == shelf.options
    assert opened.rest == ()
    assert ids(menu.open(shelf.id, limit=3).items) == ids(shelf.options[:3])


def test_what_was_typed_orders_a_category(menu, shelf):
    last = shelf.options[-1]
    assert menu.open(shelf.id, last.text, limit=1).items == (last,)


def test_headings_keep_their_place_and_never_count_for_the_limit(menu):
    top = menu.open(menu.top.id, limit=0, likes=["b7"])
    assert top.headings == tuple(o for o in menu.top.options if isinstance(o, tekmor.Category))


def test_a_function_is_told_the_way_there_and_what_to_order(menu, shelf):
    spots = []

    def ours(spot):
        spots.append(spot)
        return spot.items[::-1]

    opened = menu.open(shelf.id, "whales", likes=ours)
    menu.screen("bread", likes=ours)
    menu.search("bread", likes=ours)
    menu.place({"page": "bread", "who": "a baker"}, likes=ours)
    assert spots[0].path[-1] is shelf
    assert spots[0].texts == ("whales",)
    assert sorted(spots[0].items) == sorted(ids(opened.items))
    assert [spot.path for spot in spots[1:]] == [(), (), ()]
    assert len(spots[1].items) == 60
    assert spots[3].texts == ("bread", "a baker")


def test_scores_for_one_category_alone_decide_its_order(menu, shelf):
    """Many recommenders score only the things they are asked about."""
    opened = menu.open(shelf.id, likes=lambda spot: {spot.items[-1]: 0.001})
    assert opened.items[0] is shelf.options[-1]


@pytest.mark.parametrize("answer", [ValueError("down"), 7, "b1", [("b1", 0.5)], {"b1": math.nan}])
def test_a_recommender_that_fails_is_left_out(menu, answer, caplog):
    def ours(spot):
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert menu.screen("whales", likes=ours) == menu.screen("whales")
    assert "recommender failed" in caplog.text


@pytest.mark.parametrize("likes", [7, "b1", {1: 0.5}, [1, 2], [("b1", 0.5)]])
def test_scores_that_cannot_be_right_are_an_error(menu, likes):
    with pytest.raises(TypeError):
        menu.screen("whales", likes=likes)
    with pytest.raises(ValueError, match="not a number"):
        menu.screen("whales", likes={"b1": math.nan})


def test_scores_from_numpy_work(menu):
    scores = dict(zip(["b7", "b3"], np.array([0.9, 0.8], dtype=np.float32), strict=True))
    assert ids(menu.screen(None, likes=scores).results)[:2] == ["b7", "b3"]


def test_a_recommender_never_hears_of_or_shows_what_is_hidden(menu, shelf):
    hidden = shelf.options[0].id
    mine = menu.seen_by(lambda key: key != hidden)
    asked = []

    def ours(spot):
        asked.extend(spot.items)
        return [hidden, "b7"]

    assert hidden not in ids(mine.screen(None, likes=ours).results)
    assert hidden not in ids(mine.open(shelf.id, likes=ours).items)
    assert hidden not in asked


def test_there_must_be_such_a_category(menu):
    with pytest.raises(tekmor.CatalogError, match="no category"):
        menu.open("menu:nowhere")
    with pytest.raises(ValueError, match="limit"):
        menu.open(menu.top.id, limit=-1)
