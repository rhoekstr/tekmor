"""Descriptions are paid for once: what is kept, what is written again, and when."""

import pytest

import tekmor
from tekmor.items import Entry
from tekmor.menu import Category
from toys import books, embedder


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
