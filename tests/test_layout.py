"""A screen in parts, and searches that never ask a model."""

import pytest

import tekmor
from tekmor.menu import Category
from tekmor.signposts import Signposts
from toys import WRITERS, Counting, books, embedder, entry


@pytest.fixture(scope="module")
def library():
    return tekmor.fit(books(), embedder=embedder())


def test_a_screen_has_as_many_lines_in_each_part_as_asked(library):
    screen = library.screen(
        "whales", tekmor.Layout(results=4, fewest=4, more=2, menus=3), also=["b1", "b2", "b3"]
    )
    assert (len(screen.results), len(screen.more), len(screen.menus)) == (4, 2, 3)
    assert screen.options == (*screen.results, *screen.more, *screen.menus)
    assert not {e.id for e in screen.results} & {e.id for e in screen.more}
    bare = library.screen("whales", tekmor.Layout(results=3, more=0, menus=0))
    assert len(bare.options) == 3


def test_a_book_opens_a_menu_for_its_topic_and_one_for_its_author(library):
    screen = library.screen("book7", tekmor.Layout(results=1, menus=2))
    assert screen.results[0].id == "b7"
    topic, author = screen.menus
    assert "b7" in {e.id for e in topic.entries()}
    assert author.label == f"Author › {WRITERS[7 % 4]}"


def test_another_search_fills_its_own_part_without_repeats_or_strangers(library):
    first = library.screen("whales", tekmor.Layout(results=2, more=0)).results
    also = [first[0].id, "gone", "b1", "b1", "b2", "b3"]
    screen = library.screen("whales", tekmor.Layout(results=2, more=2), also=also)
    assert [entry.id for entry in screen.more] == ["b1", "b2"]


@pytest.mark.parametrize("text", ["", "xylophone"])
def test_when_nothing_matches_the_main_branches_are_shown(library, text):
    screen = library.screen(text, tekmor.Layout(results=3, menus=4))
    assert screen.menus
    assert len({e.id for menu in screen.menus for e in menu.entries()}) > 30


def test_headings_further_up_are_offered_only_when_asked():
    thing, *others = map(entry, "tabcdef")
    inner = Category("inner", "Inner", (thing, *others[:2]))
    top = Category("top", "Top", (Category("outer", "Outer", (inner, *others[2:4])), *others[4:]))
    signs = Signposts(top)
    assert [c.id for c in signs.around({"t": 1.0}, 5, 1)] == ["inner"]
    assert [c.id for c in signs.around({"t": 1.0}, 5, 2)] == ["inner", "outer"]
    assert signs.around({"e": 1.0}, 5, 2) == ()


@pytest.mark.parametrize("wrong", [{"results": -1}, {"fewest": -1}, {"menus": -1}, {"above": 0}])
def test_a_layout_with_impossible_numbers_is_refused(wrong):
    with pytest.raises(ValueError, match="layout"):
        tekmor.Layout(**wrong)


def test_opening_searching_and_laying_out_never_ask_the_model():
    model = Counting()
    menu = tekmor.fit(books(), llm=model, embedder=embedder())
    model.asked = 0
    menu.place("whales")
    menu.search("whales")
    menu.screen("whales", also=["b2"])
    menu.beside("b1")
    assert model.asked == 0


def own_search(text, count):
    return ["gone", *[f"b{n}" for n in range(1, 50, 5)]][:count]


def test_an_apps_own_search_adds_what_ours_did_not_show():
    menu = tekmor.fit(books(), embedder=embedder(), search=own_search)
    screen = menu.screen("whales", tekmor.Layout(results=3))
    assert [entry.id for entry in screen.more] == ["b1", "b6"]
    assert menu.screen("whales", tekmor.Layout(more=0)).more == ()
    theirs = menu.screen("whales", tekmor.Layout(results=0, more=5))
    assert theirs.results == ()
    held = {e.id for heading in theirs.menus for e in heading.entries()}
    assert {entry.id for entry in theirs.more} <= held


def test_only_results_close_behind_the_first_go_past_three(library):
    def shown(**layout):
        return len(library.screen("whales", tekmor.Layout(**layout)).results)

    assert shown(close=0) == 5
    assert shown(close=0, results=2) == 2
    assert shown(close=0, results=10) >= shown(results=10) >= shown(close=1, results=10) >= 3
    with pytest.raises(ValueError, match="close"):
        tekmor.Layout(close=2)


def test_when_nothing_matches_there_are_no_more_results_than_needed(library):
    assert len(library.screen("xylophone").results) == 3


def test_each_heading_is_chosen_for_what_the_ones_before_it_do_not_hold():
    def heading(key, inside):
        return Category(key, key, tuple(map(entry, inside)))

    top = Category("top", "Top", (heading("1", "abc"), heading("2", "abd"), heading("3", "efg")))
    signs = Signposts(top)
    wanted = {"a": 3.0, "b": 3.0, "c": 1.0, "e": 2.0}
    assert [c.id for c in signs.around(wanted, 2, 1)] == ["1", "3"]


def test_without_another_search_that_part_is_empty(library):
    assert library.screen("whales", tekmor.Layout(more=5)).more == ()


def is_down(text, count):
    raise ConnectionError("no route")


def gives_rows(text, count):
    return [{"id": "b1"}]


@pytest.mark.parametrize("search", [is_down, gives_rows])
def test_a_search_that_fails_is_reported_and_the_screen_still_opens(tmp_path, caplog, search):
    tekmor.fit(books(), embedder=embedder()).save(tmp_path / "m.json")
    menu = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder(), search=search)
    screen = menu.screen("whales")
    assert screen.results
    assert screen.more == ()
    assert "own search failed" in caplog.text


def test_a_change_to_the_menu_keeps_the_apps_own_search():
    menu = tekmor.fit(books(), embedder=embedder(), search=own_search)
    menu.add([{"id": "new", "text": "whales"}])
    assert menu.screen("clocks").more
