"""Read and change the branches of a finished menu, without ever inventing one."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Set
from dataclasses import replace
from operator import is_

from tekmor.items import Entry
from tekmor.menu import ROOT, Category, Option


def places(top: Category) -> dict[str, list[Category]]:
    """For each entry, the categories it stands in, the first in the menu first."""
    found: dict[str, list[Category]] = defaultdict(list)
    for category in top.categories():
        for option in category.options:
            if isinstance(option, Entry):
                found[option.id].append(category)
    return found


def homes(top: Category) -> dict[str, tuple[str, tuple[str, ...]]]:
    """For each entry, the ID of its first category and the titles above it."""
    found: dict[str, tuple[str, tuple[str, ...]]] = {}

    def walk(category: Category, path: tuple[str, ...]) -> None:
        for option in category.options:
            if isinstance(option, Category):
                walk(option, (*path, option.title))
            else:
                found.setdefault(option.id, (category.id, path))

    walk(top, ())
    return found


def paths(top: Category) -> dict[str, tuple[str, ...]]:
    """For each category, its own title after those above it."""
    found: dict[str, tuple[str, ...]] = {top.id: ()}

    def walk(category: Category) -> None:
        for option in category.options:
            if isinstance(option, Category):
                found[option.id] = (*found[category.id], option.title)
                walk(option)

    walk(top)
    return found


def depth(category: Category) -> int:
    return 1 + max((depth(o) for o in category.options if isinstance(o, Category)), default=0)


def refill(
    top: Category, changed: Mapping[str, Entry], new: Mapping[str, str], gone: Set[str]
) -> Category:
    """The same categories with some entries changed, new or gone. Emptied categories are dropped.

    A category in which nothing changed stays the very same object, so work done on it can be kept.
    """
    arriving: dict[str, list[Entry]] = {}
    for entry_id, home in new.items():
        arriving.setdefault(home, []).append(changed[entry_id])

    def rebuild(category: Category) -> Category:
        options: list[Option] = []
        for option in category.options:
            if isinstance(option, Category):
                inside = rebuild(option)
                if inside.options:
                    options.append(inside)
            elif option.id not in gone:
                options.append(changed.get(option.id, option))
        options += arriving.get(category.id, ())
        same = len(options) == len(category.options) and all(map(is_, options, category.options))
        return category if same else replace(category, options=tuple(options))

    return rebuild(top)


def tidied(category: Category) -> Category:
    """The same category without headings that lead to one thing only. That thing takes their place."""
    options: dict[str, Option] = {}
    for option in category.options:
        if isinstance(option, Category):
            option = tidied(option)
            if len(option.options) == 1:
                option = option.options[0]
        options.setdefault(option.id, option)
    return replace(category, options=tuple(options.values()))


def keep_ids(old: Category, new: Category, generation: int) -> Category:
    """Give a new category the ID of the old one it continues, so that saved links still work.

    It continues an old category when it holds at least half of what that one held.
    """
    before = {c.id: {e.id for e in c.entries()} for c in old.categories() if c is not old}
    after = {c.id: {e.id for e in c.entries()} for c in new.categories() if c is not new}
    pairs = sorted(
        (
            (-len(held & holds) / len(held | holds), was, now)
            for was, held in before.items()
            for now, holds in after.items()
            if 2 * len(held & holds) >= len(held) > 0
        ),
    )
    kept: dict[str, str] = {}
    used: set[str] = set()
    for _, was, now in pairs:
        if now not in kept and was not in used:
            kept[now] = was
            used.add(was)

    def rename(category: Category) -> Category:
        options = tuple(rename(o) if isinstance(o, Category) else o for o in category.options)
        fresh = f"{ROOT}g{generation}:{category.id.removeprefix(ROOT)}"
        key = kept.get(category.id, fresh)
        return Category(key, category.title, options)

    return replace(
        new, options=tuple(rename(o) if isinstance(o, Category) else o for o in new.options)
    )
