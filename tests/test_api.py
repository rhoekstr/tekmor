"""The public API, with toy models: no network, no downloads."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pytest

import tekmor
from tekmor.menu import rule_breaks

KINDS = {
    "hammer": "tool for nails",
    "tulip": "flower for spring",
    "violin": "instrument with strings",
    "kettle": "pot for boiling water",
    "scarf": "wool for cold necks",
}


def encode(texts):
    """Counts letter triples, so that texts sharing words are close."""
    rows = np.zeros((len(texts), 256), dtype=np.float32)
    for row, text in enumerate(texts):
        text = f"  {text.lower()}  "
        for n in range(len(text) - 2):
            rows[
                row, sum(ord(c) * k for c, k in zip(text[n : n + 3], (1, 7, 31), strict=True)) % 256
            ] += 1
    return rows


def embedder(name="toy"):
    return tekmor.RememberingEmbedder(name, encode)


def items(count=60):
    kinds = list(KINDS.items())
    return [
        {"id": f"i{n}", "name": f"{kinds[n % 5][0]} {n}", "text": kinds[n % 5][1]}
        for n in range(count)
    ]


@pytest.fixture
def menu():
    return tekmor.fit(items(), embedder=embedder())


def shape(category):
    return [(c.id, c.title) for c in category.categories()]


class Broken:
    name = "broken"

    def complete(self, system, user, schema=None):
        raise tekmor.ModelError("offline")


def test_a_menu_without_a_language_model_keeps_every_rule(menu):
    assert len(list(menu.top.categories())) > 1
    entries = [tekmor.Entry(i["id"], i["name"], i["text"], (i["id"],)) for i in items()]
    assert rule_breaks(menu.top, entries).total() == 0


def test_place_and_search_put_the_right_things_first(menu):
    start = menu.place(tekmor.context(now="violin", history=""))
    assert start.menu.options[0].name.startswith("violin")
    assert start.source == "embeddings"
    assert start.menu.options[-1].options == menu.top.options
    assert [entry.name.split()[0] for entry in menu.search("violin", limit=3)] == ["violin"] * 3
    assert menu.search("  ") == ()
    assert len(menu.place("").menu.options) > 1


def test_add_files_an_item_and_changes_no_category(menu):
    before = shape(menu.top)
    filed = menu.add([{"id": "new", "name": "violin 99", "text": "instrument with strings"}])
    assert shape(menu.top) == before
    assert filed[0].path == menu.path("new")
    neighbors = [c for c in menu.top.categories() if any(o.id == "new" for o in c.options)]
    assert any("violin" in option.name for option in neighbors[0].options if option.id != "new")
    assert menu.search("violin 99", limit=1)[0].id == "new"
    assert menu.health().added == 1


def test_an_item_unlike_all_others_is_filed_and_reported_weak(menu):
    (filed,) = menu.add([{"id": "odd", "name": "zzzqqq", "text": "xxjjqq wwkkzz"}])
    assert filed.fit == "weak"
    assert menu.health().weak == ("odd",)
    assert "odd" in {entry.id for entry in menu.top.entries()}


def test_a_new_variant_joins_the_entry_it_belongs_to(menu):
    before = len(list(menu.top.entries()))
    (filed,) = menu.add([{"id": "i0-blue", "text": "a blue one", "variant_of": "i0"}])
    assert filed.path == menu.path("i0") == menu.path("i0-blue")
    assert len(list(menu.top.entries())) == before


def test_a_failed_add_changes_nothing(menu):
    before = menu.top
    with pytest.raises(tekmor.CatalogError, match="Already"):
        menu.add([{"id": "fresh", "text": "x"}, {"id": "i0", "text": "again"}])
    assert menu.top is before
    assert menu.add([]) == []


def test_removing_keeps_the_categories_and_reports_thin_ones(menu):
    category = next(c for c in menu.top.categories() if c is not menu.top)
    gone = [entry.id for entry in category.entries()][:-1]
    menu.remove(gone)
    assert category.id in menu.health().thin
    assert menu.health().retrain
    with pytest.raises(tekmor.CatalogError, match="Not in the menu"):
        menu.remove(["i-never-was"])


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [{"id": "a"}],
        [{"id": "", "text": "x"}],
        [{"id": "a", "text": " "}],
        [{"id": 1, "text": "x"}],
        [{"id": "a", "text": None}],
        [{"id": "a", "text": "x", "price": 3}],
        [{"id": "a", "text": "x", "fields": {"year": 1999}}],
        [{"id": "a", "text": "x", "variant_of": 4}],
        [{"id": "menu:1", "text": "x"}],
        [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}],
        ["just text"],
        [None],
    ],
)
def test_bad_items_are_named_before_any_work_is_done(bad):
    with pytest.raises(tekmor.CatalogError):
        tekmor.fit(
            bad, embedder=tekmor.RememberingEmbedder("never", lambda _: pytest.fail("asked"))
        )


@pytest.mark.parametrize("fields", [None, ["maker"], "maker"])
def test_fields_that_are_no_mapping_are_refused(fields):
    row = {"id": "a", "text": "x", "fields": fields}
    with pytest.raises(tekmor.CatalogError, match="fields"):
        tekmor.fit([row], embedder=embedder())


@pytest.mark.parametrize("count", [1, 2, 3, 7])
def test_a_short_catalog_is_a_flat_list(count, tmp_path):
    menu = tekmor.fit(items(count), embedder=embedder())
    assert len(menu.top.options) == count
    assert menu.place("hammer").menu.options
    menu.add([{"id": "one-more", "text": "a hammer"}])
    menu.save(tmp_path / "m.json")
    assert tekmor.Menu.load(tmp_path / "m.json", embedder=embedder()).top == menu.top


def test_retrain_changes_nothing_until_accepted_and_can_be_undone(menu):
    menu.add(
        [{"id": f"w{n}", "name": f"walrus {n}", "text": "large sea animal"} for n in range(30)]
    )
    before = menu.top
    draft = menu.retrain()
    diff = draft.diff()
    assert menu.top is before
    assert diff.added or diff.moved
    draft.accept()
    assert menu.top == draft.top
    assert menu.health().added == 0
    menu.undo()
    assert menu.top == before
    with pytest.raises(tekmor.TekmorError):
        menu.undo()


def test_a_retrain_with_no_news_keeps_every_id(menu):
    draft = menu.retrain()
    assert shape(draft.top) == shape(menu.top)
    assert draft.diff() == tekmor.Diff((), (), (), ())


def test_a_draft_of_an_older_menu_cannot_be_accepted(menu):
    draft = menu.retrain()
    menu.add([{"id": "late", "text": "a hammer"}])
    with pytest.raises(tekmor.TekmorError, match="changed"):
        draft.accept()


def test_ids_stay_unique_over_many_retrains(menu):
    for turn in range(3):
        menu.add(
            [
                {"id": f"{turn}-{n}", "name": f"thing{turn} {n}", "text": "abc"[turn] * 9}
                for n in range(25)
            ]
        )
        menu.retrain().accept()
        ids = [c.id for c in menu.top.categories()]
        assert len(ids) == len(set(ids))


def test_a_model_that_is_down_stops_a_fit_but_not_a_menu_in_use(menu, tmp_path):
    with pytest.raises(tekmor.ModelError):
        tekmor.fit(items(), llm=Broken(), embedder=embedder())
    menu.save(tmp_path / "m.json")
    live = tekmor.Menu.load(tmp_path / "m.json", llm=Broken(), embedder=embedder())
    assert live.place("violin").source == "embeddings"
    assert live.add([{"id": "new", "text": "a violin"}])[0].path


def test_a_model_that_hangs_is_skipped_and_never_piles_up(menu, tmp_path):
    release, asked = threading.Event(), []

    class Hangs:
        name = "hangs"

        def complete(self, system, user, schema=None):
            asked.append(user)
            release.wait(10)
            return ""

    menu.save(tmp_path / "m.json")
    live = tekmor.Menu.load(tmp_path / "m.json", llm=Hangs(), embedder=embedder())
    for _ in range(12):
        assert live.place("violin", seconds=0.01).source == "embeddings"
    release.set()
    assert len(asked) <= 8


def test_reading_from_many_threads_gives_one_answer(menu):
    with ThreadPoolExecutor(8) as pool:
        starts = list(pool.map(lambda _: menu.place("kettle"), range(40)))
    assert all(start == starts[0] for start in starts)


def test_every_public_name_exists():
    assert all(hasattr(tekmor, name) for name in tekmor.__all__)
    assert replace(tekmor.Item("a", "b"), name="c").shown_name == "c"


def test_filing_after_many_changes_matches_a_menu_loaded_fresh(menu, tmp_path):
    menu.add([{"id": "a", "name": "violin a", "text": "instrument with strings"}])
    menu.add([{"id": "a-red", "text": "a red one", "variant_of": "a"}])
    menu.remove(["i1", "i2"])
    menu.save(tmp_path / "m.json")
    fresh = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    more = [{"id": f"z{n}", "text": text} for n, text in enumerate(KINDS.values())]
    assert menu.add(more) == fresh.add(more)
    assert menu.top == fresh.top


def test_removing_the_lead_of_a_group_leaves_its_variants(menu):
    menu.add([{"id": "i0-blue", "name": "hammer blue", "text": "blue", "variant_of": "i0"}])
    menu.remove(["i0"])
    assert menu.path("i0-blue")
    assert "hammer blue" in {entry.name for entry in menu.top.entries()}


def test_health_names_the_items_that_nothing_explains():
    class Unsure(Broken):
        def complete(self, system, user, schema=None):
            if "leave you unsure" in system:
                return json.dumps({"unclear": [1, 2]})
            if "how to describe" in system:
                levels = [{"name": "Area", "question": "?", "closed": True, "values": ["A"]}]
                return json.dumps({"levels": levels})
            raise tekmor.RefusalError("no")

    rows = [
        {"id": "a", "text": "Seal"},
        {"id": "b", "text": "Seal", "fields": {"category": "Office"}},
    ]
    rows += [{"id": f"c{n}", "text": f"Hammer {n}"} for n in range(4)]
    menu = tekmor.fit(rows, llm=Unsure(), embedder=embedder())
    assert menu.health().unclear == ("a",)


def test_unknown_items_are_named_and_a_menu_is_never_emptied(menu):
    for ask in (menu.path, menu.beside):
        with pytest.raises(tekmor.CatalogError, match="nobody"):
            ask("nobody")
    before = menu.top
    with pytest.raises(tekmor.CatalogError, match="at least one"):
        menu.remove([item.id for item in menu.items])
    assert menu.top is before


def test_an_update_moves_nothing_and_says_what_no_longer_fits(menu):
    before = menu.path("i0")
    assert menu.update([{"id": "i0", "name": "violin 100", "text": "instrument with strings"}])
    assert menu.path("i0") == before
    assert menu.health().weak == ("i0",)
    assert menu.search("violin 100", limit=1)[0].id == "i0"
    with pytest.raises(tekmor.CatalogError, match="variant_of"):
        menu.update([{"id": "i1", "text": "x", "variant_of": "i0"}])


def test_undo_is_gone_once_the_menu_has_changed_again(menu):
    menu.retrain().accept()
    menu.add([{"id": "late", "text": "a hammer"}])
    with pytest.raises(tekmor.TekmorError, match="no earlier"):
        menu.undo()
    assert menu.path("late")


def test_a_category_that_has_grown_too_long_is_reported(menu):
    assert menu.health().crowded == ()
    menu.add(
        [
            {"id": f"n{n}", "name": f"violin {n}", "text": "instrument with strings"}
            for n in range(200)
        ]
    )
    health = menu.health()
    assert health.crowded
    assert health.retrain


def test_a_planner_alone_is_never_asked():
    class Never:
        name = "never"

        def complete(self, system, user, schema=None):
            pytest.fail("asked")

    tekmor.fit(items(), planner=Never(), embedder=embedder()).retrain()


def test_a_start_says_where_a_thing_stands_in_the_main_menu(menu):
    start = menu.place("violin 2")
    shown = [option for option in start.menu.options if isinstance(option, tekmor.Entry)]
    assert shown
    assert all(start.paths[entry.id] == menu.path(entry.id) for entry in shown)


def test_changes_from_several_threads_are_all_kept(menu):
    before = len(menu.items)

    def change(n):
        menu.add([{"id": f"new{n}", "text": f"whales extra {n}"}])
        menu.record(tekmor.Visit((), f"new{n}", f"extra {n}"))
        return menu.search("whales")

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(change, range(40)))
    assert len(menu.items) == before + 40
    assert len(menu.visits) == 40
    assert {f"new{n}" for n in range(40)} <= {entry.id for entry in menu.top.entries()}


def test_a_change_that_changes_nothing_keeps_the_way_back(menu):
    menu.retrain().accept()
    menu.add([])
    menu.remove([])
    menu.update([menu.items[0]])
    menu.undo()
