"""More homes for popular things that many people first look for somewhere else."""

import pytest

import tekmor
from tekmor.effort import EffortModel
from tekmor.habits import Habits, Move, give
from tekmor.menu import Category
from tekmor.visits import Visit
from toys import books, embedder, entry, shelf


@pytest.fixture
def menu():
    return Category("top", "Top", tuple(map(shelf, ("pantry", "baking", "pets"))))


def people(count, *looked, found="pantry0"):
    return [Visit((*looked, found), found)] * count


def earned(menu, *visits):
    return Habits([v for group in visits for v in group], EffortModel()).moves(menu)


def test_a_popular_thing_that_most_people_look_for_elsewhere_gets_a_home_there(menu):
    moves = earned(menu, people(20, "baking", "pantry"), people(5, "pantry"))
    assert moves == (Move("pantry0", ("baking",)),)
    after = held(give(menu, moves))
    assert "pantry0" in after["baking"] & after["pantry"]


def held(menu):
    return {category.id: {entry.id for entry in category.entries()} for category in menu.options}


def test_a_new_home_replaces_one_where_hardly_anyone_looks(menu):
    twice = give(menu, [Move("pantry0", ("pets",))])
    visits = [people(8, "pantry"), people(2, "pets"), people(20, "baking", "pantry")]
    moves = earned(twice, *visits)
    assert moves == (Move("pantry0", ("baking",), ("pets",)),)
    after = held(give(twice, moves))
    assert "pantry0" in after["baking"] & after["pantry"]
    assert "pantry0" not in after["pets"]


def test_a_real_minority_earns_a_home_too(menu):
    assert earned(menu, people(10, "baking", "pantry"), people(30, "pantry"))


def test_a_home_where_people_look_stays_and_there_can_be_three(menu):
    twice = give(menu, [Move("pantry0", ("pets",))])
    visits = [people(20, "pantry"), people(12, "pets"), people(10, "baking", "pantry")]
    moves = earned(twice, *visits)
    assert moves == (Move("pantry0", ("baking",)),)
    assert all("pantry0" in inside for inside in held(give(twice, moves)).values())


def test_one_thing_can_earn_two_homes_at_once(menu):
    visits = [people(15, "pets", "pantry"), people(20, "baking", "pantry"), people(15, "pantry")]
    assert earned(menu, *visits) == (Move("pantry0", ("baking", "pets")),)


def test_a_menu_is_never_left_with_fewer_than_three():
    small = Category("small", "Small", tuple(map(entry, ("small0", "small1", "pantry0"))))
    top = Category("top", "Top", (shelf("pantry"), shelf("baking"), small))
    assert earned(top, people(30, "baking", "pantry")) == (
        Move("pantry0", ("baking",), ("pantry",)),
    )


@pytest.mark.parametrize(
    ("elsewhere", "right"),
    [(15, 0), (5, 95), (4, 16)],
    ids=["too few people", "a few people of many", "could be luck"],
)
def test_a_weak_signal_changes_nothing(menu, elsewhere, right):
    assert not earned(menu, people(elsewhere, "baking", "pantry"), people(right, "pantry"))


def test_only_the_first_place_people_look_counts(menu):
    assert not earned(menu, people(30, "pantry", "baking", "pantry"))


def test_a_menu_that_people_pass_through_is_no_place_to_look():
    top = nested()
    assert not earned(top, people(40, "outer", "pantry"))
    assert earned(top, people(40, "outer", "pets", "pantry")) == (Move("pantry0", ("pets",)),)


def test_a_thing_beside_menus_earns_a_home_in_one_where_people_look():
    visits = [Visit(("outer", "pantry"), "loose0")] * 100
    assert earned(nested(), visits) == (Move("loose0", ("pantry",)),)


LOOSE = shelf("loose", 3).options


def nested():
    """The pantry and three loose things in one menu, and the pets in another."""
    outer = Category("outer", "Outer", (shelf("pantry"), *LOOSE))
    return Category("top", "Top", (outer, shelf("pets")))


@pytest.mark.parametrize(
    ("top", "above"),
    [(nested(), ["outer"]), (Category("top", "Top", (*LOOSE, shelf("pets"))), [])],
    ids=["beside other menus", "in the first menu"],
)
def test_people_who_go_straight_to_a_loose_thing_count(top, above):
    lost = people(25, "pets", *above, found="loose0")
    assert earned(top, lost)
    assert not earned(top, lost, people(2000, *above, found="loose0"))


@pytest.mark.parametrize("path", [("loose0",), ()], ids=["with its words", "without its words"])
def test_a_search_is_no_browsing(path):
    top = Category("top", "Top", (*LOOSE, shelf("pets")))
    searched = [Visit(path, "loose0", "loose thing" if path else None)] * 2000
    assert earned(top, people(25, "pets", found="loose0"), searched)


def test_people_who_scatter_are_no_sign_of_a_better_place(menu):
    visits = [people(4, key, "pantry") for key in ("baking", "pets")]
    assert not earned(menu, *visits, people(20, "pantry"))


def test_a_busy_menu_is_not_made_longer_for_a_thing_few_want(menu):
    signal = people(20, "baking", "pantry")
    assert earned(menu, signal, people(100, "baking", found="baking1"))
    assert not earned(menu, signal, people(3000, "baking", found="baking1"))


def standing(library, wanted):
    """Its homes in the main menu, without the branches for other ways of looking."""
    main = [option for option in library.top.options if not option.id.startswith("menu:by-")]
    return [e for option in main for e in option.entries() if e.id == wanted]


def test_a_retrain_gives_the_home_shows_it_and_keeps_it(tmp_path):
    library = tekmor.fit(books(), embedder=embedder())
    first, second = [c for c in library.top.categories() if c is not library.top][:2]
    wanted = first.options[0].id
    assert not library.retrain().diff().learned
    for _ in range(30):
        library.record(Visit((second.id, first.id, wanted), wanted))
    draft = library.retrain()
    assert draft.diff().learned == ((wanted, (second.title,)),)
    assert len(standing(library, wanted)) == 1
    draft.accept()
    library.save(tmp_path / "m.json")
    again = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    assert len(standing(again, wanted)) == 2
    # People now find it there at once, which is no reason to take it away again.
    again.record(Visit((second.id, wanted), wanted))
    again.retrain().accept()
    assert len(standing(again, wanted)) == 2
