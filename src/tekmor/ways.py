"""The other ways people look for things, besides the kind of thing it is.

One person wants a book about whales, and another wants whatever Jane Austen wrote. Both look for the
same book. A way is anything that every thing has a value for: something the owner recorded, such as an
author, or something the descriptions say, such as what it is used for.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from urllib.parse import unquote

from tekmor.described import Described
from tekmor.items import Entry, Item
from tekmor.language import ENGLISH, Language
from tekmor.menu import LARGEST_MENU, MIN_CATEGORY_SIZE, Category, Option
from tekmor.vectors import Embed

COMFORTABLE = 14
"""Lines in one stretch of the alphabet."""
KEY = "menu:by-"
FIELD, LEVEL = "field:", "level:"
STRETCH = "/from:"
"""Comes before the name that a stretch of the alphabet starts from, in the ID of that stretch."""
KEPT_ASIDE = frozenset({"hint", "category"})
"""Fields that already have a job of their own."""


@dataclass(frozen=True)
class Way:
    """One way people look, and the headings it had when the menu was made."""

    title: str
    source: str
    """The owner's field or the level of the descriptions that its values come from."""
    share: float
    """How many people out of all would start this way, from 0 to 1."""
    headings: tuple[str, ...]
    by_name: bool
    """Whether people know the exact value and look it up in the alphabet, as they do with authors."""
    judged: float
    """The share before visits corrected it. A retrain without a model starts from this again, so
    that no visit counts twice."""
    menus: tuple[str, ...] = ()
    """The IDs of the categories in its branch, as planned when the menu was made."""

    @property
    def id(self) -> str:
        return branch_id(self.source)


def branch_id(source: str) -> str:
    """The ID of the branch for this source. Those of everything in it start with it and a slash."""
    kind, _, name = source.partition(":")
    return f"{KEY}{kind}:{_safe(name)}"


def sources_of(items: Sequence[Item], described: Described | None) -> list[str]:
    """Everything that could be a way to look."""
    fields = {name for item in items for name in item.fields} - KEPT_ASIDE
    # The first two levels are the ones the main menu is built from.
    levels = range(2, len(described.levels) if described else 0)
    return [*(f"{FIELD}{name}" for name in sorted(fields)), *(f"{LEVEL}{n}" for n in levels)]


def raw(
    source: str,
    items: Sequence[Item],
    described: Described | None,
    language: Language = ENGLISH,
) -> dict[str, str]:
    """The value of every entry that has one. What the owner recorded is taken as it is. What a model
    wrote must be short enough for a heading."""
    found: dict[str, str] = {}
    if source.startswith(FIELD):
        for item in items:
            if value := item.fields.get(source.removeprefix(FIELD), "").strip():
                found.setdefault(item.variant_of or item.id, value)
    elif described is not None:
        level = int(source.removeprefix(LEVEL))
        for key, about in described.by_id.items():
            value = about.levels[level]
            if not language.says_nothing(value) and not language.name_problem(value):
                found[key] = value[0].upper() + value[1:]
    return found


def headings_of(
    way: Way,
    items: Sequence[Item],
    described: Described | None,
    embed: Embed,
    language: Language = ENGLISH,
) -> dict[str, str]:
    """The heading of every entry. A rare value goes under the heading closest to it in meaning.

    Names are never close to each other in meaning, so those stay as they are.
    """
    values = raw(way.source, items, described, language)
    if way.by_name or not way.headings:
        return values
    rare = sorted(set(values.values()) - set(way.headings))
    if rare:
        best = (embed(rare) @ embed(way.headings).T).argmax(axis=1)
        nearest = {value: way.headings[int(n)] for value, n in zip(rare, best, strict=True)}
        values = {key: nearest.get(value, value) for key, value in values.items()}
    return values


def branch(
    way: Way, values: Mapping[str, str], main: Category, language: Language = ENGLISH
) -> Category | None:
    """A branch such as "By Author", or nothing when none was planned or nothing is left in it.

    It has the categories that were planned when the menu was made, so new things never add any. A
    name that is no heading stands in the alphabet as the things themselves.
    """
    if not way.menus:
        return None
    made = _Branch(way, frozenset(way.menus)).built(values, main)
    return replace(made, title=language.by.format(way.title)) if made else None


def planned(way: Way, values: Mapping[str, str], main: Category) -> Way:
    """The way with the categories its branch gets, for what the menu holds now."""
    made = _Branch(way, None).built(values, main)
    ids = tuple(category.id for category in made.categories()) if made else ()
    return replace(way, menus=ids)


