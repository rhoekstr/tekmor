"""What one person may not see must show nowhere. No model and no network."""

import random

import numpy as np
import pytest

import tekmor
from tekmor.errors import CatalogError
from tekmor.menu import Category
from toys import TOPICS, books, embedder, novels


def library(items=None, **settings):
    return tekmor.fit(items or books(150), embedder=embedder(), **settings)


def seen_in(menu, view, words):
    """Every entry that a view gives away in any answer."""
    screen = view.screen(words)
    start = view.place(words)
    options = [view.top, *screen.options, start.menu, *start.related, *view.search(words, 999)]
    for item in menu.items:
        try:
            options += view.beside(item.id, 99)
            view.path(item.id)
        except CatalogError:
            continue
    found = []
    for option in options:
        found += option.entries() if isinstance(option, Category) else [option]
    return found


@pytest.mark.parametrize("share", [0.02, 0.1, 0.5, 0.98])
@pytest.mark.parametrize("make", [books, novels])
def test_nothing_hidden_shows_in_any_answer(make, share):
    menu = library(make(150))
    ids = [item.id for item in menu.items]
    seen = set(random.Random(3).sample(ids, int(len(ids) * share)))
    view = menu.seen_by(seen)
    for words in ("whales", "murder clue", "Boyd, Bo", "zzz", ""):
        assert {key for e in seen_in(menu, view, words) for key in e.item_ids} == seen


def test_every_menu_leads_to_a_choice():
    menu = library(novels())
    for size in (1, 2, 5, 20, 80):
        view = menu.seen_by({f"b{n * 150 // size}" for n in range(size)})
        inner = [c for c in view.top.categories() if c is not view.top]
        assert all(len(c.options) > 1 for c in inner)
        for category in view.top.categories():
            keys = [option.id for option in category.options]
            assert len(keys) == len(set(keys))
        for item_id in (e.id for e in view.top.distinct()):
            titles = {c.title for c in view.top.categories()}
            assert set(view.path(item_id)) <= titles


def test_a_view_keeps_the_ids_of_the_categories():
    menu = library(novels())
    view = menu.seen_by({f"b{n}" for n in range(0, 150, 2)})
    assert {c.id for c in view.top.categories()} <= {c.id for c in menu.top.categories()}


def test_the_whole_menu_is_the_same_menu():
    menu = library()
    view = menu.seen_by(lambda item_id: True)
    assert view.top is menu.top
    assert view.screen("whales") == menu.screen("whales")


def test_someone_who_may_see_nothing_gets_empty_answers():
    menu = library()
    for view in (menu.seen_by([]), menu.seen_by(["no such item"]), menu.seen_by(lambda _: False)):
        assert view.top.options == ()
        assert view.search("whales") == ()
        for words in ("whales", "", None):
            assert view.screen(words).options == ()
            assert view.screen(words, also=["b1"]).options == ()
            assert list(view.place(words).menu.entries()) == []


def test_hidden_and_unknown_items_get_the_same_answer():
    view = library().seen_by(["b1", "b2"])
    for ask in (view.path, view.beside):
        for item_id in ("b3", "nope"):
            with pytest.raises(CatalogError, match=f"^There is no item '{item_id}'.$"):
                ask(item_id)


def test_the_apps_own_search_cannot_bring_hidden_items_back():
    menu = library(search=lambda words, count: ["b3", "b4", "b5"])
    view = menu.seen_by(lambda item_id: item_id not in ("b3", "b5"))
    layout = tekmor.Layout(results=0, more=3)
    assert [e.id for e in view.screen("whales", layout).more] == ["b4"]
    assert [e.id for e in view.screen("whales", layout, also=["b5", "b6"]).more] == ["b6"]


def test_visits_to_hidden_items_leave_no_trace():
    menu = library()
    for _ in range(9):
        menu.record(tekmor.Visit(chosen=(), found="b3", context="xylophone"))
    assert menu.screen("xylophone").matched
    assert not menu.seen_by(lambda item_id: item_id != "b3").screen("xylophone").matched


