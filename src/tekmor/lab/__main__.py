"""Build a menu from a sample or a file of your own, and look around in it.

Without --claude nothing is asked of a model and nothing is paid. A sample is downloaded once.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import tekmor
from tekmor import lab
from tekmor.lab.cases import SEARCHED
from tekmor.lab.samples import LOADERS
from tekmor.menu import Category, Option


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m tekmor.lab", description=__doc__)
    parser.add_argument("items", help=f"{', '.join(LOADERS)}, or a CSV or JSONL file of items")
    parser.add_argument("--menu", type=Path, help="use this saved menu, or save the new one here")
    parser.add_argument("--score", action="store_true", help="score it, and stop")
    parser.add_argument("--cases", type=Path, help="a CSV or JSONL file of searches to score with")
    parser.add_argument(
        "--claude", action="store_true", help="build and score with Claude, on your own account"
    )
    args = parser.parse_args(arguments)
    try:
        llm = (
            tekmor.CachedModel(tekmor.ClaudeModel(), "tekmor-replies.sqlite")
            if args.claude
            else None
        )
        menu = _menu(args.items, args.menu, llm)
        if args.score or args.cases:
            if not args.cases and args.items not in SEARCHED:
                parser.error("--score needs --cases with searches for these items")
            cases = lab.read_cases(args.cases) if args.cases else lab.searches(args.items)
            print(lab.score(menu, cases, llm=llm))
        else:
            look_around(menu)
    except tekmor.TekmorError as error:
        sys.exit(str(error))


def _menu(name: str, saved: Path | None, llm: tekmor.LanguageModel | None) -> tekmor.Menu:
    if saved and saved.exists():
        return tekmor.Menu.load(saved, llm=llm)
    if name not in LOADERS and not Path(name).exists():
        raise tekmor.CatalogError(f"{name!r} is no file, and no sample: {', '.join(LOADERS)}.")
    items = lab.catalog(name).items if name in LOADERS else lab.read_items(name)
    print(f"Building a menu of {len(items)} items.", file=sys.stderr)
    menu = tekmor.fit(items, llm=llm)
    if saved:
        menu.save(saved)
    return menu


def look_around(menu: tekmor.Menu) -> None:
    """Type words to search, a number to open a heading, or nothing to leave."""
    options: Sequence[Option] = menu.top.options
    typed: str | None = None
    while True:
        headings = _show(options)
        try:
            said = input("\nSearch, a number to open, or Enter to leave: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not said:
            return
        if said.isdigit() and 1 <= int(said) <= len(headings):
            options = menu.open(headings[int(said) - 1].id, typed).options
        else:
            typed = said
            options = menu.screen(said).options


def _show(options: Sequence[Option]) -> list[Category]:
    headings: list[Category] = []
    print()
    for option in options:
        if isinstance(option, Category):
            headings.append(option)
            print(f"{len(headings):3}. {option.label} ({len(option.distinct())})")
        else:
            print(f"   - {option.label}")
    return headings


if __name__ == "__main__":
    main()
