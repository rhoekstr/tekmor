"""What is straining in a menu since it was built."""

from __future__ import annotations

from dataclasses import dataclass

from tekmor.branches import depth
from tekmor.effort import MenuSizer
from tekmor.menu import MIN_CATEGORY_SIZE, Category
from tekmor.saved import State


@dataclass(frozen=True)
class Health:
    """What is straining since the last fit. Reading it changes nothing."""

    WEAK_SHARE = 0.05
    """More weak fits than this, out of all items, and a retrain is worth looking at."""

    items: int
    categories: int
    levels: int
    added: int
    weak: tuple[str, ...]
    """Entries that were filed without a good fit."""
    crowded: tuple[str, ...]
    """Categories that have grown so long that dividing them would save effort."""
    thin: tuple[str, ...]
    """Categories that removals have left with fewer than three options."""
    unclear: tuple[str, ...] = ()
    """Entries whose name could mean two things, with nothing to settle it. Give them a fuller text
    or a ``category`` field with ``update``."""
    moved: tuple[str, ...] = ()
    """Entries whose closest lookalikes have changed a good deal since they were described. When
    there are many, ``retrain(refresh_lookalikes=True)`` describes those again."""

    @property
    def retrain(self) -> bool:
        """Whether a retrain is worth looking at."""
        return bool(self.crowded or self.thin or len(self.weak) > self.WEAK_SHARE * self.items)


def health(state: State, unclear: tuple[str, ...], moved: tuple[str, ...]) -> Health:
    categories = list(state.top.categories())
    sizer = MenuSizer(state.effort)

    def crowded(category: Category) -> bool:
        """Whether a list grew so long that dividing it would save effort, and not only a little."""
        size = len(category.options)
        flat = not any(isinstance(option, Category) for option in category.options)
        grown = any(entry.id in state.added for entry in category.entries())
        return flat and grown and sizer.cost(size) < 0.95 * state.effort.opening(size)

    return Health(
        items=len(state.items),
        categories=len(categories) - 1,
        levels=depth(state.top),
        added=len(state.added),
        weak=tuple(sorted(state.weak)),
        crowded=tuple(c.id for c in categories if crowded(c)),
        thin=tuple(
            c.id for c in categories if c is not state.top and len(c.options) < MIN_CATEGORY_SIZE
        ),
        unclear=unclear,
        moved=moved,
    )
