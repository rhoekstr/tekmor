"""Each item's closest lookalikes, and whether they have changed since it was described."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from tekmor.described import Described
from tekmor.items import Entry
from tekmor.vectors import Embed, nearest

COUNT = 5
"""Lookalikes that an entry is told apart from."""


class Neighborhood:
    """Compares the lookalikes an entry has now with the ones it had when it was described.

    One sentence of a description says what sets the entry apart from its lookalikes. It stays true
    until those are really different, which is rare: when a catalog grew by a tenth, about 7% of its
    entries had two new lookalikes out of five.
    """

    MOVED = 2
    """This many new lookalikes, out of five, make the sentence worth writing again."""

    def __init__(self, entries: Sequence[Entry], embed: Embed):
        # In order of ID, so that equally close entries are always taken in the same order.
        self._entries = {entry.id: entry for entry in sorted(entries, key=lambda e: e.id)}
        self._ids = list(self._entries)
        self._row = {key: row for row, key in enumerate(self._ids)}
        self._vectors = embed([entry.embedded for entry in self._entries.values()])

    def lookalikes(self, keys: Sequence[str]) -> dict[str, tuple[str, ...]]:
        """The closest others for each of these entries, closest first."""
        near = nearest(self._vectors, [self._row[key] for key in keys], COUNT)
        return {key: tuple(self._ids[i] for i in row) for key, row in zip(keys, near, strict=True)}

    def remember(self, described: Described, keys: Sequence[str]) -> Described:
        """Note the lookalikes of entries that have just been described."""
        found = self.lookalikes([key for key in keys if key in described.by_id])
        noted = {key: replace(described.by_id[key], lookalikes=near) for key, near in found.items()}
        return replace(described, by_id={**described.by_id, **noted})

    def moved(self, described: Described) -> tuple[str, ...]:
        """Entries with several new lookalikes. Those from before lookalikes were noted are left out."""
        noted = [k for k, about in described.by_id.items() if about.lookalikes and k in self._row]
        now = self.lookalikes(noted)
        return tuple(
            sorted(
                key
                for key in noted
                if len(set(now[key]) - set(described.by_id[key].lookalikes)) >= self.MOVED
            )
        )
