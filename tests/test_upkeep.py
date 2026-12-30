"""Descriptions are paid for once: what is kept, what is written again, and when."""

import threading
import time

import pytest

import tekmor
from pretend import Pretend
from tekmor.items import Entry
from tekmor.menu import Category
from toys import books, embedder, goods


def test_a_refresh_without_a_model_says_so():
    menu = tekmor.fit(books(), embedder=embedder())
    assert menu.health().moved == ()
    with pytest.raises(tekmor.TekmorError, match="needs a language model"):
        menu.retrain(refresh_lookalikes=True)


def test_a_variant_of_a_variant_is_found_where_it_is_shown():
    first = Entry("a", "Tea", "Tea", ("a", "b"))
    second = Entry("b", "Green tea", "Green tea", ("c",))
    top = Category("menu:", "Top", (first, second))
    assert [top.by_item()[key] for key in "abc"] == [first, first, second]


def test_a_draft_waits_for_a_change_that_is_on_its_way():
    menu = tekmor.fit(goods(), embedder=embedder())
    draft = menu.retrain()
    accepting = threading.Thread(target=draft.accept)
    with menu._changing:
        accepting.start()
        accepting.join(0.05)
        assert accepting.is_alive()
    accepting.join(5)
    assert not accepting.is_alive()


def test_workers_limit_what_an_update_asks_at_once(tmp_path):
    now, most, lock = [0], [0], threading.Lock()

    class Counting:
        name = "counting"

        def complete(self, system, user, schema=None):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.002)
            with lock:
                now[0] -= 1
            raise tekmor.RefusalError("no")

    tekmor.fit(goods(), embedder=embedder(), llm=Pretend()).save(tmp_path / "m.json")
    menu = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder(), llm=Counting())
    menu.add([{"id": f"n{n}", "text": f"new thing {n}"} for n in range(40)], workers=2)
    assert most[0] == 2
    with pytest.raises(ValueError, match="at least one worker"):
        menu.update([], workers=0)
