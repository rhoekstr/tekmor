"""Make a sheet for each catalog so a person can read a sample of its goals.

Prints counts only, never held-out goals, so it is safe to run while still tuning.
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from tekmor_bench.catalogs import LOADERS, SAMPLE_SEED
from tekmor_bench.goals import GOALS, Goal, load_goals

SHEETS = Path("review")
FROM_THE_REST = 50


def sample(goals: list[Goal]) -> list[Goal]:
    """Every goal meant for people, then some of the others."""
    rest = [goal for goal in goals if not goal.for_people]
    extra = random.Random(SAMPLE_SEED).sample(rest, min(FROM_THE_REST, len(rest)))
    return [goal for goal in goals if goal.for_people] + extra


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    SHEETS.mkdir(exist_ok=True)
    for name, load in LOADERS.items():
        if not (GOALS / f"{name}.jsonl").exists():
            continue
        path = SHEETS / f"{name}.csv"
        if path.exists():
            print(f"{path} is already there and may hold someone's notes. Leaving it alone.")
            continue
        names = {entry.id: entry.name for entry in load().entries}
        chosen = sample(load_goals(name))
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            sheet = csv.writer(file)
            sheet.writerow(["ok? (y/n)", "note", "for people", "goal", "written for", "also right"])
            for goal in chosen:
                others = "; ".join(sorted(names[key] for key in goal.answers - {goal.item}))
                mark = "yes" if goal.for_people else ""
                sheet.writerow(["", "", mark, goal.text, names[goal.item], others])
        print(f"{path}: {len(chosen)} goals")


if __name__ == "__main__":
    main()
