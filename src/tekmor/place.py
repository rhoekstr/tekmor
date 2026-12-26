"""Open a menu at the best place for a person: likely items, and the branches most likely to hold the rest."""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from tekmor.branches import depth
from tekmor.effort import EffortModel, MenuSizer
from tekmor.items import Entry
from tekmor.language import ENGLISH, Language
from tekmor.likes import strengths
from tekmor.memory import Memory
from tekmor.menu import Category, Option
from tekmor.vectors import Embed, Vectors
from tekmor.wordsearch import Scores, WordIndex


class Placer:
    """Fills a start screen one line at a time, each with the option that saves the most effort.

    ``nearby`` holds more words for each entry, and ``memory`` knows what others opened.
    """

    MEANING, WORDS, VISITS, LIKES = 15.0, 3.0, 8.0, 2.0
    """What each counts for: closeness in meaning, words in common, what others opened, and what a
    recommender says this person likes."""

    DOUBT = 0.8
    """How far to distrust closeness in meaning when what was typed shares no word with anything.
    In tests the right item was then among the 20 closest one time in five."""

    SURE = 0.5
    """The share of earlier visits that makes up for words nothing here shares."""

    MISS_RATE = 0.5
    """How often a person picks the wrong option of a start screen."""

    FADE = 0.4
    """How much each fact about a person counts, next to the one before it."""

    SHORTEST, LONGEST = 5, 20
    """Lines on a start screen, with the last one, which opens the whole menu."""

    MOVES = 15
    """After this many, a person has given up."""

    def __init__(
        self,
        top: Category,
        embed: Embed,
        *,
        effort: EffortModel | None = None,
        nearby: Mapping[str, Sequence[str]] | None = None,
        memory: Memory | None = None,
        language: Language = ENGLISH,
    ):
        self._top = top
        self._embed = embed
        self._language = language
        self._memory = memory or Memory(embed)
        self._entries = top.distinct()
        self._vectors = embed([entry.embedded for entry in self._entries])
        more = nearby or {}
        self._words = WordIndex(
            [f"{e.embedded}. {'; '.join(more.get(e.id, ()))}" for e in self._entries],
            language.counted,
        )
        row = {entry.id: n for n, entry in enumerate(self._entries)}
        self._row_of_item = {key: row[entry.id] for key, entry in top.by_item().items()}
        self._branches = _shown_alone(top)
        self._row_of = {branch.id: n for n, branch in enumerate(self._branches)}
        self._inside = _Inside(
            [{row[entry.id] for entry in branch.entries()} for branch in self._branches]
        )
        effort = effort or EffortModel()
        # The rate was chosen for the start screen with one opening lost for each miss.
        sizer = MenuSizer(effort, self.MISS_RATE, lost=1.0)
        # A line that helps saves going through the whole menu, so it must help this often to be read.
        self._least = effort.read_cost / max(sizer.cost(self.size), 1.0)
        # How much of the effort of a fruitless visit is saved when the item is in this branch.
        lost = effort.giving_up(self.MOVES)
        self._worth = np.array(
            [
                max(0.0, 1 - sizer.cost(size) / lost) * (1 - self.MISS_RATE) ** depth(branch)
                for branch, size in zip(self._branches, self._inside.sizes, strict=True)
            ]
        )

    def chances(self, *texts: str, likes: Mapping[str, float] | None = None) -> NDArray[np.float64]:
        """How likely each entry is to be the one wanted. The first text counts most.

        ``likes`` are a recommender's scores. With no text they decide alone, and with neither, all
        are equally likely.
        """
        if not self.size:
            return np.zeros(0)
        liked = self.LIKES * strengths(likes or {}, self._row_of_item, self.size)
        anyway = _shared_out(liked)
        if not texts:
            return anyway
        pull, sure = self._pull(texts)
        chances = _shared_out(pull + liked)
        # When it could be anything, the main headings are worth more than the least bad matches.
        return chances if sure else (1 - self.DOUBT) * chances + self.DOUBT * anyway

    def ordered(
        self, entries: Sequence[Entry], texts: Sequence[str], likes: Mapping[str, float]
    ) -> tuple[Entry, ...]:
        """These entries, the likeliest first. They stay as they are when nothing tells them apart.

        Only how they compare with each other counts, so a recommender may score these alone.
        """
        place = {key: n for n, entry in enumerate(entries) for key in (entry.id, *entry.item_ids)}
        pull = self.LIKES * strengths(likes, place, len(entries))
        if texts:
            pull += self._pull(texts)[0][[self._row_of_item[entry.id] for entry in entries]]
        return tuple(entries[int(n)] for n in np.argsort(-pull, kind="stable"))

    def _pull(self, texts: Sequence[str]) -> tuple[NDArray[np.float64], bool]:
        """How strongly these texts point to each entry, and whether they really match any."""
        weights = [self.FADE**place for place in range(len(texts))]
        shares = np.asarray(weights, dtype=np.float64) / sum(weights)
        vectors = self._embed(list(texts))
        closeness = (self._vectors @ vectors.T).astype(np.float64) @ shares
        shared = sum(
            (
                share * _full_scale(self._words.scores(text))
                for text, share in zip(texts, shares, strict=True)
            ),
            np.zeros(self.size),
        )
        learned = sum(
            (share * self._opened(vector) for vector, share in zip(vectors, shares, strict=True)),
            np.zeros(self.size),
        )
        pull = self.MEANING * closeness + self.WORDS * shared + self.VISITS * learned
        return pull, bool(shared.any() or learned.max() >= self.SURE)

    def likes_any(self, likes: Mapping[str, float]) -> bool:
        """Whether a recommender had something to say about anything here."""
        return bool(strengths(likes, self._row_of_item, self.size).any())

    def knows(self, text: str) -> bool:
        """Whether anything here shares a word with this text, or others found something with it."""
        return bool(
            self._words.scores(text).any()
            or self._opened(self._embed([text])[0]).max(initial=0.0) >= self.SURE
        )

    def _opened(self, vector: Vectors) -> NDArray[np.float64]:
        """For each entry, how often people who typed something like this opened it."""
        return self._memory.shares(vector, self._row_of_item, self.size)

    def search(
        self, text: str, limit: int, likes: Mapping[str, float] | None = None
    ) -> tuple[Entry, ...]:
        """The likeliest entries as a flat list, best first."""
        return self.closest(self.chances(text, likes=likes), limit)

    @property
    def size(self) -> int:
        return len(self._entries)

    def within(self, branches: Sequence[str]) -> NDArray[np.float64]:
        """1 for each entry that sits below any of these branches, otherwise 0."""
        found = np.zeros(self.size)
        for key in branches:
            if key in self._row_of:
                found[self._inside.rows(self._row_of[key])] = 1.0
        return found

    def closest(self, chances: NDArray[np.float64], limit: int) -> tuple[Entry, ...]:
        """The likeliest entries, best first."""
        best = np.argsort(-chances, kind="stable")[:limit]
        return tuple(self._entries[int(i)] for i in best)

    def branches(self, chances: NDArray[np.float64], count: int) -> tuple[Category, ...]:
        """The branches that save the most effort when entries are wanted this often, each chosen
        for what those before it do not hold."""
        unmet = chances.copy()
        worth = self._worth.copy()
        picked: list[Category] = []
        while len(picked) < min(count, len(worth)):
            gains = worth * self._inside.sums(unmet)
            branch = int(gains.argmax())
            if gains[branch] <= 0:
                break
            picked.append(self._branches[branch])
            worth[branch] = 0
            unmet[self._inside.rows(branch)] *= 1 - self._worth[branch]
        return tuple(picked)

    def _everything(self) -> Category:
        return Category(self._top.id, self._language.everything, self._top.options)

    def screen(self, chances: NDArray[np.float64]) -> Category:
        """The start screen that saves the most effort when entries are wanted this often.

        It is short when a few lines are likely to be enough, and longer when much is possible. Its
        last option is always the whole menu.
        """
        if not self.size:
            return Category("start", "Start", (self._everything(),))
        unmet = chances.copy()
        items: list[Entry] = []
        branches: list[Option] = []
        worth = self._worth.copy()
        for _ in range(self.LONGEST - 1):
            best_item = int(unmet.argmax())
            gains = worth * self._inside.sums(unmet)
            best_branch = int(gains.argmax()) if len(gains) else -1
            best = max(float(unmet[best_item]), float(gains.max(initial=0.0)))
            if best < self._least and len(items) + len(branches) >= self.SHORTEST:
                break
            if best_branch >= 0 and gains[best_branch] > unmet[best_item]:
                branches.append(self._branches[best_branch])
                worth[best_branch] = 0
                # People do not always choose the right branch, so part of the chance stays unmet.
                unmet[self._inside.rows(best_branch)] *= 1 - self._worth[best_branch]
            elif unmet[best_item] > 0:
                items.append(self._entries[best_item])
                unmet[best_item] = 0
            else:
                break
        return Category("start", "Start", (*items, *branches, self._everything()))