class _Branch:
    """Builds the branch of one way, with the categories in ``plan``, or freely without a plan."""

    def __init__(self, way: Way, plan: Set[str] | None):
        self._way = way
        self._plan = plan
        inner = (own.removeprefix(f"{way.id}/").partition("/") for own in plan or ())
        self._split = {f"{way.id}/{heading}" for heading, _, more in inner if more}
        """The headings that have headings of their own."""

    def built(self, values: Mapping[str, str], main: Category) -> Category | None:
        way = self._way
        sharing: dict[str, list[Entry]] = defaultdict(list)
        for entry in main.distinct():
            if value := values.get(entry.id):
                sharing[value].append(entry)
        lines: list[tuple[str, Option]] = []
        for value in sorted(sharing, key=lambda value: (value.casefold(), value)):
            group = sharing[value]
            key = f"{way.id}/{_safe(value)}"
            wanted = value in way.headings and len(group) >= MIN_CATEGORY_SIZE
            if self._has(key, wanted):
                lines.append((value, Category(key, value, self._inside(main, key, group))))
            else:
                lines += [(value, entry) for entry in group]
        headings = sum(isinstance(option, Category) for _, option in lines)
        if not lines or not self._has(way.id, headings >= MIN_CATEGORY_SIZE):
            return None
        return Category(way.id, way.title, self._alphabet(way.id, lines), step=True)

    def _has(self, key: str, wanted: bool) -> bool:
        """Whether there is such a category: as planned, or as wanted when nothing is planned yet."""
        return wanted if self._plan is None else key in self._plan

    def _inside(self, main: Category, key: str, group: Sequence[Entry]) -> tuple[Option, ...]:
        """What stands under one heading. A long list is split up the way the main menu does it."""
        whole = len(group) <= LARGEST_MENU if self._plan is None else key not in self._split
        if whole:
            return tuple(group)
        keep = {entry.id for entry in group}

        def prune(category: Category) -> tuple[Option, ...]:
            here = {entry.id: entry for entry in category.entries() if entry.id in keep}
            if self._plan is None and len(here) <= LARGEST_MENU:
                return tuple(here.values())
            branches: list[Category] = []
            loose: dict[str, Entry] = {}
            for option in category.options:
                if isinstance(option, Entry):
                    if option.id in keep:
                        loose[option.id] = option
                    continue
                inside = prune(option)
                own = f"{key}/{option.id}"
                if inside and self._has(own, len(inside) >= MIN_CATEGORY_SIZE):
                    branches.append(Category(own, option.title, inside, step=True))
                else:
                    branches += [o for o in inside if isinstance(o, Category)]
                    loose |= {o.id: o for o in inside if isinstance(o, Entry)}
            if self._plan is None and len(branches) == 1 and not loose:
                return branches[0].options
            return (*branches, *loose.values())

        return prune(main)

    def _alphabet(self, key: str, lines: Sequence[tuple[str, Option]]) -> tuple[Option, ...]:
        """The lines, in stretches of the alphabet when there are many. A stretch keeps the name it
        starts from, and its title says what is in it now."""
        start_of = f"{key}{STRETCH}"
        if self._plan is None:
            starts = _cuts([value for value, _ in lines])
        else:
            after = (own.removeprefix(start_of) for own in self._plan if own.startswith(start_of))
            starts = sorted(unquote(rest) for rest in after if "/" not in rest)
        if not starts:
            return tuple(option for _, option in lines)
        stretches: list[list[tuple[str, Option]]] = [[] for _ in starts]
        for line in lines:
            stretches[max(bisect_right(starts, line[0].casefold()) - 1, 0)].append(line)
        shown = []
        for start, stretch in zip(starts, stretches, strict=True):
            if stretch:
                title = f"{stretch[0][0][:3].strip()}–{stretch[-1][0][:3].strip()}"
                own = f"{start_of}{_safe(start)}"
                shown.append(Category(own, title, self._alphabet(own, stretch), step=True))
        return tuple(shown)


def _cuts(names: Sequence[str]) -> list[str]:
    """The names at which stretches of the alphabet start, or none when one list will do.

    A name is never spread over two stretches, and none holds fewer than three lines.
    """
    size, least = len(names), MIN_CATEGORY_SIZE
    if size <= LARGEST_MENU:
        return []
    folded = [name.casefold() for name in names]
    places = [n for n in range(least, size - least + 1) if folded[n] != folded[n - 1]]
    count = min(LARGEST_MENU, max(least, math.ceil(size / COMFORTABLE)))
    cuts = [0]
    for number in range(1, count):
        ideal = number * size / count
        free = [place for place in places if place >= cuts[-1] + least]
        if free:
            cuts.append(min(free, key=lambda place: abs(place - ideal)))
    return [folded[n] for n in cuts] if len(cuts) >= least else []


def _safe(text: str) -> str:
    """The text without the marks that separate the parts of an ID."""
    return text.replace("%", "%25").replace("/", "%2F").replace(":", "%3A")
