"""What a menu answers with, and how much of it to show."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from tekmor.items import Entry
from tekmor.menu import Category, Option


@dataclass(frozen=True, kw_only=True)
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
    """False when nothing here shares a word with what was typed and no earlier visit helps, so the
    results are only guesses. True promises no more than one shared word: in a shop without dog food,
    "dog food" still finds a food processor."""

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


@dataclass(frozen=True)
class Start:
    """Where to open the menu, and why."""

    menu: Category
    paths: dict[str, tuple[str, ...]]
    """For each option shown, the titles above it in the full menu."""
    confidence: Literal["high", "medium", "low"]
    reason: str
    source: Literal["llm", "embeddings"]
    related: tuple[Entry, ...] = ()
    """Things that were not asked for but may serve the same need. Show them under their own heading."""
