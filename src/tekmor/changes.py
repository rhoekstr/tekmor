"""Take items in and out of a menu without changing its categories."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from tekmor.branches import homes, places, refill
from tekmor.build import Builder
from tekmor.catalog import check_items, check_variants, entries_of, group
from tekmor.described import Described
from tekmor.engine import Engine
from tekmor.errors import CatalogError
from tekmor.items import Entry, Item
from tekmor.saved import State


@dataclass(frozen=True)
class Filed:
    """Where ``add`` put an item. A weak fit is still filed, so that nobody loses it."""

    item_id: str
    path: tuple[str, ...]
    fit: Literal["strong", "weak"]


class Changes:
    """Works out what a menu is after items come, go or change. The menu it is given stays as it was."""

    def __init__(self, engine: Engine, builder: Builder):
        self._engine = engine
        self._state = engine.state
        self._builder = builder

    def add(self, items: Iterable[Item | Mapping[str, Any]]) -> tuple[State, list[Filed]]:
        state = self._state
        new = check_items(items)
        known = {item.id for item in state.items}
        if again := [item.id for item in new if item.id in known]:
            raise CatalogError(f"Already in the menu: {_some(again)}.")
        check_variants((*state.items, *new))
        # Only entries that gain an item are looked at, so that adding stays quick in a large catalog.
        keys = {item.variant_of or item.id for item in new}
        joined = tuple(i for i in state.items if (i.variant_of or i.id) in keys)
        touched = (*joined, *new)
        there = {entry.id for entry in state.top.entries()}
        fresh = [entry for entry in group(touched) if entry.id not in there]
        described = self._describe([*fresh, *_renamed(joined, touched)])
        entries = entries_of(touched, described)
        suits, weak = self._engine.file([entries[entry.id] for entry in fresh])
        after = replace(
            state,
            items=(*state.items, *new),
            top=refill(state.top, entries, suits, set()),
            described=described,
            added=state.added | suits.keys(),
            weak=state.weak | weak,
        )
        found, entry_of = homes(after.top), after.top.by_item()

        def filed(item: Item) -> Filed:
            key = entry_of[item.id].id
            return Filed(item.id, found[key][1], "weak" if key in weak else "strong")

        return after, [filed(item) for item in new]

    def update(self, items: Iterable[Item | Mapping[str, Any]]) -> tuple[State, tuple[str, ...]]:
        state = self._state
        new = {item.id: item for item in check_items(items)}
        self._check_known(new.keys())
        if any(i.id in new and new[i.id].variant_of != i.variant_of for i in state.items):
            raise CatalogError("An update cannot change variant_of. Remove the item and add it.")
        left = tuple(new.get(item.id, item) for item in state.items)
        before = {entry.id: entry for entry in group(state.items)}
        changed = [entry for entry in group(left) if entry != before[entry.id]]
        described = self._describe(changed)
        entries = entries_of(left, described)
        suits, _ = self._engine.file([entries[entry.id] for entry in changed])
        now = places(state.top)
        moved = {key for key, home in suits.items() if all(home != c.id for c in now[key])}
        return replace(
            state,
            items=left,
            top=refill(state.top, {e.id: entries[e.id] for e in changed}, {}, set()),
            described=described,
            weak=(state.weak - suits.keys()) | moved,
        ), tuple(entry.id for entry in changed)

    def remove(self, item_ids: Iterable[str]) -> State:
        state = self._state
        if isinstance(item_ids, str):  # Every letter of it would pass for an ID.
            raise TypeError("Pass the IDs to remove as a list, not as one text.")
        gone = set(item_ids)
        self._check_known(gone)
        left = tuple(item for item in state.items if item.id not in gone)
        if not left:
            raise CatalogError("A menu needs at least one item.")
        described = state.described
        if described is not None:
            renamed = {entry.id for entry in _renamed(state.items, left)}
            described = described.only({item.variant_of or item.id for item in left} - renamed)
        entries = entries_of(left, described)
        before = {entry.id: entry for entry in state.top.entries()}
        changed = {key: entry for key, entry in entries.items() if entry != before[key]}
        return replace(
            state,
            items=left,
            top=refill(state.top, changed, {}, before.keys() - entries.keys()),
            described=described,
            added=state.added & entries.keys(),
            weak=state.weak & entries.keys(),
            learned={key: home for key, home in state.learned.items() if key in entries},
        )

    def _check_known(self, item_ids: Iterable[str]) -> None:
        if unknown := set(item_ids) - {item.id for item in self._state.items}:
            raise CatalogError(f"Not in the menu: {_some(sorted(unknown, key=str))}.")

    def _describe(self, entries: Sequence[Entry]) -> Described | None:
        state = self._state
        if state.described is None or not entries:
            return state.described
        return self._builder.describe_more(state.described, entries, state.top.distinct())


def _renamed(before: Sequence[Item], after: Sequence[Item]) -> list[Entry]:
    """Groups of variants that take their name and text from another item than before, because the
    one they are named after came or went. What was said about them is about something else."""
    was = {entry.id: entry for entry in group(before)}
    return [
        entry
        for entry in group(after)
        if entry.id in was and replace(entry, item_ids=was[entry.id].item_ids) != was[entry.id]
    ]


def _some(item_ids: Sequence[str]) -> str:
    return ", ".join(map(repr, item_ids[:5]))
