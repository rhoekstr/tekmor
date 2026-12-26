"""A layered menu, and the hard rules every Tekmor menu must meet."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from tekmor.items import Entry

MIN_CATEGORY_SIZE = 3
LARGEST_MENU = 20
ROOT = "menu:"
"""Every category ID starts with this, and no item ID may, so the two never clash."""
ODD = "other"
"""The end of the ID of a category for what fits under no heading. Only code makes one."""
_ODD_ID = re.compile(rf"{ROOT}(g\d+:)?([\d.]+\.)?{ODD}")
"""Such an ID, perhaps from a retrain, and not the one of a branch for a field called "other"."""


@dataclass(frozen=True)
class Category:
    """An option that opens another menu. The top of a menu is a category too."""

    id: str
    title: str
    options: tuple[Category | Entry, ...]
    under: str = ""
    """The heading above this one, given when the category is shown away from its own menu."""
    step: bool = False
    """Whether this only leads on to other headings, such as a stretch of the alphabet."""

    @property
    def label(self) -> str:
        return f"{self.under} › {self.title}" if self.under else self.title

    @property
    def is_other(self) -> bool:
        """Whether this holds what fits under no heading of its menu."""
        return _ODD_ID.fullmatch(self.id) is not None

    def categories(self) -> Iterator[Category]:
        """This category and every category below it, top first."""
        yield self
        for option in self.options:
            if isinstance(option, Category):
                yield from option.categories()

    def entries(self) -> Iterator[Entry]:
        """Every entry below this category, once for each home it has."""
        for option in self.options:
            if isinstance(option, Category):
                yield from option.entries()
            else:
                yield option

    def distinct(self) -> list[Entry]:
        """Every entry below this category once, in menu order, even when it has several homes."""
        return list({entry.id: entry for entry in self.entries()}.values())

    def by_item(self) -> dict[str, Entry]:
        """The entry that shows each item, and the entry for its own ID when no item has that ID."""
        entries = self.distinct()
        items = {item_id: entry for entry in entries for item_id in entry.item_ids}
        return {entry.id: entry for entry in entries} | items


Option = Category | Entry


@dataclass(frozen=True)
class RuleBreaks:
    lost: tuple[str, ...]
    invented: tuple[str, ...]
    renamed: tuple[str, ...]
    repeated: tuple[str, ...]
    small_categories: tuple[str, ...]

    def total(self) -> int:
        return sum(len(part) for part in vars(self).values())


def rule_breaks(top: Category, catalog: Iterable[Entry], *, max_homes: int = 1) -> RuleBreaks:
    """Check a menu against its catalog. The top may be short, because a short list stays flat."""
    expected = {entry.id: entry.name for entry in catalog}
    placed = list(top.entries())
    homes = Counter(entry.id for entry in placed)
    return RuleBreaks(
        lost=tuple(sorted(expected.keys() - homes.keys())),
        invented=tuple(sorted(homes.keys() - expected.keys())),
        renamed=tuple(
            sorted({e.id for e in placed if e.id in expected and e.name != expected[e.id]})
        ),
        repeated=tuple(sorted(key for key, count in homes.items() if count > max_homes)),
        small_categories=tuple(
            c.id for c in top.categories() if c is not top and len(c.options) < MIN_CATEGORY_SIZE
        ),
    )
