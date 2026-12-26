"""Build a menu again from what it holds now and what people did with it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from tekmor.branches import keep_ids
from tekmor.build import Builder
from tekmor.catalog import group
from tekmor.habits import Habits, give
from tekmor.saved import State
from tekmor.visits import Visit


def retrained(
    before: State,
    builder: Builder,
    visits: Sequence[Visit],
    *,
    refresh_lookalikes: bool = False,
    show_searches: bool = False,
) -> State:
    entries = group(before.items)
    described = before.described
    if described is None:
        described = builder.describe(entries)
    elif builder.has_model:
        bare = [entry for entry in entries if not any(described.about(entry.id).levels)]
        described = builder.describe_more(described, bare, before.top.distinct())
        if refresh_lookalikes:
            described = builder.refresh(described, entries)
    generation = before.generation + 1
    built = builder.menu(entries, described, before.effort, before.multiple_homes)
    top = keep_ids(before.top, built, generation)
    moves = Habits(visits, before.effort, before.tuning).moves(top)
    return replace(
        before,
        top=give(top, moves),
        learned={move.entry: move.to for move in moves},
        described=described,
        ways=builder.ways(top, before.items, described, before.ways, visits, show_searches),
        added=frozenset(),
        weak=frozenset(),
        generation=generation,
    )
