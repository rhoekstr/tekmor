"""Build a menu from a catalog."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np

from tekmor.effort import EffortModel, MenuSizer
from tekmor.filing import NOWHERE, Filer
from tekmor.items import Entry
from tekmor.language import ENGLISH
from tekmor.mend import Mender
from tekmor.menu import MIN_CATEGORY_SIZE, ODD, ROOT, Category, Option, rule_breaks
from tekmor.split import Groups, absorb_small, nearest_with_room, room_for, split
from tekmor.titles import Titler
from tekmor.vectors import Embed, Vectors


class Fitter:
    """Splits, titles and repairs one menu at a time, from the top down.

    A ``filer`` decides where each item goes, and the split only gives it a rough first look. A
    ``mender`` then fixes headings that do not cover what is under them. Without a ``filer`` items
    move towards the titles that people will read.

    With ``multiple_homes`` an item goes in a second category too when the ``filer`` says that many
    people would look there.
    """

    STRAYS_ALLOWED = 0.05
    """When titles send more of the items elsewhere than this, they are written again."""

    SLACK = 1.6
    """How much larger than an even share a category may be, before the ``filer`` sees it."""

    PULL = 0.5
    """How much an item's place depends on the titles, against how much on the items around it."""

    ROUNDS = 3
    """How often titles and places are reconsidered without a ``filer``."""

    def __init__(
        self,
        embed: Embed,
        titler: Titler,
        *,
        filer: Filer | None = None,
        mender: Mender | None = None,
        effort: EffortModel | None = None,
        multiple_homes: bool = False,
        other: str = ENGLISH.other,
    ):
        self._other = other
        self._embed = embed
        self._titler = titler
        self._filer = filer
        self._mender = mender
        self._sizer = MenuSizer(effort or EffortModel())
        self._multiple_homes = multiple_homes
        self._in_two: set[str] = set()

    def fit(self, entries: Sequence[Entry]) -> Category:
        self._embed([entry.embedded for entry in entries])  # All at once is quicker.
        self._in_two = set()
        top = Category(ROOT, "Top", self._options(ROOT, list(entries), ()))
        broken = rule_breaks(top, entries, max_homes=2 if self._multiple_homes else 1)
        if broken.total():
            raise AssertionError(f"The menu breaks its own rules: {broken}")
        return top

    def _options(
        self, place: str, entries: list[Entry], above: tuple[str, ...]
    ) -> tuple[Option, ...]:
        ways = self._sizer.ways(len(entries))
        if ways < 2 and place == ROOT:
            # Search shows headings beside its results, so a small catalog needs them too.
            ways = replace(self._sizer, lost=1.0).ways(len(entries))
        if ways < 2:
            return tuple(entries)
        members, titles, odd = self._divide(entries, ways, above)
        if len(members) < (2 if place == ROOT else MIN_CATEGORY_SIZE):
            return tuple(entries)

        def branch(n: int) -> Category:
            key = _key(place, n)
            title = titles[n - 1]
            return Category(key, title, self._options(key, members[n - 1], (*above, title)))

        numbers = range(1, len(members) + 1)
        if self._filer:  # Its answers take time, so the branches need not wait for each other.
            with ThreadPoolExecutor(len(members)) as pool:
                branches = tuple(pool.map(branch, numbers))
        else:
            branches = tuple(branch(n) for n in numbers)
        # Whatever fits under no heading is shown by its own name, or under "Other" when there is more.
        if len(odd) < MIN_CATEGORY_SIZE:
            return (*branches, *odd)
        key, title = _key(place, ODD), self._other
        return (*branches, Category(key, title, self._options(key, odd, (*above, title))))

    def _divide(
        self, entries: list[Entry], ways: int, above: tuple[str, ...]
    ) -> tuple[list[list[Entry]], list[str], list[Entry]]:
        """What goes under each heading, the headings, and the entries that fit under none."""
        vectors = self._embed([entry.embedded for entry in entries])
        groups = split(vectors, ways, slack=self.SLACK)
        if self._filer is None:
            return *self._draw_to_titles(entries, groups, vectors), []
        members = self._refile(entries, groups, vectors, above)
        members, titles, drawn = self._follow_titles(entries, members, vectors, above)
        if len(members) < MIN_CATEGORY_SIZE:
            # Too few categories to make a menu, so keep the rough split and title that.
            members = _members(entries, groups)
            titles, drawn = self._titler.titles(members, above=above), None
        odd: list[Entry] = []
        if self._mender:
            titles, members, odd = self._mender.mend(titles, members, above, drawn)
        if self._multiple_homes:
            self._add_second_homes(members, titles, above)
        return members, titles, odd

    def _draw_to_titles(
        self, entries: Sequence[Entry], groups: Groups, vectors: Vectors
    ) -> tuple[list[list[Entry]], list[str]]:
        """Move items to where the titles draw them, because titles are what a person follows."""
        members = _members(entries, groups)
        titles = self._titler.titles(members)
        for _ in range(self.ROUNDS):
            centers = _middles(vectors, groups)
            scores = (1 - self.PULL) * (vectors @ centers.T) + self.PULL * (
                vectors @ self._embed(titles).T
            )
            # Things that are much alike can leave fewer groups than planned, so each needs more room.
            room = room_for(len(entries), len(members), self.SLACK)
            moved = absorb_small(nearest_with_room(scores, room), scores)
            if np.array_equal(np.unique(groups, return_inverse=True)[1], moved):
                break
            groups = moved
            members = _members(entries, groups)
            titles = self._titler.titles(members)
        return members, titles

    def _refile(
        self,
        entries: Sequence[Entry],
        groups: Groups,
        vectors: Vectors,
        above: tuple[str, ...],
    ) -> list[list[Entry]]:
        """Let the filer decide. Items it finds no home for join the category closest in meaning."""
        assert self._filer is not None
        rough = _members(entries, groups)
        filed = self._filer.file(rough, above)
        chosen = np.array([filed[entry.id] for entry in entries], dtype=np.int64)
        used = np.unique(chosen[chosen >= 0])
        if len(used) < 2:
            return rough
        scores = vectors @ _middles(vectors, chosen, used).T
        refiled = np.where(
            chosen >= 0, np.searchsorted(used, np.maximum(chosen, 0)), scores.argmax(axis=1)
        )
        return _members(entries, absorb_small(refiled.astype(np.int64), scores))

    def _follow_titles(
        self,
        entries: Sequence[Entry],
        members: list[list[Entry]],
        vectors: Vectors,
        above: tuple[str, ...],
    ) -> tuple[list[list[Entry]], list[str], dict[str, int] | None]:
        """Test titles by filing every item from the titles alone, and rewrite those that mislead.

        Items that still go elsewhere are moved there, because that is where people will look. Where
        the titles that are kept draw each entry comes back too, unless it was not tested.
        """
        assert self._filer is not None
        titles = self._titler.titles(members, above=above)
        if len(members) < 2:
            return members, titles, None
        home = {entry.id: n for n, group in enumerate(members) for entry in group}
        drawn, strays = self._strays(titles, entries, home, above)
        if len(strays) > self.STRAYS_ALLOWED * len(entries):
            again = self._titler.titles(members, titles, strays, above)
            drawn_again, strays_again = self._strays(again, entries, home, above)
            if len(strays_again) < len(strays):
                titles, drawn = again, drawn_again
        groups = np.array(
            [drawn[e.id] if drawn[e.id] >= 0 else home[e.id] for e in entries], dtype=np.int64
        )
        place = {entry.id: row for row, entry in enumerate(entries)}
        centers = np.stack(
            [vectors[[place[e.id] for e in group]].mean(axis=0) for group in members]
        )
        groups = absorb_small(groups, vectors @ centers.T)
        used = [int(n) for n in np.unique(groups)]
        if len(used) < 2:
            return members, titles, drawn
        number = {old: new for new, old in enumerate(used)}
        drawn = {key: number.get(old, NOWHERE) for key, old in drawn.items()}
        return _members(entries, groups), [titles[old] for old in used], drawn

    def _strays(
        self,
        titles: Sequence[str],
        entries: Sequence[Entry],
        home: dict[str, int],
        above: tuple[str, ...],
    ) -> tuple[dict[str, int], list[tuple[Entry, int, int]]]:
        assert self._filer is not None
        drawn = self._filer.follow(titles, entries, above)
        wrong = [(e, home[e.id], drawn[e.id]) for e in entries]
        return drawn, [(e, was, went) for e, was, went in wrong if went >= 0 and went != was]

    def _add_second_homes(
        self, members: list[list[Entry]], titles: Sequence[str], above: tuple[str, ...]
    ) -> None:
        """Repeat an entry where the filer says many people would also look."""
        assert self._filer is not None
        home = {entry.id: n for n, group in enumerate(members) for entry in group}
        everything = [entry for group in members for entry in group]
        free = [entry for entry in everything if entry.id not in self._in_two]
        if free and len(members) > 1:
            second = self._filer.also(titles, free, home, above)
            if self._mender:
                second = self._mender.honest(titles, free, second, above)
            for entry in free:
                if entry.id in second:
                    members[second[entry.id]].append(entry)
                    self._in_two.add(entry.id)


def _key(place: str, name: int | str) -> str:
    """The ID of a category inside another one."""
    return f"{place}{name}" if place == ROOT else f"{place}.{name}"


def _middles(vectors: Vectors, groups: Groups, numbers: Groups | None = None) -> Vectors:
    """The middle of each group, as a unit vector. ``numbers`` leaves out the other groups."""
    numbers = np.unique(groups) if numbers is None else numbers
    middles = np.stack([vectors[groups == number].mean(axis=0) for number in numbers])
    lengths = np.linalg.norm(middles, axis=1, keepdims=True)
    return np.asarray(middles / np.maximum(lengths, 1e-12), dtype=np.float32)


def _members(entries: Sequence[Entry], groups: Groups) -> list[list[Entry]]:
    return [[entries[int(i)] for i in np.flatnonzero(groups == g)] for g in np.unique(groups)]
