"""What is worked out from a menu, only when it is first needed."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property

import numpy as np

from tekmor.asking import told
from tekmor.discover import Discoverer
from tekmor.embedders import Embedder
from tekmor.errors import CatalogError
from tekmor.items import Entry, group_variants
from tekmor.language import ENGLISH, Language
from tekmor.layout import Arranger, Search
from tekmor.lookalikes import Neighborhood
from tekmor.memory import Memory
from tekmor.menu import Category
from tekmor.models import LanguageModel
from tekmor.place import Placer
from tekmor.reader import Reader
from tekmor.recommend import Recommender
from tekmor.saved import State
from tekmor.vectors import Vectors, checked
from tekmor.ways import branch, headings_of


@dataclass(frozen=True)
class _Shelf:
    """A category that holds entries: their middle, and how far out the outer ones sit."""

    category: Category
    middle: Vectors
    edge: float


class Engine:
    """What is worked out from a menu, only when it is first needed."""

    def __init__(
        self,
        state: State,
        embedder: Embedder,
        llm: LanguageModel | None,
        search: Search | None = None,
        memory: Memory | None = None,
        earlier: Engine | None = None,
        language: Language = ENGLISH,
    ):
        self.state = state
        self._embedder = embedder
        self._language = language
        self._embed = checked(embedder.vectors)
        self._llm = llm
        self._search = search
        self._memory = memory
        self._known: dict[str, _Shelf] = dict(earlier._known) if earlier else {}

    def entry_id(self, item_id: str) -> str:
        """The entry that an item is shown as, which is another one for a variant."""
        entry = self._entry_of.get(item_id)
        if entry is None:
            raise CatalogError(f"There is no item {item_id!r}.")
        return entry.id

    @cached_property
    def _entry_of(self) -> dict[str, Entry]:
        return self.state.top.by_item()

    @cached_property
    def ways(self) -> dict[str, dict[str, str]]:
        """For each other way people look, by its title, the heading of every entry that has one."""
        state = self.state
        return {
            way.title: headings_of(way, state.items, state.described, self._embed, self._language)
            for way in state.ways
        }

    @cached_property
    def top(self) -> Category:
        return self._with_ways()

    def _with_ways(self) -> Category:
        """The main menu, and a branch for each other way people look."""
        top = self.state.top
        branches = [branch(way, self.ways[way.title], top) for way in self.state.ways]
        return replace(top, options=(*top.options, *(found for found in branches if found)))

    @cached_property
    def item_ids(self) -> tuple[str, ...]:
        """Every item in the menu."""
        return tuple(key for entry in self.state.top.distinct() for key in entry.item_ids)

    def trail(self, category_id: str) -> tuple[Category, ...]:
        """The categories to go through to get to this one, which is the last. None for the top."""
        if category_id not in self._trails:
            raise CatalogError(f"There is no category {category_id!r}.")
        return self._trails[category_id]

    @cached_property
    def _trails(self) -> dict[str, tuple[Category, ...]]:
        found: dict[str, tuple[Category, ...]] = {self.top.id: ()}

        def walk(category: Category, above: tuple[Category, ...]) -> None:
            for option in category.options:
                if isinstance(option, Category):
                    found[option.id] = (*above, option)
                    walk(option, found[option.id])

        walk(self.top, ())
        return found

    @cached_property
    def _shares(self) -> dict[str, float]:
        """How many people look each other way, next to those who use the main menu."""
        main = max(1 - sum(way.share for way in self.state.ways), 0.01)
        return {way.id: min(way.share / main, 1.0) for way in self.state.ways}

    @cached_property
    def _nearby(self) -> dict[str, tuple[str, ...]]:
        by_id = self.state.described.by_id if self.state.described else {}
        return {key: about.nearby for key, about in by_id.items()}

    @cached_property
    def _searchable(self) -> dict[str, tuple[str, ...]]:
        """Words that find an entry besides its own text: needs it serves, and its value in each way."""
        found = dict(self._nearby)
        for values in self.ways.values():
            for key, value in values.items():
                found[key] = (*found.get(key, ()), value)
        return found

    @cached_property
    def unclear(self) -> tuple[str, ...]:
        """Entries that a model could only guess at."""
        by_id = self.state.described.by_id if self.state.described else {}
        settled = {entry.id for entry in group_variants(self.state.items) if entry.category}
        return tuple(sorted(k for k, a in by_id.items() if a.unclear and k not in settled))

    @cached_property
    def moved(self) -> tuple[str, ...]:
        """Entries whose lookalikes are no longer the ones they were told apart from."""
        if self.state.described is None:
            return ()
        near = Neighborhood(self.state.top.distinct(), self._embed)
        return near.moved(self.state.described)

    @cached_property
    def discoverer(self) -> Discoverer:
        return Discoverer(
            self.state.top.distinct(), self._nearby, self._embed, self._language, self.state.tuning
        )

    @cached_property
    def placer(self) -> Placer:
        return Placer(
            self.top,
            self._embed,
            effort=self.state.effort,
            nearby=self._searchable,
            memory=self._memory,
            language=self._language,
            tuning=self.state.tuning,
        )

    @cached_property
    def arranger(self) -> Arranger:
        return Arranger(self.top, self.placer, self._search, self._shares, self._language)

    @cached_property
    def recommender(self) -> Recommender:
        reader = Reader(told(self._llm, self._language), self.top) if self._llm else None
        return Recommender(self.top, self.placer, reader, self._language, self.state.tuning)

    @cached_property
    def _shelves(self) -> list[_Shelf]:
        shelves = []
        for category in self.state.top.categories():
            entries = [option for option in category.options if isinstance(option, Entry)]
            if not entries:
                continue
            shelf = self._known.get(category.id)
            if shelf is None or shelf.category is not category:
                vectors = self._embed([entry.embedded for entry in entries])
                middle = vectors.mean(axis=0)
                middle /= max(float(np.linalg.norm(middle)), 1e-12)
                shelf = _Shelf(category, middle, float(np.quantile(vectors @ middle, 0.1)))
            shelves.append(shelf)
        self._known = {shelf.category.id: shelf for shelf in shelves}
        return shelves

    def file(self, entries: Sequence[Entry]) -> tuple[dict[str, str], set[str]]:
        """The best category for each entry, and the entries that are unlike what is there."""
        if not entries:
            return {}, set()
        shelves = self._shelves
        middles = np.stack([shelf.middle for shelf in shelves])
        scores = self._embed([entry.embedded for entry in entries]) @ middles.T
        homes, weak = {}, set()
        for entry, row in zip(entries, scores, strict=True):
            shelf = shelves[int(row.argmax())]
            homes[entry.id] = shelf.category.id
            if row.max() < shelf.edge:
                weak.add(entry.id)
        return homes, weak
