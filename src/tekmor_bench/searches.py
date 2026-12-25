"""What people have in mind when they search, and the words they type for it."""

from __future__ import annotations

from dataclasses import dataclass

from tekmor_bench.goals import Goal
from tekmor_bench.rows import FILES, read_rows

SEARCHES = FILES / "searches"


@dataclass(frozen=True)
class Need:
    goal: Goal
    person: str
    """The kind of person who has it. Empty when that is not known."""
    typed: list[str]
    """What different people might type first."""


def load_searches(catalog: str, *, held_out: bool = False) -> list[Need]:
    split = "held-out" if held_out else "tuning"
    return [
        Need(
            Goal(row["goal"], row["answers"][0], frozenset(row["answers"]), split),
            row["person"],
            row["typed"],
        )
        for row in read_rows(SEARCHES / f"{catalog}.jsonl")
        if row["split"] == split
    ]
