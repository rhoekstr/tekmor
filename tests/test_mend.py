"""Every item under a heading that covers it: moving misfits, new headings, and leftovers."""

import json
from collections import Counter

import pytest

from tekmor.fit import Fitter
from tekmor.items import Entry
from tekmor.mend import Mender
from tekmor.menu import Category, rule_breaks
from tekmor.misfits import ModelChecker
from tekmor.settle import Settler
from tekmor.titles import ExampleTitler
from toys import embed, entry

KINDS = {"mop": "Cleaning", "fly": "Pest Control", "shelf": "Storage", "pan": "Kitchen"}


class Follower:
    """Sends each thing to the heading of its kind, when the menu has it."""

    def file(self, groups, above=()):
        order = ["mop", "shelf", "pan"]
        return {e.id: order.index(kind(e)) if kind(e) in order else 0 for g in groups for e in g}

    def follow(self, titles, entries, above=()):
        titles = list(titles)
        wanted = {e.id: KINDS.get(kind(e)) for e in entries}
        return {key: titles.index(t) if t in titles else -1 for key, t in wanted.items()}

    def also(self, titles, entries, home, above=()):
        return {}


class Honest:
    def misfits(self, titles, members, above=()):
        return {
            (n, e.id)
            for n, group in enumerate(members)
            for e in group
            if KINDS.get(kind(e)) != titles[n]
        }


def kind(e):
    return e.name.split()[0]


def things(**counts):
    return [entry(f"{name} {n}") for name, count in counts.items() for n in range(count)]


def suggest(new=(), renamed=()):
    reply = {"new": list(new), "renamed": [{"heading": h, "title": t} for h, t in renamed]}
    return lambda *_: json.dumps(reply)


def mend(complete, titles, members):
    return Mender(complete, Follower(), Honest()).mend(titles, members)


def test_misfits_that_belong_together_get_their_own_heading():
    members = [things(mop=5, fly=4), things(shelf=5)]
    titles, groups, odd = mend(suggest(new=["Pest Control"]), ["Cleaning", "Storage"], members)
    assert titles == ["Cleaning", "Storage", "Pest Control"]
    assert [len(g) for g in groups] == [5, 5, 4]
    assert odd == []


def test_a_misfit_moves_to_a_heading_that_covers_it():
    members = [[*things(mop=4), entry("shelf x")], things(shelf=5)]
    titles, groups, odd = mend(suggest(), ["Cleaning", "Storage"], members)
    assert [len(g) for g in groups] == [4, 6]
    assert (titles, odd) == (["Cleaning", "Storage"], [])


def test_a_heading_too_small_to_stand_is_not_added():
    members = [things(mop=5, fly=2), things(shelf=5)]
    titles, groups, odd = mend(suggest(new=["Pest Control"]), ["Cleaning", "Storage"], members)
    assert titles == ["Cleaning", "Storage"]
    # Two flies fit under neither heading, so they are handed back to be shown by name.
    assert [e.name for e in odd] == ["fly 0", "fly 1"]
    assert [len(g) for g in groups] == [5, 5]


@pytest.mark.parametrize("bad", ["Other", "Cleaning", "Flies and other bugs", ""])
def test_headings_that_break_a_rule_are_never_used(bad):
    members = [things(mop=5, fly=4), things(shelf=5)]
    titles, _, _ = mend(suggest(new=[bad]), ["Cleaning", "Storage"], members)
    assert titles == ["Cleaning", "Storage"]


def test_a_change_that_leaves_more_trouble_is_dropped():
    members = [things(mop=5, fly=1), things(shelf=5)]
    titles, _, _ = mend(suggest(renamed=[(2, "Rooms")]), ["Cleaning", "Storage"], members)
    assert titles == ["Cleaning", "Storage"]


def test_a_category_is_never_emptied_below_three():
    members = [[*things(mop=2), entry("odd 1")], things(shelf=5)]
    _, groups, odd = mend(suggest(), ["Cleaning", "Storage"], members)
    assert [len(g) for g in groups] == [3, 5]
    assert odd == []


class KindTitler:
    """Names each group after its commonest kind."""

    def titles(self, siblings, drafts=(), strays=(), above=()):
        if above:
            return ExampleTitler().titles(siblings)
        names = [[kind(e) for e in g] for g in siblings]
        return [KINDS[max(sorted(set(n)), key=n.count)] for n in names]


@pytest.mark.parametrize("odd", [1, 2, 4])
def test_odd_things_stand_by_name_or_go_in_other_and_nothing_is_lost(odd):
    entries = things(mop=25, shelf=25, pan=25, odd=odd)
    mender = Mender(suggest(), Follower(), Honest())
    top = Fitter(embed, KindTitler(), filer=Follower(), mender=mender).fit(entries)
    assert rule_breaks(top, entries).total() == 0
    last = top.options[-1]
    if odd < 3:
        assert [o.name for o in top.options if isinstance(o, Entry)] == [
            f"odd {n}" for n in range(odd)
        ]
    else:
        assert isinstance(last, Category)
        assert last.title == "Other"
        assert {e.name for e in last.entries()} == {f"odd {n}" for n in range(odd)}


