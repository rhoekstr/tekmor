"""Where a menu opens for a context, with pretend models."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from tekmor.items import Entry
from tekmor.menu import Category
from tekmor.place import Placer
from tekmor.reader import Reader, outline
from tekmor.recommend import Recommender
from tekmor.tuning import Tuning
from toys import embed

KINDS = ("apple", "hammer", "violin", "tulip")


def shop(each=30):
    def branch(n, kind):
        entries = [
            Entry(f"{kind}{i}", f"{kind} model{i}", f"{kind} model{i}", (f"{kind}{i}",))
            for i in range(each)
        ]
        halves = (entries[: each // 2], entries[each // 2 :])
        inside = tuple(
            Category(f"top.{n}.{m}", f"{kind} part{m}", tuple(half))
            for m, half in enumerate(halves, 1)
        )
        return Category(f"top.{n}", kind, inside)

    return Category("top", "Top", tuple(branch(n, kind) for n, kind in enumerate(KINDS, 1)))


def engine(reply=None, tuning=None):
    top = shop()
    reader = None
    if reply is not None:
        reader = Reader(reply if callable(reply) else lambda *_: json.dumps(reply), top)
    return Recommender(top, Placer(top, embed), reader, tuning=tuning)


def says(*guesses, reason="Because."):
    rows = [{"words": w, "weight": n, "branches": list(b)} for w, n, b in guesses]
    return {"guesses": rows, "reason": reason}


def kinds_shown(start):
    first = [option for option in start.menu.options if option.id != "top"]
    return {kind for kind in KINDS if any(option.label.startswith(kind) for option in first)}


def test_without_a_reader_the_closest_things_are_shown_and_the_whole_menu_stays_open():
    start = engine().place("violin")
    assert start.source == "embeddings"
    assert "violin" in kinds_shown(start)
    assert start.menu.options[-1].id == "top"


def test_the_reader_overrules_a_misleading_history():
    context = {"now": "something for a nail", "history": "violin violin violin"}
    start = engine(says(("hammer", 90, [4]))).place(context, seconds=None)
    assert start.source == "llm"
    assert start.reason == "Because."
    assert start.menu.options[0].label.startswith("hammer")


def test_two_meanings_open_both_branches():
    start = engine(says(("tulip", 50, [10]), ("apple", 50, [1]))).place("a bulb", seconds=None)
    assert {"tulip", "apple"} <= kinds_shown(start)


def test_confidence_falls_as_guesses_spread_out():
    trusting = Tuning(trust=1)
    clear = engine(says(("hammer model3", 90, [4])), trusting).place("x", seconds=None)
    spread = engine(says(*((kind, 25, []) for kind in KINDS)), trusting).place("x", seconds=None)
    assert clear.confidence != "low"
    assert spread.confidence == "low"


def test_branches_that_were_not_offered_are_dropped():
    reader = Reader(lambda *_: json.dumps(says(("hammer", 90, [4, 99, 0, -1]))), shop())
    assert reader.read([("now", "x")]).guesses[0].branches == ("top.2",)


def fails(*_):
    raise RuntimeError("The model is down.")


def dawdles(*_):
    time.sleep(0.3)
    return json.dumps(says(("hammer", 90, [4])))


@pytest.mark.parametrize(
    "reply", [fails, dawdles, lambda *_: "not json", {"guesses": [], "reason": ""}]
)
def test_when_the_reader_fails_or_is_slow_closeness_decides(reply):
    start = engine(reply).place("violin", seconds=0.1)
    assert start.source == "embeddings"
    assert start.menu == engine().place("violin").menu


def test_the_reader_is_only_asked_when_it_is_given_time():
    def never(*_):
        raise AssertionError("The model was asked.")

    assert engine(never).place("violin").source == "embeddings"
    assert engine(never).place("violin", seconds=0).source == "embeddings"


@pytest.mark.parametrize("context", ["", {}, {"now": "  "}])
def test_an_empty_context_still_opens_the_menu(context):
    start = engine(says(("hammer", 90, [4]))).place(context)
    assert start.source == "embeddings"
    assert start.menu.options[-1].id == "top"


def test_paths_say_where_each_option_sits():
    start = engine(says(("hammer model3", 90, [5]))).place("hammer model3")
    assert start.paths["hammer3"] == ("hammer", "hammer part1")


def test_the_outline_only_grows_by_whole_levels():
    assert len(outline(shop(), 4)[0]) == 4
    assert len(outline(shop(), 11)[0]) == 4
    assert len(outline(shop(), 12)[0]) == 12


def test_with_no_time_limit_every_caller_waits_for_an_answer():
    def steady(*_):
        time.sleep(0.02)
        return json.dumps(says(("hammer", 90, [4])))

    asked = engine(steady)
    with ThreadPoolExecutor(3 * Recommender.WAITING) as pool:
        starts = pool.map(lambda _: asked.place("violin", seconds=None), range(40))
    assert {start.source for start in starts} == {"llm"}
