"""Compare typing and retyping short searches with following a menu.

The simulated people are played by Claude, so this can spend money, up to the project's cap.
--luck-only asks no one.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from statistics import fmean

import tekmor
from tekmor.lab.people import ModelFinder
from tekmor.menu import Category
from tekmor_bench.catalogs import LOADERS, SAMPLE_SEED
from tekmor_bench.embedders import menu_embedder
from tekmor_bench.goals import Goal, load_goals
from tekmor_bench.ready import KINDS, MENUS, MENUS_HELP, builders, people, saved_menu
from tekmor_bench.redraws import Redraws, likely_range
from tekmor_bench.rows import RESULTS
from tekmor_bench.searches import Need, load_searches
from tekmor_bench.typist import Typist
from tekmor_bench.walks import Search, Try, Walk, menu_walk, screen_walk, search_walk

FEW = 5
"""Results that people read. Few apps list more, and few people scroll."""
MENUS_SHOWN = 3
LINES = FEW + MENUS_SHOWN
"""As many results as a whole screen has lines, for a fair second mark."""
THREADS = 16
OURS = "search, 5 results"
BROWSING = ("menu, no typing", "menu, repeats", "human menu")


def laid_out(menu: tekmor.Menu, typed: str, menus: int = MENUS_SHOWN) -> Category:
    """What an app would show: a few results, then a few headings."""
    screen = menu.screen(typed, tekmor.Layout(menus=menus))
    return Category("screen", "Screen", screen.options)


def ways_to_look(
    plain: tekmor.Menu,
    repeats: tekmor.Menu,
    human_menu: Category | None,
    finder: ModelFinder,
    typist: Typist,
) -> dict[str, Walk]:
    """Every way of looking that is compared."""

    def searching(search: Search) -> Walk:
        return lambda goal, typed: search_walk(goal, typed, search, finder, typist)

    def from_screen(menu: tekmor.Menu, menus: int) -> Walk:
        return lambda goal, typed: screen_walk(
            goal, typed, lambda text: laid_out(menu, text, menus), finder, typist
        )

    def from_top(top: Category) -> Walk:
        return lambda goal, typed: menu_walk(goal, top, finder)

    ways: dict[str, Walk] = {
        OURS: searching(lambda text: plain.search(text, FEW)),
        f"search, {LINES} results": searching(lambda text: plain.search(text, LINES)),
        "results and 1 menu": from_screen(plain, 1),
        "results and 2 menus": from_screen(plain, 2),
        "results and 3 menus": from_screen(plain, 3),
        "3 menus, repeats": from_screen(repeats, 3),
        "menu, no typing": from_top(plain.top),
        "menu, repeats": from_top(repeats.top),
    }
    if human_menu:
        ways["human menu"] = from_top(human_menu)
    return ways


def wording_luck(needs: Sequence[Need], menu: tekmor.Menu) -> str:
    """How far the outcome depends on the words someone happens to choose. No judge is needed."""

    def in_results(goal: Goal, words: str) -> bool:
        return any(entry.id in goal.answers for entry in menu.search(words, LINES))

    def one_click(goal: Goal, words: str) -> bool:
        """On the screen, or listed directly in a branch on it. A branch of branches does not count."""
        options = laid_out(menu, words).options
        listed = [o for b in options if isinstance(b, Category) for o in b.options]
        return any(option.id in goal.answers for option in [*options, *listed])

    def said(label: str, test: Callable[[Goal, str], bool]) -> str:
        rows = [[test(need.goal, words) for words in need.typed] for need in needs]
        return (
            f"{label}: any one wording {fmean(fmean(r) for r in rows):.0%}, every wording "
            f"{fmean(all(r) for r in rows):.0%}, depends on the wording "
            f"{fmean(any(r) and not all(r) for r in rows):.0%}"
        )

    results = said(f"{LINES} search results", in_results)
    return f"{results}\n    {said('screen, or one click away', one_click)}"


def compare(ours: Sequence[Try], search: Sequence[Try]) -> str:
    """How much more is found, and how much more is read, with a likely range for each.

    When search needs clearly more rewordings, also what one must cost, in lines read, before the
    other way is less work.
    """
    pairs = list(zip(ours, search, strict=True))
    redraws = Redraws([one.item for one in search])
    people, people_draws = redraws.totals([1.0] * len(pairs))
    found, found_draws = redraws.totals([float(a.found) - float(b.found) for a, b in pairs])
    extra, extra_draws = redraws.totals([a.effort - b.effort for a, b in pairs])
    words, words_draws = redraws.totals([float(b.rewordings - a.rewordings) for a, b in pairs])
    low, high = likely_range(found_draws / people_draws)
    said = f"finds {found / people:+.0%} [{low:+.0%}, {high:+.0%}]"
    low, high = likely_range(extra_draws / people_draws)
    said += f", effort {extra / people:+.0f} [{low:+.0f}, {high:+.0f}]"
    if likely_range(words_draws)[0] > 0:
        low, high = likely_range(extra_draws / words_draws.clip(1))
        said += (
            f"; less work once a rewording costs {extra / words:.0f} lines [{low:.0f}, {high:.0f}]"
        )
    return said


def needs_of(name: str, *, goals: bool, held_out: bool) -> list[Need]:
    if goals:
        split = "held-out" if held_out else "tuning"
        return [Need(goal, "", [goal.text]) for goal in load_goals(name) if goal.split == split]
    return load_searches(name, held_out=held_out)


def send(
    needs: Sequence[Need], first: Sequence[str], ways: Mapping[str, Walk], browse: int
) -> dict[str, list[Try]]:
    """Send everyone through every way of looking. Only the first ``browse`` also browse."""
    scored = {}
    for key, walk in ways.items():
        most = browse if key in BROWSING else len(needs)
        with ThreadPoolExecutor(THREADS) as pool:
            scored[key] = list(pool.map(walk, [need.goal for need in needs[:most]], first))
    return scored


def report(scored: Mapping[str, Sequence[Try]], persons: Sequence[str]) -> None:
    """One line for each way of looking. ``persons`` holds the kind of each person."""
    for key, walks in scored.items():
        by_kind = ", ".join(
            f"{kind} {fmean(w.found for w, k in zip(walks, persons, strict=False) if k == kind):.0%}"
            for kind in sorted(set(persons) - {""})
        )
        line = (
            f"  {key:28} {len(walks):3} people, found {fmean(w.found for w in walks):4.0%} "
            f"({by_kind}), effort {fmean(w.effort for w in walks):4.0f}, with the first words "
            f"{fmean(w.found and not w.rewordings for w in walks):.0%}"
        )
        if key != OURS:
            line += f" | {compare(walks, scored[OURS][: len(walks)])}"
        print(line, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogs", nargs="+", choices=list(LOADERS))
    parser.add_argument("--menus", default=MENUS, help=MENUS_HELP)
    parser.add_argument(
        "--goals", action="store_true", help="type whole goals, which avoid the words in the name"
    )
    parser.add_argument("--sample", type=int, default=90, help="how many people to send")
    parser.add_argument(
        "--browse", type=int, default=90, help="how many also browse without typing"
    )
    parser.add_argument("--held-out", action="store_true", help="only for a numbered version")
    parser.add_argument("--luck-only", action="store_true", help="skip the simulated walks")
    args = parser.parse_args()
    person = people()
    typist, embedder = Typist(builders()[0], person), menu_embedder()
    for name in args.catalogs:
        needs = needs_of(name, goals=args.goals, held_out=args.held_out)
        plain, repeats = (saved_menu(name, kind, embedder, args.menus) for kind in KINDS)
        for key, menu in (("one home", plain), ("repeats", repeats)):
            print(f"{name}, {key}\n    {wording_luck(needs, menu)}", flush=True)
        if args.luck_only:
            continue
        shuffler = random.Random(SAMPLE_SEED)
        chosen = shuffler.sample(needs, min(args.sample, len(needs)))
        # One wording for each need, by any of the writers. More needs tell more than more wordings.
        first = [shuffler.choice(need.typed) for need in chosen]
        finder = ModelFinder(person)
        ways = ways_to_look(plain, repeats, LOADERS[name]().human_menu, finder, typist)
        scored = send(chosen, first, ways, args.browse)
        kept = [n for n, need in enumerate(chosen) if need.goal.text not in finder.refused]
        scored = {key: [walks[n] for n in kept if n < len(walks)] for key, walks in scored.items()}
        refused = len(chosen) - len(kept)
        print(f"{name}: {len(kept)} people, one search each. {refused} left out: the model refused")
        report(scored, [chosen[n].person for n in kept])
        kind = "goals" if args.goals else "searches"
        ending = "-held-out" if args.held_out else ""
        RESULTS.mkdir(exist_ok=True)
        (RESULTS / f"{name}-{kind}{ending}.json").write_text(
            json.dumps({k: [asdict(w) for w in v] for k, v in scored.items()}, indent=1)
        )


if __name__ == "__main__":
    main()
