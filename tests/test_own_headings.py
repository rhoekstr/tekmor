"""Headings that came with the catalog, as a coding agent writes them, are the menu."""

import pytest

import tekmor

ROWS = {
    "Games > Board games": ("Chess", "Go", "Ludo"),
    "Games > Card games": ("Poker", "Rummy", "Snap"),
    "games": ("Darts",),
    "Draw and write | Games": ("Hangman",),
    "Draw and write": ("Crayons", "Paint", "Fountain pen"),
}


def rows(places=None):
    return [
        {
            "id": name.lower(),
            "name": name,
            "text": f"{name} for a rainy day",
            "fields": {"heading": place, "type": ("Toy", "Tool", "Gift")[n % 3]},
        }
        for place, names in (places or ROWS).items()
        for n, name in enumerate(names)
    ]


def made(items=None, **settings):
    settings = {"heading_field": "heading", "embedder": tekmor.words_embedder()} | settings
    return tekmor.fit(items or rows(), **settings)


def outline(category):
    return {
        option.label: outline(option) if isinstance(option, tekmor.Category) else None
        for option in category.options
    }


WHOLE = {
    "Games": {
        "Board games": dict.fromkeys(("Chess", "Go", "Ludo")),
        "Card games": dict.fromkeys(("Poker", "Rummy", "Snap")),
        "Darts": None,
        "Hangman": None,
    },
    "Draw and write": dict.fromkeys(("Hangman", "Crayons", "Paint", "Fountain pen")),
}


def test_the_headings_are_the_menu_and_nothing_stands_beside_them():
    menu = made(type_field="type")
    assert outline(menu.top) == WHOLE
    assert menu.path("chess") == ("Games", "Board games")
    assert [entry.label for entry in menu.open("menu:in:Games/Board games").items]
    assert menu.health().unplaced == ()
    assert menu.screen("poker").menus[0].label.endswith("Card games")


def test_another_field_is_still_another_way_to_look():
    assert set(outline(made().top)) == {*WHOLE, "Type"}


def test_a_large_catalog_gets_no_headings_of_its_own():
    places = {f"Room {n}": [f"Thing {n} {k}" for k in range(20)] for n in range(5)}
    assert set(outline(made(rows(places), type_field="type").top)) == set(places)


def test_one_home_each_when_asked():
    assert "Hangman" not in outline(made(multiple_homes=False, type_field="type").top)["Games"]


def test_what_needs_another_heading_is_listed():
    places = {"Games": ("Chess", "Go", "Ludo"), "Alone": ("Kite",), "": ("Rope",)}
    menu = made(rows(places))
    assert outline(menu.top) == {
        "Games": dict.fromkeys(places["Games"]),
        "Kite": None,
        "Rope": None,
    }
    assert set(menu.health().unplaced) == {"kite", "rope"}


def test_a_long_list_is_named_so_that_it_can_be_divided():
    menu = made(rows({"Games": [f"Game {n}" for n in range(120)]} | {"Art": ("Ink", "Pen", "Nib")}))
    health = menu.health()
    assert health.crowded == ("menu:in:Games",)
    assert not health.retrain, "a retrain would not divide it"


def test_new_things_go_under_their_heading():
    menu = made(type_field="type")
    new = rows({"Games > Card games": ("Whist",), "Games > Dice": ("Yatzy",), "Food": ("Cake",)})
    whist, yatzy, cake = menu.add(new)
    assert (whist.path, whist.fit) == (("Games", "Card games"), "strong")
    assert (yatzy.path, yatzy.fit) == (("Games",), "weak")
    assert cake.fit == "weak"
    assert set(menu.health().unplaced) == {"yatzy", "cake"}
    assert set(outline(menu.top)) == set(WHOLE), "adding makes no heading"


def test_a_changed_heading_counts_from_the_next_retrain(tmp_path):
    menu = made(type_field="type")
    moved = {"Draw and write": ("Darts",), "Puzzles": ("Chess", "Go", "Ludo")}
    menu.update(rows(moved))
    assert outline(menu.top) == WHOLE
    assert set(menu.health().unplaced) == {"darts", "chess", "go", "ludo"}
    menu.save(tmp_path / "menu.json")
    menu = tekmor.Menu.load(tmp_path / "menu.json")
    menu.retrain().accept()
    top = outline(menu.top)
    # "Games" has fewer than three things of its own now, so what was in it went one level up.
    assert set(top) == {"Card games", "Draw and write", "Puzzles"}
    assert "Darts" in top["Draw and write"]
    assert menu.health().unplaced == ()


def test_a_field_that_nothing_has_is_an_error():
    with pytest.raises(tekmor.CatalogError, match="'topic', which should say which heading"):
        made(heading_field="topic")
