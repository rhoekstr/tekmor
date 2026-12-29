"""The other ways people look, worked out from the catalog and never asked for by name."""

import numpy as np
import pytest

import tekmor
from tekmor.items import Item
from toys import MAKERS, embedder, goods, novels


def letters(texts):
    """Counts letters, so that a word and its plural are close."""
    rows = np.zeros((len(texts), 26), dtype=np.float32)
    for row, text in enumerate(texts):
        for letter in text.lower():
            if letter.isalpha():
                rows[row, ord(letter) - 97] += 1
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)


# What a way is called


# The branch of a way


def test_new_things_never_add_a_heading_until_a_retrain():
    library = tekmor.fit(goods(), embedder=embedder())
    more = [Item(f"n{n}", f"new {n}", fields={"maker": "Zorn"}) for n in range(5)]
    library.add(more)
    titles = {c.title for c in library.top.options[-1].categories()}
    assert titles >= set(MAKERS)
    assert "Zorn" not in titles
    assert {i.id for i in more} <= {e.id for e in library.top.options[-1].entries()}
    library.retrain().accept()
    assert "Zorn" in {c.title for c in library.top.options[-1].categories()}


def test_things_that_are_nearly_all_alike_still_get_a_menu():
    """They once collapsed into fewer groups than planned, with no room left for the last ones."""
    library = tekmor.fit(novels(), embedder=tekmor.OwnEmbedder("letters", letters))
    assert {e.id for e in library.top.entries()} == {f"b{n}" for n in range(150)}


@pytest.fixture(scope="module")
def library():
    return tekmor.fit(novels(), embedder=embedder())


def test_browsing_by_a_field_reaches_everything_that_has_one(library):
    branch = library.top.options[-1]
    assert branch.title == "Author"
    assert {e.id for e in branch.entries()} == {f"b{n}" for n in range(1, 150)}
    assert all(len(c.options) >= 3 for c in branch.categories())
    assert any(c.step for c in branch.options)
    # It is an index. The menu itself still has one home for everything.
    assert library.path("b5")[0] != "Author"


def test_the_index_follows_new_items_and_comes_back_from_a_file(tmp_path):
    library = tekmor.fit(novels(), embedder=embedder())
    library.add([{"id": "n", "text": "robot", "fields": {"author": "Writer01, Ann"}}])
    assert "n" in {e.id for e in library.top.options[-1].entries()}
    library.save(tmp_path / "m.json")
    again = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    assert again.top == library.top


def by_maker(makers, count):
    """A menu of things by these makers in turn, that also has a branch by maker."""
    things = [
        {"id": f"t{n}", "text": f"thing {n}", "fields": {"maker": makers[n % len(makers)]}}
        for n in range(count)
    ]
    return tekmor.fit(things, embedder=embedder())


def made(menu):
    return [c.id for c in menu.top.options[-1].categories()]


@pytest.mark.parametrize(
    ("makers", "count", "maker"),
    [
        ([f"M{n:02}" for n in range(20)], 60, "Zed"),  # One more line than fits in one list.
        (MAKERS, 80, "Ames"),  # One more thing than fits under a heading.
        ([f"M{n:02}" for n in range(60)], 180, "Aa"),  # Before the first stretch.
    ],
)
def test_adding_and_removing_never_change_the_headings_of_a_branch(makers, count, maker):
    library = by_maker(makers, count)
    before = made(library)
    library.add([{"id": f"n{n}", "text": f"new {n}", "fields": {"maker": maker}} for n in range(9)])
    assert made(library) == before
    assert {f"n{n}" for n in range(9)} <= {e.id for e in library.top.options[-1].entries()}
    library.remove(["n0", "t0"])
    assert made(library) == before


def test_a_heading_outlives_the_loss_of_one_thing():
    library = by_maker(("Ames", "Boyd", "Cole"), 9)
    before = library.top
    library.remove(["t0"])
    assert [o.title for o in library.top.options[-1].options] == ["Ames", "Boyd", "Cole"]
    library.add([{"id": "t0", "text": "thing 0", "fields": {"maker": "Ames"}}])
    assert made(library) == [c.id for c in before.options[-1].categories()]


def test_no_name_is_spread_over_two_stretches():
    makers = [*MAKERS * 3, *(f"W{n:02}" for n in range(35) for _ in range(2))]
    stretches = by_maker(makers, len(makers)).top.options[-1].options
    assert len(stretches) >= 3
    inside = [{makers[int(e.id[1:])] for e in stretch.entries()} for stretch in stretches]
    assert sum(map(len, inside)) == len(set(makers))


def test_no_two_categories_share_an_id_whatever_the_fields_are_called():
    names = {"a": "b:c", "a:b": "c", "p": "x/from:y", "p/from:x": "y", "q": "50%", "q.1": "é/ü"}
    things = [
        {
            "id": f"i{n}",
            "text": f"thing {n}",
            "fields": {k: f"{v}{n % 4}" for k, v in names.items()},
        }
        for n in range(40)
    ]
    library = tekmor.fit(things, embedder=embedder())
    ids = [c.id for c in library.top.categories()]
    assert len(library.top.options) > len(names)
    assert len(ids) == len(set(ids))


# What a screen makes of it


def test_a_makers_name_finds_what_they_made():
    library = tekmor.fit(goods(), embedder=embedder())
    screen = library.screen("Boyd")
    assert {int(e.id[1:]) % 4 for e in screen.results} == {1}
    assert screen.menus[0].label == "Maker › Boyd"
