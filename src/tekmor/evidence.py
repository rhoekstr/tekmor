"""How people really looked, counted from their visits. Nothing leaves the device for this."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

from tekmor.language import ENGLISH, Language
from tekmor.visits import Visit


class Evidence:
    """Counts how many people looked each way.

    Someone who types "austen" and opens "Emma" looked by author: the word is in the author's name,
    and not in what the book is called or in the kind of book it is. Someone who opens "Authors", or
    a heading below it, did so too.
    """

    def __init__(
        self,
        visits: Iterable[Visit],
        kinds: Mapping[str, str],
        values: Mapping[str, Mapping[str, str]],
        branches: Mapping[str, str],
        entry_of: Mapping[str, str],
        language: Language = ENGLISH,
    ):
        """``kinds`` says for each entry what it is called and what kind of thing it is. ``values``
        holds for each way the value of every entry, and ``branches`` the ID of its branch."""
        counted = language.counted
        self._branches = branches
        self._total = 0
        self._looked: dict[str, float] = defaultdict(float)
        for visit in visits:
            entry = entry_of.get(visit.found or "")
            typed = set(counted(visit.context or ""))
            if (entry is None or not typed) and not visit.chosen:
                continue
            self._total += 1
            looked = {way for key in visit.chosen if (way := self._way_of(key))}
            if entry is not None and not looked:
                typed -= counted(kinds.get(entry, "")).keys()
                looked = {
                    way
                    for way, value in values.items()
                    if typed & counted(value.get(entry, "")).keys()
                }
            for way in sorted(looked):
                self._looked[way] += 1 / len(looked)

    def _way_of(self, key: str) -> str | None:
        """The way whose branch this category is, or is in."""
        # The slash tells the branch of "price" from the one of "price.range".
        inside = (
            way for way, branch in self._branches.items() if f"{key}/".startswith(f"{branch}/")
        )
        return next(inside, None)

    def settle(self, way: str, first: float, caution: float) -> float:
        """The share of people who look this way: the first judgement, corrected by what they did."""
        return (caution * first + self._looked[way]) / (caution + self._total)
