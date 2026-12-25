"""Choose what each menu is split by, the way a decision tree chooses its next question."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from tekmor.described import Described
from tekmor.effort import MenuSizer
from tekmor.filing import NOWHERE, ModelFiler
from tekmor.items import Entry
from tekmor.menu import LARGEST_MENU, MIN_CATEGORY_SIZE
from tekmor.split import Groups, split
from tekmor.vectors import Embed, Vectors


@dataclass(frozen=True)
class Question:
    """One level a menu could be split by, and the effort that split would cost a person."""

    level: int
    cost: float
    values: tuple[str, ...]
    ready: bool
    """True when the values can serve as categories as they are."""


class TreeFiler:
    """Splits by the descriptor level that saves the most effort, then files whole descriptors.

    Things described alike therefore stay together. A model only combines descriptors when a level
    has more of them than fit in one menu.
    """

    def __init__(self, described: Described, filer: ModelFiler, embed: Embed, sizer: MenuSizer):
        self._described = described
        self._filer = filer
        self._embed = embed
        self._sizer = sizer

    def file(self, groups: Sequence[Sequence[Entry]], above: Sequence[str] = ()) -> dict[str, int]:
        entries = [entry for group in groups for entry in group]
        question = self.best_question(entries, len(groups))
        if question is None:
            return self._filer.file(groups, above)
        having = self._having(entries, question.level)
        if question.ready:
            filed = {value: number for number, value in enumerate(question.values)}
        else:
            stand_ins = [_stand_in(value, having[value]) for value in question.values]
            rough = [stand_ins[n :: len(groups)] for n in range(len(groups))]
            filed = self._filer.file(rough, above)
        places = dict.fromkeys((entry.id for entry in entries), NOWHERE)
        for value in question.values:
            places.update((entry.id, filed[value]) for entry in having[value])
        return places

    def follow(
        self, titles: Sequence[str], entries: Sequence[Entry], above: Sequence[str] = ()
    ) -> dict[str, int]:
        return self._filer.follow(titles, entries, above)

    def also(
        self,
        titles: Sequence[str],
        entries: Sequence[Entry],
        home: Mapping[str, int],
        above: Sequence[str] = (),
    ) -> dict[str, int]:
        return self._filer.also(titles, entries, home, above)

    def best_question(self, entries: Sequence[Entry], ways: int) -> Question | None:
        questions = [
            question
            for level in range(len(self._described.levels))
            if (question := self._weigh(entries, level, ways))
        ]
        return min(questions, key=lambda question: question.cost, default=None)

    def _weigh(self, entries: Sequence[Entry], level: int, ways: int) -> Question | None:
        having = self._having(entries, level)
        values = tuple(sorted(having))
        if len(values) < 2:
            return None
        ready = len(values) <= LARGEST_MENU
        if ready:
            grouped = np.arange(len(values), dtype=np.int64)
        else:
            grouped = split(self._embed(values), ways, slack=3.0)
        group_of = {value: int(g) for value, g in zip(values, grouped, strict=True)}
        kept = [entry for value in values for entry in having[value]]
        groups = np.array([group_of[value] for value in values for _ in having[value]])
        vectors = self._embed([f"{entry.name}. {entry.text}" for entry in kept])
        sizes = [int(size) for size in np.bincount(groups) if size]
        # A level with too few usable answers cannot fill a menu.
        if sum(size >= MIN_CATEGORY_SIZE for size in sizes) < MIN_CATEGORY_SIZE:
            return None
        cost = self._sizer.expected(sizes, _confusion(vectors, groups))
        return Question(level, cost, values, ready)

    def _having(self, entries: Sequence[Entry], level: int) -> dict[str, list[Entry]]:
        having: dict[str, list[Entry]] = defaultdict(list)
        for entry in entries:
            if value := self._described.about(entry.id).levels[level]:
                having[value].append(entry)
        return having


def _confusion(vectors: Vectors, groups: Groups) -> float:
    """How often a thing is closer to another group's middle than to its own. A stand-in for misses."""
    numbers, groups = np.unique(groups, return_inverse=True)
    sums = np.stack([vectors[groups == g].sum(axis=0) for g in range(len(numbers))])
    centers = sums / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-12)
    scores = vectors @ centers.T
    # A thing must not vouch for its own group, or groups of one would look perfect.
    rows = np.arange(len(vectors))
    own = sums[groups] - vectors
    own /= np.maximum(np.linalg.norm(own, axis=1, keepdims=True), 1e-12)
    scores[rows, groups] = (vectors * own).sum(axis=1)
    return float((scores.argmax(axis=1) != groups).mean())


def _stand_in(value: str, entries: Sequence[Entry]) -> Entry:
    """A descriptor dressed as an entry, so that it can be filed like one."""
    names = ", ".join(entry.name for entry in entries[:4])
    size = f"{len(entries)} thing{'s' if len(entries) > 1 else ''}, such as {names}"
    return Entry(value, value, size, (value,), size)
