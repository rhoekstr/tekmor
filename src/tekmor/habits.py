"""More homes for popular things that many people first look for somewhere else."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from tekmor.branches import places
from tekmor.effort import EffortModel
from tekmor.items import Entry
from tekmor.menu import MIN_CATEGORY_SIZE, Category, Option
from tekmor.tuning import Tuning
from tekmor.visits import Visit


@dataclass(frozen=True)
class Move:
    """An entry that people have earned better homes for."""

    entry: str
    to: tuple[str, ...]
    """The categories to add it to, the one where most people look first."""
    out_of: tuple[str, ...] = ()
    """The categories it leaves, because hardly anyone looks there."""


class Habits:
    """Learns where people look first, from visits that name the categories they opened.

    How the menu was organized stands unless the evidence against it is more than luck. So an entry
    gets a home where people look only when all of this holds:

    - It is popular: at least ``tuning.people`` people browsed to it, those who went straight to it included.
    - The habit is real: even at the low end of what the visits allow, ``tuning.share`` of those
      people looked in the same other category first.
    - It pays: the steps it saves them outweigh one more line for everyone who opens that category.

    There is no limit to the homes of an entry. One that gets a new home gives up those of several
    where fewer than ``tuning.share`` of the people look.
    """

    CERTAINTY = 1.96
    """How many standard errors to allow for luck. This many is 95% sure."""

    def __init__(self, visits: Iterable[Visit], effort: EffortModel, tuning: Tuning | None = None):
        self._tuning = tuning or Tuning()
        self._visits = tuple(visits)
        self._effort = effort

    def moves(self, top: Category) -> tuple[Move, ...]:
        """What the visits say should stand somewhere else as well, or instead."""
        homes = places(top)
        opened, first = self._looks(top, homes)
        left = {category.id: len(category.options) for category in top.categories()}
        found = []
        for entry_id, looks in sorted(first.items()):
            total = looks.total()
            if total < self._tuning.people:
                continue
            now = homes[entry_id]
            wrong_turn = self._effort.back_cost + self._effort.opening(len(now[0].options))
            at_home = {home.id for home in now}
            to = tuple(
                place
                for place, people in looks.most_common()
                if place not in at_home
                and self._at_least(people, total) >= self._tuning.share
                and people * wrong_turn > opened[place] * self._effort.read_cost
            )
            if not to:
                continue
            out_of = []
            for home in now if len(now) > 1 else ():
                if (
                    looks[home.id] < self._tuning.share * total
                    and left[home.id] > MIN_CATEGORY_SIZE
                ):
                    left[home.id] -= 1
                    out_of.append(home.id)
            found.append(Move(entry_id, to, tuple(out_of)))
        return tuple(found)

    def _looks(
        self, top: Category, homes: Mapping[str, Sequence[Category]]
    ) -> tuple[Counter[str], dict[str, Counter[str]]]:
        """How many people opened each category, and for each entry where they looked first."""
        shelves = _shelves(top)
        entry_of = top.by_item()
        opened: Counter[str] = Counter()
        first: dict[str, Counter[str]] = defaultdict(Counter)
        for visit in self._visits:
            passed = [key for key in visit.chosen if key in shelves]
            opened.update(set(passed))
            entry = entry_of.get(visit.found or "")
            if entry is None:
                continue
            at_home = {home.id for home in homes[entry.id]}
            # People pass through a menu that holds other menus, so one tells something only when
            # they opened nothing else.
            looked = passed or [key for key in visit.chosen if key in at_home]
            straight = visit.chosen and {*visit.chosen} <= {visit.found, entry.id}
            if looked:
                first[entry.id][looked[0]] += 1
            elif straight and top.id in at_home and not visit.context:
                # It stands in the first menu, so nothing had to be opened to get there.
                first[entry.id][top.id] += 1
        return opened, first

    def _at_least(self, count: int, total: int) -> float:
        """The lowest share that this many out of ``total`` still allows (Wilson's lower bound)."""
        z, share = self.CERTAINTY, count / total
        spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
        return (share + z * z / (2 * total) - spread) / (1 + z * z / total)


def give(top: Category, moves: Iterable[Move]) -> Category:
    """The same menu after these moves."""
    entries = {entry.id: entry for entry in top.entries()}
    arriving: dict[str, list[Option]] = defaultdict(list)
    leaving: set[tuple[str, str]] = set()
    for move in moves:
        for place in move.to:
            arriving[place].append(entries[move.entry])
        leaving |= {(place, move.entry) for place in move.out_of}

    def rebuild(category: Category) -> Category:
        inside = (
            rebuild(option) if isinstance(option, Category) else option
            for option in category.options
            if (category.id, option.id) not in leaving
        )
        return replace(category, options=(*inside, *arriving.get(category.id, ())))

    return rebuild(top) if arriving else top


def _shelves(top: Category) -> set[str]:
    """The categories at the end of a branch.

    One that also holds other categories says nothing, because people pass through it on their way.
    """
    return {
        category.id
        for category in top.categories()
        if category is not top and all(isinstance(o, Entry) for o in category.options)
    }
