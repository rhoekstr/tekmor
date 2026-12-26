"""The cost of finding something, counted in options read."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from tekmor.menu import LARGEST_MENU, MIN_CATEGORY_SIZE

SMALLEST_MENU = 5
"""This many things are never divided."""


@dataclass(frozen=True)
class EffortModel:
    """Starting values are guesses from the PRD, to be replaced by values fitted from real timings."""

    open_cost: float = 18.0
    read_cost: float = 1.0
    back_in_opens: float = 2.0

    def __post_init__(self) -> None:
        costs = (self.open_cost, self.read_cost, self.back_in_opens)
        if not all(0 <= cost < 1e9 for cost in costs) or self.read_cost == 0:
            raise ValueError(
                "Costs must be from zero to a billion, and reading an option must cost something."
            )

    @property
    def back_cost(self) -> float:
        return self.back_in_opens * self.open_cost

    def opening(self, options: int) -> float:
        """Open one menu and read all of its options."""
        return self.open_cost + self.read_cost * options

    @cache  # noqa: B019 - equal models have equal answers
    def best_size(self) -> float:
        """Solve ``n * (ln n - 1) = open cost / read cost`` for the menu size ``n``."""
        target = self.open_cost / self.read_cost
        low, high = math.e, max(10.0, target + math.e**2)
        for _ in range(100):
            middle = (low + high) / 2
            if middle * (math.log(middle) - 1) < target:
                low = middle
            else:
                high = middle
        return (low + high) / 2

    def giving_up(self, moves: int) -> float:
        """The effort charged for a goal nobody reached: that many openings of a best-size menu."""
        return moves * self.opening(round(self.best_size()))


@dataclass(frozen=True)
class MenuSizer:
    """Chooses how many options a menu should have, from the effort formula alone.

    ``miss_rate`` is how often a person picks the wrong heading. Whoever does looks around in there,
    and often in the next one too, so one miss costs ``lost`` openings with a step back. The more that
    is, the fewer levels a menu should have. Both were measured on simulated people.
    """

    effort: EffortModel
    miss_rate: float = 0.2
    lost: float = 2.9

    @cache  # noqa: B019 - planners with the same settings are equal, so they share these answers
    def cost(self, items: int) -> float:
        """Expected effort to find one of ``items`` things, starting from the menu that holds them."""
        flat = self.effort.opening(items)
        ways = self.ways(items)
        return flat if ways == 0 else min(flat, self._layered(items, ways))

    @cache  # noqa: B019
    def ways(self, items: int) -> int:
        """How many categories to divide ``items`` into, or 0 to list them all."""
        most = min(LARGEST_MENU, items // MIN_CATEGORY_SIZE)
        if most < 2 or items <= SMALLEST_MENU:
            return 0
        best = min(range(2, most + 1), key=lambda ways: self._layered(items, ways))
        return best if self._layered(items, best) < self.effort.opening(items) else 0

    def expected(self, sizes: Sequence[int], miss_rate: float) -> float:
        """Expected effort through a menu whose categories have these sizes and mislead this often."""
        below = sum(size * self.cost(size) for size in sizes) / sum(sizes)
        return self.effort.opening(len(sizes)) + miss_rate * self.wasted + below

    def pays(self, share: float, size: int) -> bool:
        """Whether a list of ``size`` things should also hold one that ``share`` of the people who want
        it look for there first. It spares them a wrong turn, and everyone who opens the list reads one
        more line. When all things are wanted alike, that is as many people as there are things."""
        return share * self.wasted > (size + 1) * self.effort.read_cost

    @property
    def wasted(self) -> float:
        """What one wrong turn costs."""
        once = self.effort.opening(round(self.effort.best_size())) + self.effort.back_cost
        return self.lost * once

    def _layered(self, items: int, ways: int) -> float:
        below = self.cost(math.ceil(items / ways))
        return self.effort.opening(ways) + self.miss_rate * self.wasted + below
