"""Results say what type of thing they are, and what sets them apart when that is not enough."""

import pickle

import pytest

import tekmor

STATES = ("Ohio", "Texas", "Maine", "Utah", "Iowa", "Idaho", "Nevada", "Oregon", "Kansas")
HOME, WORK = "Home state", "Work state"


def places(field="kind"):
    """Every state twice, and a few things that begin with the same letters."""
    rows = [
        {"id": f"{kind[0]}-{name}", "name": name, "text": f"{kind} {name}", "fields": {field: kind}}
        for kind in (HOME, WORK)
        for name in STATES
    ]
    more = {"Ohio City": "Area", "Data center": "Job", "Data analyst": "Job", "Manager": "Job"}
    return rows + [
        {"id": name, "name": name, "text": "x", "fields": {field: kind}}
        for name, kind in more.items()
    ]


def made(items=None, **settings):
    settings = {"embedder": tekmor.words_embedder(), "type_field": "kind"} | settings
    return tekmor.fit(items or places(), **settings)


@pytest.fixture(scope="module")
def menu():
    return made()


def types(entries):
    return [(entry.label, entry.type) for entry in entries]


def test_every_answer_says_what_type_a_thing_is(menu):
    ohios = {("Ohio", HOME), ("Ohio", WORK)}
    assert set(types(menu.screen("ohio").results)) >= ohios
    assert set(types(menu.search("ohio", 3))) >= ohios
    assert all(entry.type for entry in menu.top.entries())
    assert all(entry.type for group in menu.beside("H-Ohio") for entry in group.options)
    start = menu.place("ohio").menu
    assert ohios <= set(types(o for o in start.options if isinstance(o, tekmor.Entry)))
    category = next(c for c in menu.top.categories() if any(menu.open(c.id).items))
    assert all(entry.type for entry in menu.open(category.id).items)


def test_the_type_can_be_searched_for(menu):
    assert types(menu.screen("home state ohio").results)[0] == ("Ohio", HOME)
    assert types(menu.screen("work state ohio").results)[0] == ("Ohio", WORK)


def test_without_a_type_another_field_tells_them_apart():
    ohios = [e for e in made(type_field=None).search("ohio", 3) if e.name == "Ohio"]
    assert {(e.type, e.detail) for e in ohios} == {("", HOME), ("", WORK)}


def test_two_with_the_same_name_and_type_get_a_detail_or_are_listed():
    twins = [
        {"id": "t1", "name": "Texas", "text": "x", "fields": {"kind": "State", "use": "Left"}},
        {"id": "t2", "name": "Texas", "text": "x", "fields": {"kind": "State", "use": "Moved to"}},
        {"id": "u1", "name": "Utah", "text": "x", "fields": {"kind": "State"}},
        {"id": "u2", "name": "Utah", "text": "x", "fields": {"kind": "State"}},
    ]
    menu = made(twins)
    assert {e.id: e.detail for e in menu.search("texas", 2)} == {"t1": "Left", "t2": "Moved to"}
    assert menu.health().same_name == ("u1", "u2")
    menu.update([twins[2] | {"fields": {"kind": "State", "use": "Left"}}])
    assert menu.health().same_name == ()


def test_a_view_never_says_what_is_hidden(menu):
    twins = made(places("use"), type_field=None)
    assert twins.search("ohio", 1)[0].detail
    # With one left there is nothing to tell apart, and saying so would give the other away.
    mine = twins.seen_by({"H-Ohio", "H-Texas", "H-Maine"})
    assert all(entry.detail == "" for entry in mine.top.entries())
    seen = menu.seen_by(lambda key: key.startswith("H-"))
    assert {entry.type for entry in seen.top.entries()} == {HOME}


def test_results_that_only_fill_the_screen_are_marked(menu):
    screen = menu.screen("data")
    assert {"Data center", "Data analyst"}.isdisjoint(screen.guesses)
    assert len(screen.results) == 3
    assert screen.guesses == (screen.results[2].id,)
    nothing = menu.screen("xylophone")
    assert nothing.guesses == tuple(entry.id for entry in nothing.results)


def test_half_a_word_counts_while_someone_is_typing(menu):
    assert not menu.screen("oh").matched
    screen = menu.screen("oh", typing=True)
    assert screen.matched
    assert [entry.name for entry in screen.results] == ["Ohio", "Ohio", "Ohio City"]
    assert menu.search("man", 1, typing=True)[0].name == "Manager"
    assert menu.search("data an", 1, typing=True)[0].name == "Data analyst"
    assert types(menu.search("work state oh", 1, typing=True)) == [("Ohio", WORK)]


