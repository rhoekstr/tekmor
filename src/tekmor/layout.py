"""A screen in parts: search results, what the app's own search adds, and the menus around both."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from tekmor.items import Entry
from tekmor.language import ENGLISH, Language
from tekmor.menu import Category, Option
from tekmor.place import Placer
from tekmor.signposts import Signposts
from tekmor.wordsearch import Scores

Search = Callable[[str, int], Iterable[str]]
"""An app's own search: the words typed and how many results are wanted, to item IDs, best first."""

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Layout:
    """How many lines each part of a screen gets. Zero leaves a part out."""

    results: int = 5
    """At most this many from Tekmor's own search, which joins meaning and words."""
    fewest: int = 3
    """This many results are always shown. The rest only when they are close behind the first."""
    more: int | None = None
    """What the app's own search found that Tekmor's did not. Unless told otherwise, 2 lines when
    there is such a search."""
    menus: int = 3
    """Headings that hold what the results do not show."""
    above: int = 1
    """How far up to look from each place a result stands in: 1 is only the heading it is under."""
    close: float = 0.1
    """What "close behind" means: at least this much as likely as the first result. 0 shows them all."""

    def __post_init__(self) -> None:
        if min(self.results, self.fewest, self.more or 0, self.menus) < 0 or self.above < 1:
            raise ValueError("A layout needs counts of zero or more, and above of one or more.")
        if not 0 <= self.close <= 1:
            raise ValueError("In a layout, close must be from 0 to 1.")


@dataclass(frozen=True)
class Screen:
    """What to show, in parts, so that an app can lay them out its own way."""

    results: tuple[Entry, ...]
    more: tuple[Entry, ...]
    menus: tuple[Category, ...]
    matched: bool = True
    """Whether anything here fits. If not, the results are only the least bad guesses, which an app
    may want to leave out when nobody typed anything."""

    @property
    def options(self) -> tuple[Option, ...]:
        """All parts as one list."""
        return (*self.results, *self.more, *self.menus)


@dataclass(frozen=True)
class Opened:
    """One category as it opens: the best few things, the headings below it, and all the others."""

    category: Category
    items: tuple[Entry, ...]
    """What to show first, best first."""
    headings: tuple[Category, ...]
    """The categories inside this one, always all of them and in their own order, because people
    learn where a heading stands."""
    rest: tuple[Entry, ...]
    """The things past the limit, for a line such as "25 more"."""

    @property
    def options(self) -> tuple[Option, ...]:
        """What to show, as one list."""
        return (*self.items, *self.headings)


class Arranger:
    """Fills a layout. Works with Tekmor's search alone, or with an app's own search beside it."""

    EXTRA = 2
    """Lines for the app's own search when the layout does not say."""

    BEYOND = 50
    """How many of the likeliest entries say which headings to show."""

    SEEN = 0.1
    """What a result still counts for when choosing headings. It is on the screen already, so what is
    not there counts for more."""

    def __init__(
        self,
        top: Category,
        placer: Placer,
        search: Search | None = None,
        shares: Mapping[str, float] | None = None,
        language: Language = ENGLISH,
    ):
        self._placer = placer
        self._search = search
        self._signposts = Signposts(top, shares, language)
        self._entry_of = top.by_item()

    def arrange(
        self,
        texts: Sequence[str],
        layout: Layout,
        also: Iterable[str] | None = None,
        likes: Mapping[str, float] | None = None,
    ) -> Screen:
        """The screen for what was typed, or for facts about someone, the most important first.

        That first text alone goes to the app's own search, and can name a heading. ``likes`` are a
        recommender's scores for this person.
        """
        chances = self._placer.chances(*texts, likes=likes)
        liked = self._placer.likes_any(likes or {})
        if not (texts or liked) or not self._placer.size:
            return self._opening(chances, layout)
        text = texts[0] if texts else ""
        likely = self._placer.closest(chances, self.BEYOND)
        chance = dict(zip([e.id for e in likely], -np.sort(-chances)[: self.BEYOND], strict=True))
        knows = liked or any(self._placer.knows(each) for each in texts)
        results = self._results(likely, chance, layout, knows)
        more = self._others(text, layout, also, results)
        if text and (knows or more):
            weights = {key: float(value) for key, value in chance.items()}
            best = max(weights.values())
            shown = {entry.id: weights[entry.id] for entry in results}
            shown |= {entry.id: best / place for place, entry in enumerate(more, 1)}
            shown = {key: self.SEEN * value for key, value in shown.items()}
            menus = self._signposts.around(weights, layout.menus, layout.above, shown, text)
        else:
            # Nothing really matches, so what surrounds the least bad matches is no guide either. And
            # with nothing typed, someone may be after anything, not only more of what they like.
            menus = self._placer.branches(chances, layout.menus)
        return Screen(results, more, menus, matched=knows or bool(more))

    def _opening(self, chances: Scores, layout: Layout) -> Screen:
        """The screen when nothing is known: the main headings, or the first things in a list that
        is too short to have any."""
        menus = self._placer.branches(chances, layout.menus)
        first = () if menus else self._placer.closest(chances, layout.results)
        return Screen(first, (), menus, matched=False)

    def _results(
        self, likely: Sequence[Entry], chance: Mapping[str, float], layout: Layout, knows: bool
    ) -> tuple[Entry, ...]:
        """The first few always, then the others as long as they are close behind the first."""
        count = min(layout.fewest, layout.results)
        if knows:
            for entry in likely[count : layout.results]:
                if chance[entry.id] < layout.close * chance[likely[0].id]:
                    break
                count += 1
        return tuple(likely[:count])

    def _others(
        self, text: str, layout: Layout, also: Iterable[str] | None, shown: Sequence[Entry]
    ) -> tuple[Entry, ...]:
        """What the other search found that is not shown yet.

        IDs that are not in the menu are skipped, because another index may be ahead or behind.
        """
        if layout.more == 0 or (also is None and not (self._search and text)):
            return ()
        count = self.EXTRA if layout.more is None else layout.more
        ids = _listed(also) if also is not None else self._ask(text, len(shown) + count)
        found = (self._entry_of[key] for key in ids if key in self._entry_of)
        have = {entry.id for entry in shown}
        fresh = {entry.id: entry for entry in found if entry.id not in have}
        return tuple(fresh.values())[:count]

    def _ask(self, text: str, count: int) -> list[str]:
        assert self._search is not None
        try:
            return [key for key in _listed(self._search(text, count)) if key in self._entry_of]
        except Exception:  # Any failure of an outside search must still open the screen.
            log.warning("The app's own search failed, so the screen goes without.", exc_info=True)
            return []


def _listed(ids: Iterable[str]) -> Iterable[str]:
    """These IDs, unless they are one text, of which every letter would pass for an ID."""
    if isinstance(ids, str):
        raise TypeError("Item IDs must come as a list, best first, not as one text.")
    return ids
