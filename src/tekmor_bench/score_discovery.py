"""Do people come across the better thing they did not know to ask for?

Two tests. Pairs hold what someone typed, what they really care about, and items that would serve them
better. The books test needs no judge: it counts how many of a book's fellows, by author and by
subject, sit where people find it.

The pairs are played by Claude, so this can spend money, up to the project's cap.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import fmean

import tekmor
from tekmor.lab.people import ModelFinder, find
from tekmor.menu import Category
from tekmor_bench.catalogs import LOADERS, Catalog
from tekmor_bench.embedders import menu_embedder
from tekmor_bench.ready import KINDS, MENUS, MENUS_HELP, people, saved_menu
from tekmor_bench.redraws import Redraws, likely_range
from tekmor_bench.rows import FILES, read_rows
from tekmor_bench.score import LINES, THREADS, laid_out
from tekmor_bench.walks import PATIENCE

PAIRS = FILES / "discovery"
LARGEST_TOPIC = 60


@dataclass(frozen=True)
class Pair:
    typed: str
    cares_about: str
    better: frozenset[str]

    @property
    def need(self) -> str:
        return f'{self.cares_about} (You typed "{self.typed}".)'


def load_pairs(catalog: str) -> list[Pair]:
    return [
        Pair(row["typed"], row["cares_about"], frozenset(row["better"]))
        for row in read_rows(PAIRS / f"{catalog}.jsonl")
    ]


def screens_of(
    menus: Mapping[str, tekmor.Menu], pairs: Sequence[Pair]
) -> dict[str, list[Category]]:
    """What each way shows for every pair. Search shows as many lines as the longest screen, so that no
    menu wins by showing more."""
    first = next(iter(menus.values()))
    found = [Category("s", "S", first.search(pair.typed, LINES)) for pair in pairs]
    screens = {f"search, {LINES} results": found}
    for key, menu in menus.items():
        screens[f"results and menus, {key}"] = [laid_out(menu, pair.typed) for pair in pairs]
    return screens


def discovery(menus: Mapping[str, tekmor.Menu], pairs: Sequence[Pair], finder: ModelFinder) -> None:
    def walk(pair: Pair, screen: Category) -> bool:
        return find(
            pair.need, pair.better, screen, finder, seed=pair.typed, patience=PATIENCE
        ).found

    screens = screens_of(menus, pairs)
    found: dict[str, list[bool]] = {}
    for key, shown in screens.items():
        with ThreadPoolExecutor(THREADS) as pool:
            found[key] = list(pool.map(walk, pairs, shown))
    kept = [n for n, pair in enumerate(pairs) if pair.need not in finder.refused]
    print(f"  {len(kept)} people, {len(pairs) - len(kept)} left out because the model refused")
    if not kept:
        return
    redraws = Redraws(range(len(kept)), draws=2000, seed=0)
    search = next(iter(found.values()))
    for key, shown in screens.items():
        seen = fmean(any(o.id in pairs[n].better for o in shown[n].options) for n in kept)
        gap, draws = redraws.totals([float(found[key][n]) - float(search[n]) for n in kept])
        low, high = likely_range(draws / len(kept))
        print(
            f"  {key:28} lines {fmean(len(shown[n].options) for n in kept):3.0f}, better thing on "
            f"the first screen {seen:4.0%}, found in the end "
            f"{fmean(found[key][n] for n in kept):4.0%}, "
            f"against search {gap / len(kept):+.0%} [{low:+.0%}, {high:+.0%}]",
            flush=True,
        )


def fellows(catalog: Catalog, menus: Mapping[str, tekmor.Menu]) -> None:
    """From one book, how many of its fellows are in a list that also holds the book?"""
    author = catalog.fields["author"]
    size = Counter(topic for topics in catalog.topics.values() for topic in topics)
    ids = [entry.id for entry in catalog.entries]

    def same_topic(a: str, b: str) -> bool:
        return any(size[topic] <= LARGEST_TOPIC for topic in catalog.topics[a] & catalog.topics[b])

    kinds = {
        "author": {a: {b for b in ids if b != a and author[a] == author[b]} for a in ids},
        "subject": {a: {b for b in ids if b != a and same_topic(a, b)} for a in ids},
    }
    tops = {key: menu.top for key, menu in menus.items()}
    if catalog.human_menu:
        tops["human menu"] = catalog.human_menu
    for key, top in tops.items():
        around: dict[str, set[str]] = {one: set() for one in ids}
        for category in top.categories():
            here = [o.id for o in category.options if not isinstance(o, Category)]
            for one in here:
                around[one].update(here)
        parts = []
        for kind, near in kinds.items():
            shares = [len(around[a] & others) / len(others) for a, others in near.items() if others]
            parts.append(f"same {kind} {fmean(shares):.0%}")
        lines = fmean(len(others) for others in around.values())
        print(f"  {key:28} {', '.join(parts)}, among {lines:.0f} neighbors", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogs", nargs="+", choices=list(LOADERS))
    parser.add_argument("--menus", default=MENUS, help=MENUS_HELP)
    args = parser.parse_args()
    embedder = menu_embedder()
    for name in args.catalogs:
        catalog = LOADERS[name]()
        menus = {kind: saved_menu(name, kind, embedder, args.menus) for kind in KINDS}
        print(name)
        discovery(menus, load_pairs(name), ModelFinder(people()))
        if catalog.topics and "author" in catalog.fields:
            fellows(catalog, menus)


if __name__ == "__main__":
    main()