def variants():
    rows = [
        {"id": "p", "text": "secret prototype", "name": "Prototype"},
        {"id": "p1", "text": "small lamp", "name": "Lamp S", "variant_of": "p"},
        {"id": "p2", "text": "large lamp", "name": "Lamp L", "variant_of": "p"},
    ]
    return library([*rows, *books(60)])


def test_a_group_is_not_named_after_a_hidden_item():
    view = variants().seen_by(lambda item_id: item_id != "p")
    lamp = next(e for e in view.top.distinct() if e.id == "p")
    assert (lamp.name, lamp.text, lamp.item_ids) == ("Lamp S", "small lamp", ("p1", "p2"))
    assert view.search("lamp")[0] == lamp
    assert not view.screen("prototype").matched


def test_a_group_loses_only_its_hidden_variants():
    view = variants().seen_by(lambda item_id: item_id != "p1")
    lamp = next(e for e in view.top.distinct() if e.id == "p")
    assert (lamp.name, lamp.item_ids) == ("Prototype", ("p", "p2"))


async def unawaited(item_id):
    return False


@pytest.mark.parametrize("answer", [unawaited, lambda _: "no", lambda _: None, lambda _: 1])
def test_an_answer_that_is_not_yes_or_no_shows_nothing(answer, recwarn):
    with pytest.raises(TypeError, match="True or False"):
        library().seen_by(answer)


def test_numpy_answers_count():
    assert len(library().seen_by(lambda item_id: np.bool_(item_id == "b1")).top.distinct()) == 1


@pytest.mark.parametrize("sight", [None, "b1", 7])
def test_something_that_says_nothing_about_items_is_refused(sight):
    with pytest.raises(TypeError, match="IDs of items"):
        library().seen_by(sight)


def test_a_failing_check_shows_nothing():
    allowed = {"works": True}

    def can_see(item_id):
        if not allowed["works"]:
            raise ConnectionError("no answer")
        return True

    menu = library()
    view = menu.seen_by(can_see)
    allowed["works"] = False
    menu.add([{"id": "new", "text": "whales new"}])
    for _ in range(2):
        with pytest.raises(ConnectionError):
            view.search("whales")


def test_a_view_follows_the_menu():
    menu = library()
    listed, asked = menu.seen_by(["b0", "b5", "b10"]), menu.seen_by(lambda i: i != "b0")
    menu.add([{"id": "new", "text": "whales new"}])
    menu.remove(["b5"])
    assert {e.id for e in listed.search("whales")} == {"b0", "b10"}
    found = {e.id for e in asked.search("whales", 999)}
    assert "new" in found
    assert not found & {"b0", "b5"}


def test_the_model_only_reads_what_this_person_may_see():
    class Spy:
        name = "spy"
        heard = ""

        def complete(self, system, user, schema=None):
            self.heard += user
            raise tekmor.RefusalError("no")

    menu, spy = library(), Spy()
    menu._llm = spy
    menu._now = menu._engine_for(menu._state)
    whales = {item.id for item in menu.items if item.text.startswith("whales")}
    menu.seen_by(whales).place("anything", seconds=None)
    assert "hale" in spy.heard
    assert not [topic for topic in TOPICS[1:] if topic in spy.heard.casefold()]


def test_facts_fill_the_screen_before_anyone_types():
    menu = library()
    seeded = menu.screen({"page": "whales", "history": "clocks"})
    assert seeded.matched
    assert seeded.results[0].text.startswith("whales")
    assert menu.screen({"page": " ", "history": "clocks"}) == menu.screen("clocks")
    assert menu.screen({"page": "whales"}) == menu.screen("whales")


def test_a_screen_says_when_nothing_fits():
    menu = library()
    assert menu.screen("whales").matched
    assert not menu.screen("xylophone").matched
    assert not menu.screen("").matched


def test_a_short_list_without_menus_still_opens_with_something():
    few = library(books(8))
    assert few.screen("").results == tuple(few.top.distinct()[:5])
