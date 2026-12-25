"""The ways someone can go about it: search and search again, follow a menu, or both on one screen."""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from tekmor.items import Entry
from tekmor.menu import Category
from tekmor_bench.finders import COST, MAX_MOVES, Finder, find
from tekmor_bench.goals import Goal
from tekmor_bench.typist import Typist

PATIENCE = 2
"""Wrong items that people open before they try something else."""
MOST_SEARCHES = 4


@dataclass(frozen=True)
class Try:
    """One person, one need, one way of looking."""

    item: str
    need: str
    typed: tuple[str, ...]
    """Everything they typed. Only words after the first are counted as rewording."""
    found: bool
    effort: float
    """Without any charge for typing."""

    @property
    def rewordings(self) -> int:
        return max(0, len(self.typed) - 1)


Walk = Callable[[Goal, str], Try]
"""From a need and the first words typed for it."""
Search = Callable[[str], Sequence[Entry]]


def search_walk(goal: Goal, first: str, search: Search, finder: Finder, typist: Typist) -> Try:
    """Type, read the results, open up to two that turn out wrong, then think of other words."""
    shuffler = random.Random(goal.text)
    tried: set[str] = set()

    def look(words: str) -> tuple[bool, float]:
        options = [entry for entry in search(words) if entry.id not in tried]
        shuffler.shuffle(options)
        spent = COST.opening(len(options))
        for _ in range(PATIENCE):
            pick = finder.choose(goal.text, options, "None of these") if options else None
            if pick is None:
                break
            if pick.id in goal.answers:
                return True, spent
            spent += COST.back_cost
            tried.add(pick.id)
            options = [option for option in options if option.id != pick.id]
        return False, spent

    return _rewording(goal, first, look, typist)


def screen_walk(
    goal: Goal, first: str, opens: Callable[[str], Category], finder: Finder, typist: Typist
) -> Try:
    """Type, look around the screen and its branches, and type other words if it is not there.

    They may reword as often as people who search, and open as many wrong items before they do.
    """
    tried: set[str] = set()

    def look(words: str) -> tuple[bool, float]:
        visit = find(
            goal.text,
            goal.answers,
            opens(words),
            finder,
            seed=goal.text,
            patience=PATIENCE,
            leave="Type other words",
            known=tried,
        )
        tried.update(visit.wrong)
        return visit.found, visit.spent

    return _rewording(goal, first, look, typist)


def menu_walk(goal: Goal, top: Category, finder: Finder) -> Try:
    """Follow the menu, without typing anything."""
    visit = find(goal.text, goal.answers, top, finder, seed=goal.text, patience=PATIENCE)
    return Try(goal.item, goal.text, (), visit.found, visit.effort)


def _rewording(
    goal: Goal, first: str, look: Callable[[str], tuple[bool, float]], typist: Typist
) -> Try:
    """Look with one wording after another, until it is found or no new words come to mind.

    ``look`` says whether it was found, and the effort spent.
    """
    typed, spent = [first], 0.0
    while True:
        found, effort = look(typed[-1])
        spent += effort
        if found:
            return Try(goal.item, goal.text, tuple(typed), True, spent)
        words = typist.again(goal.text, typed) if len(typed) < MOST_SEARCHES else ""
        if not words:
            gave_up = max(spent, COST.giving_up(MAX_MOVES))
            return Try(goal.item, goal.text, tuple(typed), False, gave_up)
        typed.append(words)
