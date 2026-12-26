"""A retrained copy of a menu, to look at before it replaces the old one."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from tekmor.branches import homes, paths
from tekmor.menu import Category
from tekmor.saved import State


@dataclass(frozen=True)
class Diff:
    """What a retrain would change."""

    added: tuple[str, ...]
    """Titles of new categories."""
    removed: tuple[str, ...]
    """Titles of categories that would go."""
    renamed: tuple[tuple[str, str], ...]
    """Old and new titles of categories that would stay."""
    moved: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...]
    """Entry ID, old path and new path, for entries that would get another home."""
    described: tuple[str, ...] = ()
    """Entries whose description would change."""
    learned: tuple[tuple[str, tuple[str, ...]], ...] = ()
    """Entry ID and path of each home that is new because many people looked there first."""


class Draft:
    """A retrained copy. The menu stays as it is until ``accept``."""

    def __init__(self, before: State, after: State, accept: Callable[[State, State], None]):
        self._accept = accept
        self._before = before
        self._after = after

    @property
    def top(self) -> Category:
        return self._after.top

    def diff(self) -> Diff:
        old = {c.id: c.title for c in self._before.top.categories()}
        new = {c.id: c.title for c in self._after.top.categories()}
        was, now = homes(self._before.top), homes(self._after.top)
        where = paths(self._after.top)
        now_described = self._after.described
        return Diff(
            added=tuple(title for key, title in new.items() if key not in old),
            removed=tuple(title for key, title in old.items() if key not in new),
            renamed=tuple((old[k], t) for k, t in new.items() if k in old and old[k] != t),
            moved=tuple(
                (key, was[key][1], now[key][1])
                for key in now
                if key in was and was[key][0] != now[key][0]
            ),
            described=now_described.differing(self._before.described) if now_described else (),
            learned=tuple(
                (key, where[place])
                for key, places in self._after.learned.items()
                for place in places
                if place not in self._before.learned.get(key, ())
            ),
        )

    def accept(self) -> None:
        self._accept(self._before, self._after)
