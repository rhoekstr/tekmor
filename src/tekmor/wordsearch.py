"""Search by words, with the ranking formula that Elasticsearch uses unless told otherwise.

That is BM25: rare words count more, repeated words count less each time, and long texts get no
advantage. How a text is split into words is up to the language. English words are prepared as
Elasticsearch's "english" analyzer does: lower case, without common words, and cut to their stems.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from tekmor.stem import stem

COMMON = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "if",
        "in",
        "into",
        "is",
        "it",
        "no",
        "not",
        "of",
        "on",
        "or",
        "such",
        "that",
        "the",
        "their",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "will",
        "with",
    ]
)
"""The words Elasticsearch leaves out of English text."""

Scores = NDArray[np.float64]


def english_words(text: str) -> list[str]:
    found = re.findall(r"[^\W_]+(?:['\u2019.][^\W_]+)*", text.lower())
    plain = (word[:-2] if word.endswith(("'s", "\u2019s")) else word for word in found)
    return [stem(word) for word in plain if word not in COMMON]


def plain_words(text: str) -> list[str]:
    """Every word in lower case and nothing more, for any language that puts spaces between words."""
    kept = (c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text.lower())
    return "".join(kept).split()


class WordIndex:
    """Scores every text against a search. Zero means that no word is shared."""

    def __init__(
        self,
        texts: Sequence[str],
        counted: Callable[[str], Counter[str]] = lambda text: Counter(english_words(text)),
        *,
        repeats: float = 1.2,
        length: float = 0.75,
    ):
        """``counted`` says how often each word is used in a text. ``repeats`` and ``length`` are BM25's k1 and b, at Elasticsearch's own settings."""
        self._counted = counted
        self._counts = [counted(text) for text in texts]
        sizes = np.array([count.total() for count in self._counts], dtype=np.float64)
        average = float(sizes.mean()) if len(sizes) and sizes.sum() else 1.0
        self._long = repeats * (1 - length + length * sizes / average)
        self._rows: dict[str, list[int]] = defaultdict(list)
        for row, count in enumerate(self._counts):
            for term in count:
                self._rows[term].append(row)
        self._weighed: dict[str, tuple[NDArray[np.int64], Scores]] = {}

    def scores(self, text: str) -> Scores:
        total = np.zeros(len(self._counts), dtype=np.float64)
        for term in self._counted(text).elements():
            if term in self._rows:
                rows, weights = self._weigh(term)
                total[rows] += weights
        return total

    def _weigh(self, term: str) -> tuple[NDArray[np.int64], Scores]:
        """The texts with this term, and what it adds to each. Most terms are never searched for."""
        if term not in self._weighed:
            rows = np.array(self._rows[term], dtype=np.int64)
            uses = np.array([self._counts[row][term] for row in rows], dtype=np.float64)
            rarity = np.log(1 + (len(self._counts) - len(rows) + 0.5) / (len(rows) + 0.5))
            self._weighed[term] = rows, uses / (uses + self._long[rows]) * rarity
        return self._weighed[term]
