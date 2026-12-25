"""How much of a result could be luck."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

Draws = NDArray[np.float64]


class Redraws:
    """Totals over the same cases, with the items they are about drawn again and again.

    Cases about one item stay together, because they are not separate evidence.
    """

    def __init__(self, items: Sequence[Any], draws: int = 10_000, seed: int = 42):
        self._item_of = np.unique(np.array(items), return_inverse=True)[1]
        self._count = int(self._item_of.max()) + 1
        self._picks = np.random.default_rng(seed).integers(
            0, self._count, size=(draws, self._count)
        )

    def totals(self, values: Sequence[float]) -> tuple[float, Draws]:
        """The real total of a value for each case, and the total in every draw."""
        by_item = np.bincount(self._item_of, values, minlength=self._count)
        return float(by_item.sum()), by_item[self._picks].sum(axis=1)


def likely_range(draws: Draws) -> tuple[float, float]:
    """The range that holds 95% of the draws."""
    low, high = np.quantile(draws, [0.025, 0.975])
    return float(low), float(high)
