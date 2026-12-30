"""The file a menu is kept in: the same each time, checked when it is opened, and what is in a visit."""

import json
import os
import stat

import pytest

import tekmor
from tekmor.visits import Visit
from toys import embedder, goods


@pytest.fixture
def library():
    return tekmor.fit(goods(), embedder=embedder())


@pytest.fixture
def path(tmp_path):
    return tmp_path / "m.json"


def load(path):
    return tekmor.Menu.load(path, embedder=embedder())


def edit(path, change):
    """Change what is in a saved file by hand."""
    body = json.loads(path.read_text(encoding="utf-8"))
    change(body)
    path.write_text(json.dumps(body))


def test_a_saved_menu_comes_back_the_same(library, tmp_path):
    library.add([{"id": "odd", "name": "zzzqqq", "text": "xxjjqq"}])
    library.record(Visit(("menu:1", "i0"), "i0"))
    library.save(tmp_path / "a.json")
    again = load(tmp_path / "a.json")
    assert again.top == library.top
    assert again.health() == library.health()
    assert again.visits == library.visits
    again.save(tmp_path / "b.json")
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    assert again.place("thing 5") == library.place("thing 5")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json", "b.json"]


def test_saving_keeps_the_order_that_questions_to_a_model_are_written_in(library, path):
    library.save(path)
    before, after = library, load(path)
    assert [list(item.fields) for item in after.items] == [list(i.fields) for i in before.items]
    assert list(after.items[0].fields) == ["maker", "color", "serial", "hint"]


def test_a_saved_file_is_easy_to_read(library, path):
    library.save(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith('  {"id": "i') for line in lines) == len(goods())
    assert len(lines) < 3 * len(goods())


def test_the_same_items_give_the_same_file(tmp_path):
    for name in ("a.json", "b.json"):
        tekmor.fit(goods(), embedder=embedder()).save(tmp_path / name)
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()


def test_a_menu_made_with_an_embedder_we_do_not_know_asks_for_it(library, path):
    library.save(path)
    with pytest.raises(tekmor.SavedMenuError, match="Pass that embedder"):
        tekmor.Menu.load(path)


@pytest.mark.parametrize("text", ["", "{", "[]", "{}", "\x00"])
def test_a_file_that_is_no_menu_is_refused(path, text):
    path.write_text(text, encoding="utf-8")
    with pytest.raises(tekmor.SavedMenuError):
        load(path)


@pytest.mark.parametrize(
    "changes",
    [
        {"format": 99},
        {"items": []},
        {"menu": {"id": "menu:", "title": "Top", "options": ["i0"]}},
        {"menu": {"id": "menu:", "title": "Top", "options": ["nobody"]}},
        {"effort": {"wrong": 1}},
        {"tuning": {"split": 2}},
        {"tuning": {"wrong": 1}},
        {"embedder": "another"},
    ],
)
def test_a_damaged_or_foreign_file_is_refused(library, path, changes):
    library.save(path)
    edit(path, lambda body: body.update(changes))
    with pytest.raises(tekmor.SavedMenuError):
        load(path)


def with_way(**changes):
    return lambda body: body["ways"][0].update(changes)


def same_id_twice(body):
    one, two = [o for o in body["menu"]["options"] if isinstance(o, dict)][:2]
    two["id"] = one["id"]


@pytest.mark.parametrize(
    "damage",
    [
        with_way(share="most"),
        with_way(headings=[1, 2]),
        with_way(judged=None),
        lambda body: body.pop("ways"),
        lambda body: body.pop("learned"),
        lambda body: body["effort"].update(open_cost="x"),
        lambda body: body.update(generation="x"),
        lambda body: body["items"][0].update(fields={"maker": 3}),
        lambda body: body["items"][0].update(text=3),
        same_id_twice,
    ],
)
def test_values_of_the_wrong_kind_are_refused_at_once(library, path, damage):
    library.save(path)
    edit(path, damage)
    with pytest.raises(tekmor.SavedMenuError, match="damaged"):
        load(path)


@pytest.mark.parametrize("odd", [{"chosen": [1]}, {"context": 5}, {"found": 7}, {"chosen": None}])
def test_an_odd_visit_does_not_cost_the_whole_menu(library, path, odd):
    library.record(Visit((), "i1", "x"))
    library.save(path)
    visit = {"chosen": [], "found": "i1", "context": "x"} | odd
    edit(path, lambda body: body["visits"].append(visit))
    assert load(path).visits == (Visit((), "i1", "x"),)


@pytest.mark.parametrize("path", [("menu:1", None), (1,), "menu:1"])
def test_a_visit_of_the_wrong_kind_is_refused_when_it_is_made(path):
    with pytest.raises(TypeError, match="visit"):
        Visit(path, "i1")


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permissions")
def test_saving_again_keeps_the_permissions_and_the_link(library, tmp_path):
    real, link = tmp_path / "real.json", tmp_path / "link.json"
    library.save(real)
    real.chmod(0o640)
    link.symlink_to(real)
    library.save(link)
    assert link.is_symlink()
    assert stat.S_IMODE(real.stat().st_mode) == 0o640
    library.save(tmp_path / ("n" * 250 + ".json"))  # As long as a name may be.


def test_a_menu_opened_by_words_alone_still_belongs_to_its_embedder(library, path):
    library.save(path)
    borrowed = tekmor.Menu.load(path, embedder=tekmor.words_embedder())
    borrowed.record(Visit((), "i0", "a thing"))
    borrowed.save(path)
    assert len(load(path).visits) == 1


def test_a_file_that_an_editor_marked_still_opens(library, path):
    library.save(path)
    path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert load(path).top == library.top
