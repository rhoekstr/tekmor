"""What a writer is told about each item, and the words that would give an item away."""

from __future__ import annotations

import re

import numpy as np

from tekmor.embedders import Embedder
from tekmor_bench.catalogs import Catalog
from tekmor_bench.embedders import closeness
from tekmor_bench.goals import distinctive_words, giveaways, group_names, widespread_words

# What an "allocation" table in the Census is. Its name alone misleads.
FILLED_IN = (
    "Shows how often this answer was missing and the Census Bureau had to fill it in. "
    "It does not show the answers."
)
PLAIN_NAMES = (
    "Call each racial or ethnic group by its ordinary name, as the item does. "
    "Never hint at it, use another term for it, or describe how people look."
)
FROM_GOOGLE = frozenset({"store", "groceries"})
"""Their IDs are paths, such as ``Food > Fruit > Pears``."""
WITH_TEXT = frozenset({"movies", "books"})


class ItemNotes:
    def __init__(self, catalog: Catalog):
        self.entries = {entry.id: entry for entry in catalog.entries}
        self.texts = {key: f"{entry.name}. {entry.text}" for key, entry in self.entries.items()}
        self._catalog = catalog.name
        self._groups = group_names(catalog.name)
        self._widespread = self._groups | widespread_words([e.name for e in catalog.entries])

    def describe(self, key: str) -> str:
        """Enough to tell the item from others like it."""
        entry = self.entries[key]
        if self._catalog in FROM_GOOGLE:
            return f"{entry.name} (in {' > '.join(key.split(' > ')[-3:-1])})"
        if self._catalog in WITH_TEXT:
            return f"{entry.name}: {entry.text[:400]}"
        return f"{entry.name} ({FILLED_IN})" if key.startswith("B99") else entry.name

    def background(self, key: str) -> list[str]:
        """What helps someone who writes about the item to understand it."""
        entry = self.entries[key]
        if self._catalog in FROM_GOOGLE:
            return [f"Background: found under {key.rsplit(' > ', 1)[0]}"]
        if self._catalog in WITH_TEXT:
            return [f"Background: {entry.text[:1200]}"]
        if distinctive_words(entry.name) & self._groups:
            return [f"Note: {PLAIN_NAMES}"]
        if key.startswith("B99"):
            return [f"Background: {FILLED_IN} Someone checking data quality would want it."]
        return []

    def forbidden(self, key: str) -> str:
        """The words of the item's name that a fair goal does not use."""
        words = dict.fromkeys(re.findall(r"[^\W\d_]+", self.entries[key].name.lower()))
        return ", ".join(w for w in words if distinctive_words(w) - self._widespread) or "none"

    def is_fair(self, key: str, words: str) -> bool:
        return not giveaways(words, self.entries[key].name, self._widespread)

    def near(self, text: str, count: int, embedder: Embedder) -> list[str]:
        """The items closest to a text."""
        order = np.argsort(
            -closeness(embedder)([text], list(self.texts.values()))[0], kind="stable"
        )
        keys = list(self.texts)
        return [keys[int(i)] for i in order[:count]]
