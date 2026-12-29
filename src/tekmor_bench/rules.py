"""The hard rules that every menu keeps, and a check that one did."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from tekmor.items import Entry
from tekmor.menu import MIN_CATEGORY_SIZE, Category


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
            c.id for c in top.categories()[1:] if len(c.options) < MIN_CATEGORY_SIZE
        ),
    )
