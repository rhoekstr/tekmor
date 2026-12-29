"""More homes, where people who see only the headings open another list first."""

from collections import Counter

import tekmor
from tekmor import EffortModel
from tekmor.menu import Category
from toys import embedder


def kinds(size=120):
    return [tekmor.Item(str(n), f"kind{n % 6} thing{n}") for n in range(size)]


def test_second_homes_come_only_from_a_model():
    # Menus are cheap to open here, so there are many, and closeness would repeat things.
    menu = tekmor.fit(kinds(), embedder=embedder(), effort=EffortModel(open_cost=1))
    assert any(isinstance(option, Category) for option in menu.top.options)
    assert set(Counter(e.id for e in menu.top.entries()).values()) == {1}
