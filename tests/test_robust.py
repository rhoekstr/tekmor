"""What an app can get wrong, and what a model or a file can do to it."""

import json
import threading

import numpy as np
import pytest

import tekmor
from tekmor import CatalogError, EffortModel, SavedMenuError, TekmorError, Visit
from tekmor.asking import ask
from tekmor.errors import GarbledReplyError
from tekmor.shapes import TEXT, parts
from tekmor.titles import ExampleTitler
from tekmor.visits import Visit as OneVisit
from tekmor.words import typed, whole
from toys import books, embed, embedder, entry

HALF = "whales \ud83d"


@pytest.fixture
def library():
    return tekmor.fit(books(), embedder=embedder())


# Half characters


def test_half_a_character_goes_and_two_halves_become_one():
    assert whole(HALF) == "whales "
    assert whole("a\ud83d\ude00b") == "a😀b"
    assert whole("é😀") == "é😀"


@pytest.mark.parametrize("part", ["id", "text", "name", "fields"])
def test_an_item_with_half_a_character_is_refused(library, part):
    row = {"id": "x", "text": "sea", part: {"author": HALF} if part == "fields" else HALF}
    with pytest.raises(CatalogError, match="half a character"):
        library.add([row])


def test_half_a_character_in_a_visit_or_a_search_is_harmless(library, tmp_path):
    library.record(Visit((), "b0", HALF))
    library.save(tmp_path / "m.json")
    assert library.search(HALF) == library.search("whales ")
    assert library.screen(HALF).results
    assert library.place({"now": HALF}).menu.options


def test_half_a_character_in_a_reply_is_dropped():
    shape = parts(name=TEXT)
    assert ask(lambda *_: '{"name": "sea \\ud83d"}', "", "", shape) == {"name": "sea "}
    assert ask(lambda *_: '{"name": "\\ud83d\\ude00"}', "", "", shape) == {"name": "😀"}


@pytest.mark.parametrize("reply", ["[" * 100_000, '{"name": ' + "9" * 5000 + "}"])
def test_a_reply_that_python_cannot_read_is_garbled(reply):
    with pytest.raises(GarbledReplyError):
        ask(lambda *_: reply, "", "", parts(name=TEXT))


# Visits


def test_a_visit_that_cannot_be_kept_leaves_no_trace(library, tmp_path):
    with pytest.raises(TypeError, match="Only a Visit"):
        library.record({"found": "b1", "context": "sea"})
    assert library.visits == ()
    assert OneVisit(iter(["a", "b"]), "b1").chosen == ("a", "b")
    library.save(tmp_path / "m.json")


def test_a_visit_is_not_counted_twice_when_the_embedder_was_down():
    down = threading.Event()

    def encode(texts):
        if down.is_set():
            raise ConnectionError("down")
        return embed(texts)

    library = tekmor.fit(books(), embedder=tekmor.RememberingEmbedder("bag", encode))
    down.set()
    with pytest.raises(ConnectionError):
        library.record(Visit((), "b1", "new words"))
    down.clear()
    library.record(Visit((), "b1", "new words"))
    assert len(library.visits) == 1


# What an app passes


def test_an_empty_profile_field_is_left_out(library):
    known = tekmor.context(now="whales", person=None, history=" ")
    assert known == {"now": "whales"}
    assert library.place({"now": "whales", "person": None}) == library.place(known)
    assert library.place(None).menu == library.place("").menu
    assert library.search(None) == ()
    assert library.screen(None) == library.screen("")


@pytest.mark.parametrize("use", ["place", "search", "screen"])
def test_a_number_is_not_what_someone_typed(library, use):
    with pytest.raises(TypeError, match="must be text"):
        getattr(library, use)(35)


def test_an_update_is_seen_when_an_app_edits_its_own_rows():
    rows = books()
    for row in rows:
        row["fields"]["hint"] = "old"
    library = tekmor.fit(rows, embedder=embedder())
    rows[0]["fields"]["hint"] = "new"
    assert library.items[0].fields["hint"] == "old"
    assert library.update(rows) == ("b0",)
    assert library.items[0].fields["hint"] == "new"


def test_limits(library):
    assert library.search("whales", 0) == library.beside("b1", 0) == ()
    for use, text in ((library.search, "whales"), (library.beside, "b1")):
        with pytest.raises(ValueError, match="zero or more"):
            use(text, -1)


def test_a_name_of_only_spaces_is_no_name():
    library = tekmor.fit([*books(), {"id": "x", "text": "sea", "name": "  "}], embedder=embedder())
    assert {e.id: e.label for e in library.top.entries()}["x"] == "sea"


def test_a_variant_of_a_variant_is_refused(library):
    chain = [{"id": "a", "text": "a"}, {"id": "b", "text": "b", "variant_of": "a"}]
    chain.append({"id": "c", "text": "c", "variant_of": "b"})
    with pytest.raises(CatalogError, match="Both must point to the same item"):
        tekmor.fit(chain, embedder=embedder())
    library.add(chain[:2])
    with pytest.raises(CatalogError, match="Both must point to the same item"):
        library.add(chain[2:])


def test_an_update_cannot_move_a_variant(library):
    library.add([{"id": "v", "text": "whales", "variant_of": "b0"}, {"id": "w", "text": "w"}])
    library.add([{"id": "w2", "text": "w", "variant_of": "w"}])
    with pytest.raises(CatalogError, match="variant_of"):
        library.update([{"id": "v", "text": "whales", "variant_of": "w"}])


