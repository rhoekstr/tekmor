import pytest
from hypothesis import given
from hypothesis import strategies as st

from tekmor import EffortModel
from tekmor.items import Entry, Item, group_variants
from tekmor.menu import Category
from tekmor_bench.rules import rule_breaks
from toys import entry


@pytest.mark.parametrize(("open_cost", "size"), [(9, 8), (18, 12), (28, 16), (40, 20)])
def test_best_size_matches_the_table_in_the_prd(open_cost, size):
    assert round(EffortModel(open_cost=open_cost).best_size()) == size


@given(st.floats(0.5, 200), st.floats(0.5, 200))
def test_dearer_openings_never_call_for_smaller_menus(a, b):
    low, high = sorted((a, b))
    assert EffortModel(open_cost=low).best_size() <= EffortModel(open_cost=high).best_size() + 1e-6


def test_variants_become_one_entry_named_after_their_base():
    items = [
        Item("a1", "x", "Age (Group 1)", variant_of="a"),
        Item("a", "x", "Age"),
        Item("b", "y", "Rent"),
    ]
    first, second = group_variants(items)
    assert (first.id, first.name, set(first.item_ids)) == ("a", "Age", {"a", "a1"})
    assert second.item_ids == ("b",)


def test_variants_without_a_base_keep_the_first_name():
    assert group_variants([Item("a1", "x", "One", variant_of="a")])[0].name == "One"


def test_repeated_item_ids_are_refused():
    with pytest.raises(ValueError, match="share the id"):
        group_variants([Item("a", "x"), Item("a", "y")])


def test_every_kind_of_rule_break_is_seen():
    catalog = [entry(k) for k in "abcd"]
    small = Category("s", "Small", (entry("a"), Entry("b", "Renamed", "b", ("b",))))
    found = rule_breaks(Category("top", "Top", (small, entry("a"), entry("z"))), catalog)
    assert found.lost == ("c", "d")
    assert found.invented == ("z",)
    assert found.renamed == ("b",)
    assert found.repeated == ("a",)
    assert found.small_categories == ("s",)


def test_a_short_flat_list_breaks_no_rule():
    assert rule_breaks(Category("top", "Top", (entry("a"),)), [entry("a")]).total() == 0
