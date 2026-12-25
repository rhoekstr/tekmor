"""Find the headings that lead on from the things on a screen."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace

from tekmor.language import ENGLISH, Language
from tekmor.menu import Category


class Signposts:
    """Finds the headings around some entries, whichever way of looking they belong to.

    A book stands under its topic, under its author, and perhaps under what it is good for. Every
    heading is weighed by the same rule, so none of these ways gets a place of its own.
    """

    MAIN = "main"

    def __init__(
        self,
        top: Category,
        shares: Mapping[str, float] | None = None,
        language: Language = ENGLISH,
    ):
        """``shares`` says how many people look in each branch that is another way in, next to those
        who use the main menu."""
        self._shares = shares or {}
        self._counted = language.counted
        self._above: dict[str, list[tuple[str, tuple[Category, ...]]]] = defaultdict(list)
        self._size: dict[str, int] = {}
        self._words: dict[str, list[set[str]]] = defaultdict(list)
        for option in top.options:
            if isinstance(option, Category):
                way = option.id if option.id in self._shares else self.MAIN
                self._walk(option, way, (), "" if way == self.MAIN else option.title)

    def _walk(self, category: Category, way: str, path: tuple[Category, ...], start: str) -> None:
        if not category.step:
            under = path[-1].title if path else start
            path = (*path, replace(category, under=under))
            self._size[category.id] = len(category.distinct())
            if way != self.MAIN:
                self._words[way].append(set(self._counted(category.title)))
        for option in category.options:
            if isinstance(option, Category):
                self._walk(option, way, path, start)
            elif path:
                self._above[option.id].append((way, path[::-1]))

    def around(
        self,
        weights: Mapping[str, float],
        count: int,
        above: int,
        shown: Mapping[str, float] | None = None,
        text: str = "",
    ) -> tuple[Category, ...]:
        """The best ``count`` headings for entries that matter this much, likeliest first.

        Each heading is chosen for what the ones before it do not hold yet. ``shown`` are the results
        on the screen, with what they still count for. Someone who is looking at one may want more
        like it, and what "like it" means differs by the way they look. So a result stays open in
        every other way when a heading has followed it in one. ``text`` is what was typed. When that
        names a heading of some way, such as an author, this person looks that way.
        """
        followed = shown or {}
        left = {key: value for key, value in weights.items() if key not in followed}
        headings: dict[str, tuple[str, Category]] = {}
        holds: dict[str, set[str]] = defaultdict(set)
        for entry_id in {**left, **followed}:
            for heading_id, found in self._over(entry_id, above).items():
                headings[heading_id] = found
                holds[heading_id].add(entry_id)
        open_in = {way: dict(followed) for way, _ in headings.values()}
        share = {way: self._share(way, set(self._counted(text))) for way in open_in}

        def worth(heading_id: str) -> tuple[float, str]:
            """Headings with more to read must hold more of what is wanted."""
            way = headings[heading_id][0]
            votes = sum(
                left.get(key, 0.0) + open_in[way].get(key, 0.0) for key in holds[heading_id]
            )
            size = math.log2(2 + self._size[heading_id])
            return share[way] * votes / size, heading_id

        picked: list[Category] = []
        while headings and len(picked) < count:
            best = max(headings, key=worth)
            way, heading = headings.pop(best)
            picked.append(heading)
            left |= dict.fromkeys(holds[best], 0.0)
            open_in[way] |= dict.fromkeys(holds[best], 0.0)
        return tuple(picked)

    def _share(self, way: str, typed: set[str]) -> float:
        """How likely someone is to look this way, next to the main menu."""
        named = max((len(typed & title) for title in self._words[way]), default=0)
        return max(self._shares.get(way, 1.0), named / len(typed) if typed else 0.0)

    def _over(self, entry_id: str, above: int) -> dict[str, tuple[str, Category]]:
        """Each heading once, even when the entry stands below it twice."""
        return {
            heading.id: (way, heading)
            for way, path in self._above.get(entry_id, ())
            for heading in path[:above]
        }