@pytest.mark.parametrize(
    "costs", [(18, 0, 2), (-1, 1, 2), (18, float("nan"), 2), (float("inf"), 1, 2)]
)
def test_costs_must_make_sense(costs):
    with pytest.raises(ValueError, match="Costs"):
        EffortModel(*costs)


def test_ids_of_a_menu_that_was_undone_are_never_used_again():
    library = tekmor.fit(books(), embedder=embedder())
    library.retrain().accept()
    dropped = library._state.generation
    library.undo()
    assert library._state.generation == dropped
    library.retrain().accept()
    assert library._state.generation == dropped + 1


# Embedders


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_one_text_without_a_vector_spoils_nothing_else(bad):
    class Odd:
        name = "odd"

        def vectors(self, texts):
            rows = embed(texts)
            rows[[n for n, text in enumerate(texts) if "???" in text]] = bad
            return rows

    plain = tekmor.fit(books(), embedder=embedder())
    odd = tekmor.fit([*books(), {"id": "odd", "text": "???"}], embedder=Odd())
    assert odd.search("whales book5")[0].id == plain.search("whales book5")[0].id == "b5"
    assert len(odd.place("whales").menu.options) > 1
    assert "odd" in {e.id for e in odd.top.entries()}


@pytest.mark.parametrize(
    "answer", [lambda t: embed(t)[1:], lambda t: embed(t)[0], lambda t: np.zeros((9999, 4))]
)
def test_an_embedder_that_miscounts_is_named(answer):
    class Wrong:
        name = "wrong"
        vectors = staticmethod(answer)

    with pytest.raises(TekmorError, match="one row for each text"):
        tekmor.fit(books(), embedder=Wrong())


# Models


class Reply:
    name = "one"

    def __init__(self, reply):
        self.reply = reply

    def complete(self, system, user, schema=None):
        if isinstance(self.reply, BaseException):
            raise self.reply
        return json.dumps(self.reply)


def with_model(library, tmp_path, reply):
    library.save(tmp_path / "m.json")
    return tekmor.Menu.load(tmp_path / "m.json", embedder=embedder(), llm=Reply(reply))


def test_a_model_that_tries_to_stop_the_program_cannot_hang_it(library, tmp_path):
    menu = with_model(library, tmp_path, SystemExit())
    for _ in range(10):  # More than may wait at once.
        assert menu.place("whales", seconds=None).source == "embeddings"


@pytest.mark.parametrize("seconds", [1e10, float("inf")])
def test_a_very_long_wait_is_fine(library, tmp_path, seconds):
    guess = {"words": "whales", "weight": 10**400, "branches": [1]}
    menu = with_model(library, tmp_path, {"guesses": [guess], "reason": "sea"})
    start = menu.place("whales", seconds=seconds)
    assert start.source == "llm"
    assert len(start.menu.options) > 1


def test_headings_made_up_for_want_of_a_better_one_differ():
    same = [[entry("a", "!")], [entry("b", "!")], [entry("c", "!")]]
    titles = ExampleTitler().titles(same, ["Group 2", "", ""])
    assert len(set(titles)) == 3


# Damaged files


def break_at(*path, to):
    def edit(body):
        for step in path[:-1]:
            body = body[step]
        body[path[-1]] = to

    return edit


ABOUT = {
    "levels": ["a", "b"],
    "also": [],
    "sentences": [],
    "short": "",
    "nearby": [],
    "unclear": False,
    "lookalikes": [],
}
LEVEL = {"name": "x", "question": "?", "values": [], "closed": False}


@pytest.mark.parametrize(
    "damage",
    [
        break_at("effort", "read_cost", to=0),
        break_at("effort", "open_cost", to=10**400),
        break_at("generation", to="2"),
        break_at("ways", 0, "share", to=10**400),
        break_at("weak", to=[None, "b1"]),
        break_at("menu", "options", 0, "id", to=["a"]),
        break_at("menu", "options", 0, "title", to=None),
        break_at("ways", 0, "source", to="level:7"),
        break_at("ways", 0, "judged", to=float("nan")),
        break_at("ways", 0, "menus", to=[3]),
        break_at("described", "by_id", "b1", "levels", to=["a"]),
        break_at("described", "by_id", "b1", "nearby", to=[None]),
        break_at("described", "by_id", "b1", "short", to=5),
        break_at("described", "levels", 0, "values", to=[None]),
        break_at("described", "levels", 0, "name", to=3),
    ],
)
def test_a_damaged_file_is_refused_at_once(library, tmp_path, damage):
    path = tmp_path / "m.json"
    library.save(path)
    body = json.loads(path.read_text())
    body["described"] = {"levels": [dict(LEVEL), dict(LEVEL)], "by_id": {"b1": dict(ABOUT)}}
    path.write_text(json.dumps(body))
    tekmor.Menu.load(path, embedder=embedder())
    damage(body)
    path.write_text(json.dumps(body))
    with pytest.raises(SavedMenuError):
        tekmor.Menu.load(path, embedder=embedder())


@pytest.mark.parametrize("text", ["[" * 100_000, '{"format": ' + "9" * 5000 + "}"])
def test_a_file_that_python_cannot_read_is_no_menu(tmp_path, text):
    path = tmp_path / "m.json"
    path.write_text(text)
    with pytest.raises(SavedMenuError):
        tekmor.Menu.load(path, embedder=embedder())


def test_typed_text():
    assert typed(None) == ""
    assert typed("a") == "a"
