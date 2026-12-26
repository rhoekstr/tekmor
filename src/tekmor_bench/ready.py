"""Build the menus that are scored, through the public API like any app would.

Only what is missing is built. This asks Claude, so it can spend money, up to the project's cap.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import tekmor
from tekmor_bench.catalogs import LOADERS, Catalog
from tekmor_bench.embedders import menu_embedder
from tekmor_bench.models import CachedModel, kept_claude

PLAIN, REPEATS = KINDS = ("plain", "repeats")
"""One home for each thing, and a second one where simulated visitors look first."""
MENUS = ".cache/menus/{name}-{kind}.json"
MENUS_HELP = "where the menus are, with {name} and {kind}"


def builders() -> tuple[CachedModel, CachedModel]:
    """The writer, and the planner that gets more time to think."""
    return kept_claude(max_tokens=12_000), kept_claude(max_tokens=16_000, effort="medium")


def people() -> CachedModel:
    """The simulated people: Haiku, answering at a glance.

    Haiku also builds the menus. On 341 needs it liked ours no more than Apple's model did, next to
    menus made by people. See ``docs/VERSIONS.md``.
    """
    return kept_claude(Path(".cache/people.sqlite"), max_tokens=200, thinks=False)


def items(catalog: Catalog) -> list[tekmor.Item]:
    made = []
    for entry in catalog.entries:
        fields = {name: values[entry.id] for name, values in catalog.fields.items()}
        if entry.hint:
            fields["hint"] = entry.hint
        if entry.category:
            fields["category"] = entry.category
        made.append(tekmor.Item(entry.id, entry.text, entry.name, fields))
    return made


def fitted(catalog: Catalog, *, repeats: bool) -> tekmor.Menu:
    writer, planner = builders()
    return tekmor.fit(
        items(catalog),
        llm=writer,
        planner=planner,
        embedder=menu_embedder(),
        multiple_homes=repeats,
        workers=32,
    )


def saved_menu(
    name: str, kind: str, embedder: tekmor.RememberingEmbedder, menus: str = MENUS
) -> tekmor.Menu:
    """A menu that was built before. Scoring never builds one by itself, because that costs money."""
    path = Path(menus.format(name=name, kind=kind))
    if not path.exists():
        where = "" if menus == MENUS else f" --menus '{menus}'"
        raise SystemExit(
            f"There is no menu at {path}. Build it with "
            f"`python -m tekmor_bench.ready {name}{where}`. That can spend money, up to the cap."
        )
    return tekmor.Menu.load(path, embedder=embedder)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogs", nargs="+", choices=list(LOADERS))
    parser.add_argument("--menus", default=MENUS, help=MENUS_HELP)
    parser.add_argument("--replace", action="store_true", help="build again and overwrite")
    args = parser.parse_args(arguments)
    paths = {(n, k): Path(args.menus.format(name=n, kind=k)) for n in args.catalogs for k in KINDS}
    if len(set(paths.values())) < len(paths):
        parser.error("--menus needs {name} and {kind}, or one menu would overwrite another")
    for (name, kind), path in paths.items():
        if path.exists() and not args.replace:
            print(f"{path} is already there. Leaving it alone. --replace builds it again.")
            continue
        menu = fitted(LOADERS[name](), repeats=kind == REPEATS)
        path.parent.mkdir(parents=True, exist_ok=True)
        menu.save(path)
        print(f"{path}: {menu.health().items} items", flush=True)


if __name__ == "__main__":
    main()