class _Inside:
    """Which entries are below each branch. A full table would be nearly all zeros, and very large."""

    def __init__(self, found: Sequence[Set[int]]):
        self.sizes = [len(rows) for rows in found]
        self._ends = np.cumsum([0, *self.sizes])
        self._rows = np.array([row for rows in found for row in sorted(rows)], dtype=np.int64)
        self._branch = np.repeat(np.arange(len(found)), self.sizes)

    def rows(self, branch: int) -> NDArray[np.int64]:
        return self._rows[self._ends[branch] : self._ends[branch + 1]]

    def sums(self, values: NDArray[np.float64]) -> NDArray[np.float64]:
        """For each branch, the total of its entries' values."""
        totals = np.bincount(self._branch, values[self._rows], len(self.sizes))
        return totals.astype(np.float64, copy=False)


def _shared_out(pull: NDArray[np.float64]) -> NDArray[np.float64]:
    """Chances that add up to one. An entry pulled one further is 2.7 times as likely."""
    odds = np.exp(pull - pull.max())
    return np.asarray(odds / odds.sum(), dtype=np.float64)


def _full_scale(scores: Scores) -> Scores:
    """From 0 to 1, where 1 is the best match for this text."""
    best = scores.max(initial=0.0)
    return scores / best if best > 0 else scores


def _shown_alone(top: Category) -> list[Category]:
    """Every heading that makes sense alone, each with the one above it, as it may need its path."""
    branches: list[Category] = []

    def walk(category: Category, above: str) -> None:
        for option in category.options:
            if isinstance(option, Category):
                if not option.step:
                    branches.append(replace(option, under=above))
                # A stretch of the alphabet says nothing, but the branch it belongs to does.
                walk(option, above if option.step and category is not top else option.title)

    walk(top, "")
    return branches