def test_the_checker_ignores_numbers_it_was_not_given():
    def complete(system, prompt, shape):
        rows = [{"heading": 1, "misfits": [2, 0, 99]}, {"heading": 7, "misfits": [1]}]
        return json.dumps({"headings": rows})

    found = ModelChecker(complete).misfits(
        ["Cleaning", "Storage"], [things(mop=3), things(shelf=3)]
    )
    assert found == {(0, "mop 1")}
    assert ModelChecker(complete).misfits([], []) == set()


def shelf(number, title, *options):
    return Category(str(number), title, tuple(options))


def full_house(*others):
    """Fly traps are left over in the kitchen, although there is a place for them under Garden."""
    return shelf(
        0,
        "Top",
        shelf(
            1,
            "Kitchen",
            shelf(11, "Kitchen", *things(pan=4)),
            shelf("menu:1.other", "Other", *others),
        ),
        shelf(
            2,
            "Garden",
            shelf(21, "Pest Control", *things(fly=3)),
            shelf(22, "Pots", *things(mop=3)),
            shelf(23, "Seeds", *things(seed=3)),
        ),
        shelf(3, "Storage", *things(shelf=5)),
    )


def to_place(wanted):
    """A model that sends every thing to the place whose heading ends in ``wanted``."""

    def complete(system, prompt, shape):
        rows, thing = [], 0
        for line in prompt.splitlines():
            if line.startswith("Thing"):
                thing = int(line.split()[1].rstrip(":"))
            elif f"{wanted} (" in line:
                rows.append({"thing": thing, "place": int(line.split(".")[0])})
        return json.dumps({"places": rows})

    return complete


class LastWord:
    """Judges a path by its last heading."""

    def misfits(self, titles, members, above=()):
        return Honest().misfits([t.split(" > ")[-1] for t in titles], members)


def test_a_leftover_moves_to_a_better_place_in_another_branch():
    top = full_house(entry("fly trap"), entry("odd 1"), entry("odd 2"))
    settled = Settler(to_place("Pest Control"), LastWord(), embed).settle(top)
    assert rule_breaks(settled, list(top.entries())).total() == 0
    homes = {c.title: [e.name for e in c.entries()] for c in settled.categories()}
    assert "fly trap" in homes["Pest Control"]
    # The checker does not accept the odd things there. Two are too few for "Other".
    assert [o.name for o in settled.options[0].options if isinstance(o, Entry)] == [
        "odd 1",
        "odd 2",
    ]
    assert "Other" not in homes


def test_a_leftover_with_a_good_second_home_leaves_other():
    top = full_house(entry("shelf 0"), *things(odd=3))
    settled = Settler(to_place("nowhere"), LastWord(), embed).settle(top)
    other = next(c for c in settled.categories() if c.title == "Other")
    assert [e.name for e in other.entries()] == ["odd 0", "odd 1", "odd 2"]
    assert [e.name for e in settled.entries()].count("shelf 0") == 1


def test_a_menu_without_leftovers_is_left_alone_and_no_model_is_asked():
    top = shelf(
        0, "Top", shelf(1, "Storage", *things(shelf=5)), shelf(2, "Kitchen", *things(pan=5))
    )

    def never(*_):
        raise AssertionError("asked")

    assert Settler(never, LastWord(), embed).settle(top) is top


def test_what_is_left_under_other_keeps_its_own_menus():
    inside = [
        shelf(f"o{g}", f"Kind{g}", *(entry(f"kind{g} {n}") for n in range(20))) for g in range(5)
    ]
    top = shelf(
        "t",
        "Top",
        shelf("a", "Pots", *(entry(f"pot {n}") for n in range(4))),
        shelf("b", "Pans", *(entry(f"pan {n}") for n in range(4))),
        shelf("menu:other", "Other", *inside),
    )

    class Agrees:
        def misfits(self, titles, members, above=()):
            return set()

    first = json.dumps({"places": [{"thing": 1, "place": 1}]})
    settled = Settler(lambda *_: first, Agrees(), embed).settle(top)
    assert len(settled.options[-1].options) == 5
    assert Counter(e.id for e in settled.entries()) == Counter(e.id for e in top.entries())


def test_the_same_headings_are_never_tested_twice():
    tested = []

    class Watched(Follower):
        def follow(self, titles, entries, above=()):
            tested.append((tuple(titles), frozenset(entry.id for entry in entries)))
            return super().follow(titles, entries, above)

    filer = Watched()
    mender = Mender(suggest(new=["Pest Control"]), filer, Honest())
    entries = things(mop=25, shelf=25, pan=25, fly=4)
    menu = Fitter(embed, KindTitler(), filer=filer, mender=mender).fit(entries)
    assert "Pest Control" in [
        option.title for option in menu.options if isinstance(option, Category)
    ]
    assert len(tested) == len(set(tested))
