"""What a menu says about itself as its catalog changes."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Literal

from tekmor import _core
from tekmor.menu import Category


@dataclass(frozen=True)
class Filed:
    """Where ``add`` put an item. A weak fit is still filed, so that nobody loses it."""

    item_id: str
    path: tuple[str, ...]
    fit: Literal["strong", "weak"]


@dataclass(frozen=True)
class Health:
    """What is straining since the last fit. Reading it changes nothing."""

    items: int
    categories: int
    levels: int
    added: int
    repeated: int
    """How many entries stand in more than one category."""
    weak: tuple[str, ...]
    """Entries that were filed without a good fit. A retrain finds them a better place, and with a
    ``heading_field`` another heading does."""
    crowded: tuple[str, ...]
    """Categories so long that dividing them would save effort: those that have grown, and with a
    ``heading_field`` any. A retrain divides the first, and a heading inside the heading the others,
    such as "Games > Puzzles"."""
    thin: tuple[str, ...]
    """Categories that removals have left with fewer than three options. A retrain puts what is left
    elsewhere."""
    unclear: tuple[str, ...]
    """Entries whose name could mean two things, with nothing to settle it. Give them a fuller text
    or a ``category`` field with ``update``."""
    moved: tuple[str, ...]
    """Entries whose closest lookalikes have changed a good deal since they were described. When
    there are many, ``retrain(refresh_lookalikes=True)`` describes those again."""
    retrain: bool
    """Whether a retrain is worth looking at."""
    same_name: tuple[str, ...] = ()
    """Entries that share a name and a type with another, with nothing to tell people which is
    which. Give them another name, or a field that differs, with ``update``."""
    unplaced: tuple[str, ...] = ()
    """Entries that stand under none of the headings in their ``heading_field``, because it was missing,
    had fewer than three things, or has changed since the menu was built. Retrain after changing
    headings."""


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

    def __init__(self, menu: _core.Menu, draft: _core.Draft, changing: threading.RLock):
        self._menu = menu
        self._draft = draft
        self._changing = changing

    @property
    def top(self) -> Category:
        return self._draft.top()

    def diff(self) -> Diff:
        return Diff(*self._draft.diff())

    def accept(self) -> None:
        with self._changing:
            self._menu.accept(self._draft)