@pytest.mark.parametrize("text", ["ohio", "home state ", "the", "zz", "'", "", "men's"])
def test_typing_changes_nothing_where_no_word_is_cut_short(menu, text):
    done, typing = menu.screen(text), menu.screen(text, typing=True)
    assert typing.matched == done.matched
    assert {e.id for e in typing.results[:2]} == {e.id for e in done.results[:2]}


def test_a_whole_word_ranks_as_in_any_search_while_someone_goes_on():
    words = ["drop", "drop cloth", "dropper", "a drop of ink", "raindrop", "ink"]
    menu = made([{"id": w, "text": w, "fields": {"kind": "x"}} for w in words])
    for text in ("drops", "ink drop"):  # "drops" is in no text, and is "drop" all the same
        assert menu.search(text, 2, typing=True) == menu.search(text, 2)


def test_a_whole_name_comes_first_also_when_the_search_is_finished():
    """Word matching alone would put the city first, because its text says Ohio more often."""
    rows = [
        {"id": "state", "name": "Ohio", "text": "The state you lived in for most of the year"},
        {"id": "city", "name": "Ohio City", "text": "Ohio City, Ohio"},
        {"id": "fair", "name": "State Fair", "text": "Ohio fair, in Ohio"},
    ]
    menu = made(rows, type_field=None)
    for typing in (False, True):
        for text in ("Ohio", "ohio ", "OHIO"):
            assert menu.search(text, 1, typing=typing)[0].id == "state"
            assert menu.screen(text, typing=typing).results[0].id == "state"
    assert menu.search("ohio city", 1)[0].id == "city"


def test_typing_goes_by_what_is_already_complete():
    asked = []

    def embed(texts):
        asked.extend(texts)
        return [[1.0, float(len(text))] for text in texts]

    menu = made(embedder=tekmor.OwnEmbedder("own", embed))
    menu.screen("")
    asked.clear()
    menu.screen("home oh", typing=True)
    menu.screen("oh", typing=True)
    assert asked == ["home "]


def test_a_long_list_comes_in_groups_by_type(menu):
    layout = tekmor.Layout(results=8, close=0, group_from=6)
    screen = menu.screen("ohio", layout)
    assert screen.groups[0].entries[0] == screen.results[0]
    shown = [entry for group in screen.groups for entry in group.entries]
    assert sorted(e.id for e in shown) == sorted(e.id for e in screen.results)
    assert all(entry.type == group.title for group in screen.groups for entry in group.entries)
    assert len({group.title for group in screen.groups}) == len(screen.groups)
    assert menu.screen("ohio", tekmor.Layout(group_from=6)).groups == ()
    assert menu.screen("ohio").groups == ()
    assert tekmor.by_type(screen.results) == screen.groups


def test_a_layout_with_impossible_groups_is_refused():
    with pytest.raises(ValueError, match="group_from"):
        tekmor.Layout(group_from=0)


def test_a_field_that_nothing_has_is_refused():
    with pytest.raises(tekmor.CatalogError, match="'sort'"):
        made(type_field="sort")


def test_types_are_saved_and_can_be_given_to_an_older_menu(menu, tmp_path):
    menu.save(tmp_path / "m.json")
    assert tekmor.Menu.load(tmp_path / "m.json").search("ohio", 1)[0].type == HOME
    made(type_field=None).save(tmp_path / "old.json")
    # What uses nothing new is saved as before, so an app that has not updated yet can read it.
    assert '"format": 1' in (tmp_path / "old.json").read_text()
    assert tekmor.Menu.load(tmp_path / "old.json").search("ohio", 1)[0].type == ""
    loaded = tekmor.Menu.load(tmp_path / "old.json", type_field="kind")
    assert loaded.search("ohio", 1)[0].type == HOME
    loaded.retrain().accept()
    assert loaded.search("ohio", 1)[0].type == HOME


def test_an_entry_can_be_copied_with_its_type_and_detail():
    entry = made(places("use"), type_field="use").search("ohio", 1)[0]
    assert pickle.loads(pickle.dumps(entry)) == entry
    twin = made(type_field=None).search("ohio", 1)[0]
    assert pickle.loads(pickle.dumps(twin)).detail == twin.detail != ""
