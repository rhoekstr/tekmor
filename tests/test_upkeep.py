"""Descriptions are paid for once: what is kept, what is written again, and when."""

import json

import pytest

import tekmor
from tekmor.describe import Describer
from tekmor.described import Described, Description
from tekmor.items import Entry
from tekmor.lookalikes import Neighborhood
from tekmor.menu import Category
from toys import books, embed, embedder, entry


class Writer:
    """Describes everything the same way, and notes which prompts it was sent."""

    name = "writer"

    def __init__(self):
        self.asked = []

    def complete(self, system, user, schema=None):
        self.asked.append((system, user))
        if system == Describer.GUIDE:
            level = {"name": "Area", "question": "?", "closed": True, "values": ["A"]}
            return json.dumps({"levels": [level]})
        if system in (Describer.DESCRIBE, Describer.PLAIN, Describer.APART):
            rows = [
                {"thing": n, "levels": ["A"], "also": [], "text": self.say(system, line)}
                for n, line in enumerate(user.split("Things:\n")[1].splitlines(), 1)
            ]
            return json.dumps({"things": rows})
        raise tekmor.RefusalError("no")

    def say(self, system, line):
        """Always the same about the same line, so that threads cannot change a test."""
        if system == Describer.APART:
            return "unlike " + str(sum(map(ord, line.split("Lookalikes: ")[1])))
        return "plain"

    def about_items(self):
        kinds = (Describer.DESCRIBE, Describer.PLAIN, Describer.APART, Describer.NEARBY)
        return [(system, user) for system, user in self.asked if system in kinds]


@pytest.fixture
def writer():
    return Writer()


@pytest.fixture
def menu(writer):
    made = tekmor.fit(books(), llm=writer, embedder=embedder())
    writer.asked.clear()
    return made


def crowd(menu, count=6):
    """Newcomers that are closer to book 0 than anything was before."""
    menu.add([{"id": f"n{n}", "text": "whales book0 book0"} for n in range(count)])


def test_an_update_describes_only_what_changed(menu, writer):
    homes = {f"b{n}": menu.path(f"b{n}") for n in range(60)}
    assert menu.update(books()) == ()
    assert writer.asked == []
    changed = [{**books()[3], "text": "roses book3"}, books()[4]]
    assert menu.update(changed) == ("b3",)
    assert all("book3" in user and "book4:" not in user for _, user in writer.about_items())
    assert menu.search("roses book3")[0].id == "b3"
    assert {key: menu.path(key) for key in homes} == homes
    with pytest.raises(tekmor.CatalogError, match="Not in the menu"):
        menu.update([{"id": "new", "text": "new"}])


def test_adding_describes_the_new_item_and_leaves_the_others_alone(menu, writer):
    before = dict(menu._state.described.by_id)
    crowd(menu, 1)
    assert writer.about_items()
    after = menu._state.described.by_id
    assert {key: after[key] for key in before} == before
    assert after["n0"].lookalikes


def test_a_retrain_keeps_every_description_unless_told_otherwise(menu, writer):
    crowd(menu)
    writer.asked.clear()
    assert "b0" in menu.health().moved
    draft = menu.retrain()
    assert writer.about_items() == []
    assert draft.diff().described == ()
    draft.accept()
    assert "b0" in menu.health().moved


def test_a_refresh_rewrites_one_sentence_for_the_items_that_moved_and_no_others(menu, writer):
    crowd(menu)
    moved = menu.health().moved
    before = dict(menu._state.described.by_id)
    assert 0 < len(moved) < 60
    writer.asked.clear()
    draft = menu.retrain(refresh_lookalikes=True)
    assert {system for system, _ in writer.about_items()} == {Describer.APART}
    assert draft.diff().described == moved
    assert menu._state.described.by_id == before
    draft.accept()
    after = menu._state.described.by_id
    assert after["b0"].sentences[0] == before["b0"].sentences[0]
    assert after["b0"].sentences[1] != before["b0"].sentences[1]
    assert after["b0"].levels == before["b0"].levels
    assert "b0" not in menu.health().moved


def test_what_the_model_will_not_rewrite_keeps_its_sentence_and_stays_listed(menu, writer):
    crowd(menu)
    moved = menu.health().moved
    before = dict(menu._state.described.by_id)

    def refuse(system, user, schema=None):
        raise tekmor.RefusalError("no")

    writer.complete = refuse
    menu.retrain(refresh_lookalikes=True).accept()
    assert menu._state.described.by_id == before
    assert menu.health().moved == moved


def test_a_refresh_without_a_model_says_so():
    menu = tekmor.fit(books(), embedder=embedder())
    assert menu.health().moved == ()
    with pytest.raises(tekmor.TekmorError, match="needs a language model"):
        menu.retrain(refresh_lookalikes=True)


def test_lookalikes_survive_saving(menu, tmp_path):
    path = tmp_path / "m.json"
    menu.save(path)
    again = tekmor.Menu.load(path, embedder=embedder())
    assert again._state.described == menu._state.described


def test_one_new_lookalike_is_not_enough():
    """The last word of each name decides which things are close."""
    old = [entry(f"mop{n}", "mop") for n in range(6)]
    ids = [e.id for e in old]
    levels = Described((), {key: Description(()) for key in ids})
    noted = Neighborhood(old, embed).remember(levels, ids)
    assert all(len(d.lookalikes) == 5 and k not in d.lookalikes for k, d in noted.by_id.items())

    def moved(newcomers):
        # IDs that sort first win a tie, so each newcomer takes one place among the five.
        more = [entry(f"a{n}", "mop") for n in range(newcomers)]
        return Neighborhood([*old, *more], embed).moved(noted)

    assert moved(1) == ()
    assert moved(2) == tuple(ids)


def test_a_retrain_survives_entries_that_could_not_be_described(menu, writer):
    answer = writer.complete

    def offline(system, user, schema=None):
        if system == Describer.DESCRIBE:
            raise tekmor.ModelError("offline")
        return answer(system, user, schema)

    writer.complete = offline
    crowd(menu, 1)
    assert "n0" in {e.id for e in menu.retrain().top.entries()}


def test_a_retrain_without_the_model_keeps_what_it_said(menu, tmp_path):
    menu.save(tmp_path / "menu.json")
    alone = tekmor.Menu.load(tmp_path / "menu.json", embedder=embedder())
    before = {entry.id: (entry.text, entry.short) for entry in alone.top.entries()}
    alone.retrain().accept()
    assert {entry.id: (entry.text, entry.short) for entry in alone.top.entries()} == before
    alone.save(tmp_path / "again.json")
    assert tekmor.Menu.load(tmp_path / "again.json", embedder=embedder()).top == alone.top


def test_a_variant_of_a_variant_is_found_where_it_is_shown():
    first = Entry("a", "Tea", "Tea", ("a", "b"))
    second = Entry("b", "Green tea", "Green tea", ("c",))
    top = Category("menu:", "Top", (first, second))
    assert [top.by_item()[key] for key in "abc"] == [first, first, second]
