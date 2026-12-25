"""What other people opened after typing something like this."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np
from numpy.typing import NDArray

from tekmor.vectors import Embed, Vectors
from tekmor.visits import Visit


class Memory:
    """Learns from visits that say what was typed and which item was opened.

    It remembers items, not categories, so what it learned still holds after a retrain.
    """

    KEEP = 20_000
    """The latest visits count. Older ones make room for them."""

    ALIKE = 0.3
    """Words less close in meaning than this have nothing to do with each other."""

    CAUTION = 2.0
    """Counts as this many visits that opened nothing, so that one or two do not decide.
    In tests 0.5 helped a little more, but pushed down things that nobody had opened yet."""

    def __init__(self, embed: Embed, visits: Iterable[Visit] = ()):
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
        ][-self.KEEP :]
        if not useful:
            return
        for vector, (_, found) in zip(
            self._embed([text for text, _ in useful]), useful, strict=True
        ):
            row = self._count % self.KEEP
            if row == len(self._typed) < self.KEEP:
                room = np.zeros((max(64, len(self._typed)), len(vector)), dtype=np.float32)
                self._typed = np.vstack([self._typed, room]) if row else room
            self._typed[row] = vector
            self._opened[row : row + 1] = [found]
            self._count += 1

    def shares(self, typed: Vectors, row_of: Mapping[str, int], size: int) -> NDArray[np.float64]:
        """For each entry, its share of the earlier visits that began with something like this."""
        total = np.zeros(size, dtype=np.float64)
        if not self._opened:
            return total
        near = (self._typed[: len(self._opened)] @ typed - self.ALIKE) / (1 - self.ALIKE)
        for visit in np.flatnonzero(near > 0):
            row = row_of.get(self._opened[visit])
            if row is not None:
                total[row] += float(near[visit]) ** 2
        return np.asarray(total / (total.sum() + self.CAUTION), dtype=np.float64)
