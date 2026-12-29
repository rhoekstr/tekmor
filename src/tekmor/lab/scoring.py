"""Score a menu: is the right thing on the screen, and do people find it?"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import fmean, quantiles

from tekmor.errors import CatalogError
from tekmor.lab.cases import Case
from tekmor.lab.people import ModelFinder, find
from tekmor.menu import Category
from tekmor.models import LanguageModel
from tekmor.screens import Layout
from tekmor.view import Readable

FIRST = "right thing first"
RESULTS = "in the results"
CLICK = "on the screen or one click away"
SEARCHED = "found with one search"
READ = "lines read, one search"
BROWSED = "found by browsing"
BROWSING = "effort, browsing"
COUNTED = (READ, BROWSING)
"""Measures in lines, where less is better. The others are shares of people."""
PATIENCE = 2
"""Wrong items that people open before they give up."""
SEED = 20261224


@dataclass(frozen=True, eq=False)
class Score:
    """How a menu did. ``print`` it, or put it ``against`` another menu's score."""

    cases: tuple[Case, ...]
    values: Mapping[str, tuple[float, ...]]
    """For each measure, a value for every case, and NaN for those it was not tried on."""

    def __getitem__(self, measure: str) -> float:
        """The average of one measure."""
        return fmean(_tried(self.values[measure]))

    def __str__(self) -> str:
        return "\n".join(
            f"{name:32} {_said(name, self[name])}   {len(_tried(tried))} cases"
            for name, tried in self.values.items()
        )

    def against(self, other: Score) -> str:
        """The difference with another score on the same cases, and the range that luck in the cases
        could explain (95%). A range on one side of zero is a real difference on cases like these.

        A menu built again from the same items comes out a little different too, which no range here
        shows. Compare several builds before trusting a small difference.
        """
        if self.cases != other.cases:
            raise ValueError("Only scores on the same cases can be compared.")
        lines, chance = [], random.Random(SEED)
        for name, mine in self.values.items():
            theirs = other.values.get(name, ())
            change = _tried([a - b for a, b in zip(mine, theirs, strict=False)])
            if not change:
                continue
            again = [fmean(chance.choices(change, k=len(change))) for _ in range(2_000)]
            low, *_, high = quantiles(again, n=40)  # The middle 95% lies between these.
            unit = 1 if name in COUNTED else 100
            said = f"{unit * fmean(change):+.1f} [{unit * low:+.1f}, {unit * high:+.1f}]"
            lines.append(f"{name:32} {said}")
        return "\n".join(lines)


def score(
    menu: Readable,
    cases: Sequence[Case],
    *,
    layout: Layout | None = None,
    llm: LanguageModel | None = None,
    people: int = 100,
    workers: int = 8,
) -> Score:
    """Try every search of every case on the screen that ``layout`` gives.

    That asks no model. With an ``llm``, it also plays up to ``people`` people. Each has one case,
    types one of its searches and looks around the screen, then looks for the same thing in the menu
    without typing. Each asks the model a handful of short questions. They choose from what a person
    would see, and never learn the answer.
    """
    if not cases:
        raise CatalogError("There is nothing to score without cases.")
    layout, cases = layout or Layout(), tuple(cases)
    wanted = [_entries(menu, case) for case in cases]

    def hits(number: int) -> list[float]:
        tries = [_hits(menu, typed, layout, wanted[number]) for typed in cases[number].typed]
        return [fmean(one) for one in zip(*tries, strict=True)]

    rows = [hits(number) for number in range(len(cases))]
    values = dict(zip((FIRST, RESULTS, CLICK), zip(*rows, strict=True), strict=True))
    if llm is not None:
        finder, chance = ModelFinder(llm), random.Random(SEED)
        chosen = sorted(chance.sample(range(len(cases)), min(people, len(cases))))
        typed = [chance.choice(cases[number].typed) for number in chosen]

        def walk(number: int, words: str) -> list[float]:
            return _walks(menu, cases[number].need, words, layout, wanted[number], finder)

        with ThreadPoolExecutor(workers) as pool:
            walked = dict(zip(chosen, pool.map(walk, chosen, typed), strict=True))
        rows = [walked.get(number, [math.nan] * 4) for number in range(len(cases))]
        values |= zip((SEARCHED, READ, BROWSED, BROWSING), zip(*rows, strict=True), strict=True)
    return Score(cases, values)


def _tried(values: Sequence[float]) -> list[float]:
    """The values of the cases this was tried on."""
    return [value for value in values if math.isfinite(value)]


def _entries(menu: Readable, case: Case) -> frozenset[str]:
    """The entries that hold the answers. Several variants can be one entry."""
    entry_of = menu.top.by_item()
    if lost := sorted(set(case.answers) - entry_of.keys()):
        raise CatalogError(f"The answers to {case.typed[0]!r} are not in the menu: {lost[:3]}.")
    return frozenset(entry_of[key].id for key in case.answers)


def _screen(menu: Readable, typed: str, layout: Layout) -> Category:
    return Category("screen", "Screen", menu.screen(typed, layout).options)


def _hits(
    menu: Readable, typed: str, layout: Layout, wanted: frozenset[str]
) -> tuple[bool, bool, bool]:
    """Whether the right thing is the first result, any result, or listed one click away at most."""
    options = _screen(menu, typed, layout).options
    results = [option.id in wanted for option in options if not isinstance(option, Category)]
    listed = [
        o.id in wanted for menu in options if isinstance(menu, Category) for o in menu.options
    ]
    return any(results[:1]), any(results), any(results) or any(listed)


def _walks(
    menu: Readable,
    need: str,
    typed: str,
    layout: Layout,
    wanted: frozenset[str],
    finder: ModelFinder,
) -> list[float]:
    screen = _screen(menu, typed, layout)
    leave = "Type other words"
    one = find(need, wanted, screen, finder, seed=need, patience=PATIENCE, leave=leave)
    two = find(need, wanted, menu.top, finder, seed=need, patience=PATIENCE)
    if need in finder.refused:  # The model would not play this person, which says nothing.
        return [float("nan")] * 4
    return [one.found, one.spent, two.found, two.effort]


def _said(name: str, value: float) -> str:
    return f"{value:5.0f}" if name in COUNTED else f"{value:5.0%}"
