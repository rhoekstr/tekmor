"""What people are looking for, in their own words."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass

from tekmor_bench.rows import FILES, read_rows

GOALS = FILES / "goals"
COMMON = frozenset(
    re.findall(
        r"\w+",
        "about after all and any are been but can did does for from get had has have her him his "
        "how its last less many more most much month months not off one other our out over own "
        "past people per she than that the their them there they this time too two type types use "
        "used was way were what when where which who will with year years you your",
    )
)
# A word in this share of a catalog's names does not point to any one item.
WIDESPREAD = 0.05
PEOPLES = (
    "White Black African American Indian Alaska Native Asian Hawaiian Pacific Islander "
    "Hispanic Latino Race Races Tribes"
)


@dataclass(frozen=True)
class Goal:
    text: str
    item: str  # What it was written for. Other answers may be right too.
    answers: frozenset[str]
    split: str
    for_people: bool = False


def load_goals(catalog: str) -> list[Goal]:
    return [
        Goal(
            row["goal"],
            row["answers"][0],
            frozenset(row["answers"]),
            row["split"],
            row.get("for_people", False),
        )
        for row in read_rows(GOALS / f"{catalog}.jsonl")
    ]


def _stem(word: str) -> str:
    shorter = re.sub(r"(ings|ing|ies|es|s|ed|ers|er|e|y)$", "", word)
    return shorter if len(shorter) >= 3 else word


def distinctive_words(text: str) -> frozenset[str]:
    """Words of three letters or more, without common words or the usual endings."""
    words = re.findall(r"[^\W\d_]{3,}", text.lower())
    return frozenset(_stem(word) for word in words if word not in COMMON)


def widespread_words(names: Collection[str]) -> frozenset[str]:
    """Words found in so many names that using one gives nothing away, such as "age" in the Census."""
    counts = Counter(word for name in names for word in distinctive_words(name))
    return frozenset(word for word, count in counts.items() if count >= WIDESPREAD * len(names))


def group_names(catalog: str) -> frozenset[str]:
    """Names of peoples, which a goal may always use. Writing around them came out insulting."""
    return distinctive_words(PEOPLES) if catalog == "census" else frozenset()


def giveaways(goal: str, name: str, widespread: Collection[str] = ()) -> frozenset[str]:
    """Distinctive words a goal shares with an item's name. A fair goal has none."""
    return (distinctive_words(goal) & distinctive_words(name)).difference(widespread)
