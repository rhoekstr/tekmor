"""What people look for, the words they type for it, and what they should have found."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from tekmor.errors import CatalogError
from tekmor.items import Item
from tekmor.lab.samples import fetch

SEARCHED = ("groceries", "store", "census", "books")
"""The samples that have searches."""
BETWEEN = "|"
"""Stands between several searches or answers in one cell of a CSV file."""


@dataclass(frozen=True)
class Case:
    """One thing somebody wants. ``Case("wood glue", "a17")`` is enough."""

    typed: Sequence[str]
    """What people might type for it. One text, or several from different people."""
    answers: Collection[str]
    """The IDs of the items that would do."""
    need: str = ""
    """What they want, in a sentence. Simulated people go by this, and not by the search."""

    def __post_init__(self) -> None:
        typed = (self.typed,) if isinstance(self.typed, str) else tuple(self.typed)
        answers = {self.answers} if isinstance(self.answers, str) else set(self.answers)
        if not (typed and answers) or not all(isinstance(t, str) and t for t in (*typed, *answers)):
            raise CatalogError("A case needs something that was typed and the ID of an answer.")
        object.__setattr__(self, "typed", typed)
        object.__setattr__(self, "answers", frozenset(answers))
        object.__setattr__(self, "need", self.need or typed[0])


def searches(name: str, folder: str | Path | None = None) -> list[Case]:
    """Short searches for a sample catalog, written by a model that never saw the catalog.

    These are the ones Tekmor was improved on, so its own scores on them are a little flattered.
    """
    if name not in SEARCHED:
        raise CatalogError(f"There are searches for {', '.join(SEARCHED)}, not for {name!r}.")
    rows = _rows(fetch(f"searches/{name}.jsonl", None if folder is None else Path(folder)))
    return [Case(r["typed"], r["answers"], r["goal"]) for r in rows if r["split"] == "tuning"]


def read_items(path: str | Path) -> list[Item]:
    """Items from a CSV or JSONL file with an ``id`` and a ``text`` in each row.

    ``name`` and ``variant_of`` are used when they are there. Other columns of a CSV file become the
    item's ``fields``.
    """
    known = {field.name for field in fields(Item)} - {"fields"}
    items = []
    for number, row in enumerate(_rows(Path(path)), 1):
        given = {key: value for key, value in row.items() if key in known and value}
        rest = {key: value for key, value in row.items() if key not in {*known, "fields"} and value}
        try:
            items.append(Item(**given, fields={**rest, **(row.get("fields") or {})}))
        except TypeError as error:
            raise CatalogError(f"{path}, row {number}: an item needs an id and a text.") from error
    return items


def read_cases(path: str | Path) -> list[Case]:
    """Cases from a CSV or JSONL file with ``typed``, ``answers`` and perhaps ``need`` in each row.

    In a CSV file, put ``|`` between several searches or several IDs.
    """
    cases = []
    for number, row in enumerate(_rows(Path(path)), 1):
        try:
            cases.append(
                Case(_several(row["typed"]), _several(row["answers"]), row.get("need") or "")
            )
        except (KeyError, TypeError, CatalogError) as error:
            raise CatalogError(f"{path}, row {number}: a case needs typed and answers.") from error
    return cases


def _several(value: Any) -> list[str]:
    parts = value.split(BETWEEN) if isinstance(value, str) else list(value)
    return [part.strip() for part in parts if part.strip()]


def _rows(path: Path) -> list[Mapping[str, Any]]:
    try:
        # The files that spreadsheets save can start with an invisible mark, which this encoding drops.
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".csv":
            return list(csv.DictReader(io.StringIO(text, newline="")))
        rows = [json.loads(line) for line in text.split("\n") if line.strip()]
    except (OSError, ValueError, csv.Error) as error:
        raise CatalogError(f"Could not read {path}: {error}") from error
    if not all(isinstance(row, dict) for row in rows):
        raise CatalogError(f"{path} needs one JSON object on each line.")
    return rows
