"""What other people opened after typing something like this."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np
from numpy.typing import NDArray

from tekmor.tuning import Tuning
from tekmor.vectors import Embed, Vectors
from tekmor.visits import Visit


class Memory:
    """Learns from visits that say what was typed and which item was opened.

    It remembers items, not categories, so what it learned still holds after a retrain.
    """

    def __init__(self, embed: Embed, visits: Iterable[Visit] = (), keep: int = Tuning.remembered):
        self.keep = keep
        self._embed = embed
        self._count = 0
        self._opened: list[str] = []
        self._typed: Vectors = np.empty((0, 0), dtype=np.float32)
        self.add(*visits)

    def add(self, *visits: Visit) -> None:
        useful = [
            (visit.context, visit.found)
            for visit in visits
            if visit.found and visit.context and visit.context.strip()
        ][-self.keep :]
        if not useful:
            return
        for vector, (_, found) in zip(
            self._embed([text for text, _ in useful]), useful, strict=True
        ):
            row = self._count % self.keep
            if row == len(self._typed) < self.keep:
                room = np.zeros((max(64, len(self._typed)), len(vector)), dtype=np.float32)
                self._typed = np.vstack([self._typed, room]) if row else room
            self._typed[row] = vector
            self._opened[row : row + 1] = [found]
            self._count += 1

    def shares(
        self, typed: Vectors, row_of: Mapping[str, int], size: int, tuning: Tuning | None = None
    ) -> NDArray[np.float64]:
        """For each entry, its share of the earlier visits that began with something like this.

        When visits are split, ``tuning.split`` raises them, so together they can be more than one.
        """
        tuning = tuning or Tuning()
        total = np.zeros(size, dtype=np.float64)
        if not self._opened or not tuning.visits:
            return total
        near = (self._typed[: len(self._opened)] @ typed - tuning.alike) / (1 - tuning.alike)
        for visit in np.flatnonzero(near > 0):
            row = row_of.get(self._opened[visit])
            if row is not None:
                total[row] += float(near[visit]) ** 2
        visits = total.sum()
        if not visits:
            return total
        most = total.max() / visits
        shares = total / (visits + tuning.caution) / most**tuning.split
        return np.asarray(shares, dtype=np.float64)
