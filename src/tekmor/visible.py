"""The menu as one person may see it, made as if everything else were not in the catalog."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Set
from dataclasses import replace

import numpy as np

from tekmor.branches import refill, tidied
from tekmor.catalog import group
from tekmor.engine import Engine
from tekmor.items import Entry, Item
from tekmor.menu import Category
from tekmor.saved import State

CanSee = Iterable[str] | Callable[[str], bool]
"""The IDs of the items someone may see, or a function that says so for one ID."""


def checked_sight(can_see: CanSee) -> Callable[[str], bool]:
    """One question for each item. Anything but a clear yes or no is an error, never a yes."""
    if callable(can_see):
        ask = can_see

        def asked(item_id: str) -> bool:
            answer = ask(item_id)
            # An async function that nobody awaited gives an object, which would pass for a yes.
            if not isinstance(answer, bool | np.bool_):
                raise TypeError(f"can_see must answer True or False, not {type(answer).__name__}.")
            return bool(answer)

        return asked
    # Of a mapping only the keys would count, so {"a": False} would pass for a yes.
    if isinstance(can_see, str | Mapping) or not isinstance(can_see, Iterable):
        raise TypeError("can_see must be the IDs of items, or a function that takes one ID.")
    return frozenset(can_see).__contains__


def visible_state(state: State, seen: Set[str]) -> State:
    """The same menu with only these items. No category is new, and none is empty or holds one thing."""
    items = tuple(item for item in state.items if item.id in seen)
    changed, renamed = _changed(state, items)
    left = {item.variant_of or item.id for item in items}
    gone = {entry.id for entry in state.top.distinct()} - left
    described = state.described
    if described is not None:
        described = described.only(left - renamed)
    top = tidied(refill(state.top, changed, {}, gone))
    return replace(state, items=items, top=top, described=described)


def _changed(state: State, items: tuple[Item, ...]) -> tuple[dict[str, Entry], set[str]]:
    """Entries that lost some of their variants, and those that lost the one they are named after.

    The latter get the name and text of the first variant that is left, and no description, because
    that is about the hidden one.
    """
    whole = {entry.id: entry for entry in group(state.items)}
    placed = {entry.id: entry for entry in state.top.distinct()}
    changed: dict[str, Entry] = {}
    renamed: set[str] = set()
    for entry in group(items):
        before = whole[entry.id]
        if entry.item_ids == before.item_ids:
            continue
        if replace(entry, item_ids=before.item_ids) == before:
            changed[entry.id] = replace(placed[entry.id], item_ids=entry.item_ids)
        else:
            changed[entry.id] = entry
            renamed.add(entry.id)
    return changed, renamed


class VisibleEngine(Engine):
    """An engine for part of a menu, whose other ways of looking are thinned out as well."""

    @classmethod
    def of(cls, whole: Engine, sees: Callable[[str], bool]) -> Engine:
        """What is left of a menu for someone. The same engine when nothing is hidden from them."""
        seen = {item.id for item in whole.state.items if sees(item.id)}
        if len(seen) == len(whole.state.items):
            return whole
        state = visible_state(whole.state, seen)
        return cls(
            state,
            whole._embedder,
            whole._llm,
            whole._search,
            whole._memory,
            language=whole._language,
        )

    def _with_ways(self) -> Category:
        main = self.state.top
        ways = super()._with_ways().options[len(main.options) :]
        thin = [tidied(way) for way in ways if isinstance(way, Category)]
        # With one line left a way sorts nothing, and what it holds is in the main menu too.
        kept = (way for way in thin if len(way.options) > 1)
        return replace(main, options=(*main.options, *kept))
