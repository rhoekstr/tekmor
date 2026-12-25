"""Ask a model for lists of rows, many batches at a time."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from tekmor.errors import ModelError
from tekmor_bench.models import Model

K = TypeVar("K")
T = TypeVar("T")

TEXT = {"type": "string"}
NUMBER = {"type": "integer"}
NUMBERS = {"type": "array", "items": NUMBER}


def list_of(name: str, properties: dict[str, Any]) -> dict[str, Any]:
    """The JSON shape for a list of rows that all have these properties."""
    row = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {name: {"type": "array", "items": row}},
        "required": [name],
        "additionalProperties": False,
    }


def named(options: Sequence[T], numbers: Iterable[int]) -> list[T]:
    """The options with these numbers, counted from 1. Numbers that were not offered are dropped."""
    return [options[number - 1] for number in numbers if 1 <= number <= len(options)]


class Asker:
    def __init__(self, model: Model, workers: int = 6):
        self._model = model
        self._workers = workers
        self.failed_calls = 0

    def rows(self, system: str, user: str, shape: dict[str, Any]) -> list[dict[str, Any]]:
        """The rows of one reply to a ``list_of`` shape, or none if the call failed."""
        [name] = shape["required"]
        try:
            found: list[dict[str, Any]] = json.loads(self._model.complete(system, user, shape))[
                name
            ]
        except (ModelError, json.JSONDecodeError):
            self.failed_calls += 1
            return []
        return found

    def rows_about(
        self, batch: Sequence[K], system: str, lines: Sequence[str], shape: dict[str, Any]
    ) -> list[tuple[K, dict[str, Any]]]:
        """Each row with the thing it is about, which the first property of a row gives by number."""
        [listed] = shape["properties"].values()
        number = listed["items"]["required"][0]
        rows = self.rows(system, "\n".join(lines), shape)
        return [(key, row) for row in rows for key in named(batch, [row[number]])]

    def in_batches(
        self, ask: Callable[[Sequence[K]], dict[K, T]], keys: Sequence[K], size: int
    ) -> dict[K, T]:
        batches = [keys[i : i + size] for i in range(0, len(keys), size)]
        with ThreadPoolExecutor(self._workers) as pool:
            return {key: value for part in pool.map(ask, batches) for key, value in part.items()}
