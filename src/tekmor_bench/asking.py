"""Ask a language model for rows of JSON, and get past the things it will not answer."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from tekmor.errors import GarbledReplyError, UnusableReplyError
from tekmor.words import whole

Shape = dict[str, Any]
"""The shape of JSON that a model is asked to reply in."""

Complete = Callable[[str, str, Shape], str]
"""Asks a language model: system prompt, user prompt, JSON shape. Returns the reply's text."""

Thing = TypeVar("Thing")
Key = TypeVar("Key")
Answer = TypeVar("Answer")

THREADS = 32
TEXT: Shape = {"type": "string"}
NUMBER: Shape = {"type": "integer"}
_TYPES: dict[str, type] = {"string": str, "integer": int, "array": list, "object": dict}


def many(shape: Shape) -> Shape:
    return {"type": "array", "items": shape}


def parts(**shapes: Shape) -> Shape:
    """An object with exactly these parts."""
    return {
        "type": "object",
        "properties": shapes,
        "required": list(shapes),
        "additionalProperties": False,
    }


def ask(complete: Complete, system: str, prompt: str, shape: Shape) -> dict[str, Any]:
    """The reply as JSON, checked against the shape. Not every model keeps to the shape it is given."""
    reply = whole(complete(system, prompt, dict(shape)))
    try:
        value = json.loads(reply)
        if "\\ud" in reply.lower():  # Half an emoji may be hidden in an escape.
            value = json.loads(whole(json.dumps(value, ensure_ascii=False)))
    except (ValueError, RecursionError) as error:
        raise GarbledReplyError(f"The model did not reply with JSON: {reply[:80]!r}") from error
    if not _fits(value, shape):
        raise GarbledReplyError(f"The model replied with the wrong JSON: {reply[:80]!r}")
    assert isinstance(value, dict)
    return value


def numbered(
    rows: Iterable[Mapping[str, Any]], things: Sequence[Thing], number: str = "thing"
) -> Iterator[tuple[Mapping[str, Any], Thing]]:
    """Each row of a reply with the thing it is about. Rows about things that do not exist are dropped."""
    for row in rows:
        if 1 <= row[number] <= len(things):
            yield row, things[row[number] - 1]


def in_batches(
    things: Sequence[Thing],
    size: int,
    answer: Callable[[Sequence[Thing]], Mapping[Key, Answer]],
) -> dict[Key, Answer]:
    """Answers for all things, a batch at a time and side by side.

    A batch the model will not answer is halved until only the things it objects to are left out. A
    model that cannot be reached is another matter, and that error is passed on.
    """

    def settle(batch: Sequence[Thing]) -> dict[Key, Answer]:
        try:
            return dict(answer(batch))
        except UnusableReplyError:
            if len(batch) < 2:
                return {}
            middle = len(batch) // 2
            return settle(batch[:middle]) | settle(batch[middle:])

    answers: dict[Key, Answer] = {}
    if not things:
        return answers
    with ThreadPoolExecutor(THREADS) as pool:
        for part in pool.map(settle, [things[i : i + size] for i in range(0, len(things), size)]):
            answers.update(part)
    return answers


def _fits(value: Any, shape: Shape) -> bool:
    kind = shape["type"]
    if not isinstance(value, _TYPES[kind]) or (kind == "integer" and isinstance(value, bool)):
        return False
    if isinstance(value, list):
        return all(_fits(item, shape["items"]) for item in value)
    if isinstance(value, dict):
        properties = shape["properties"]
        return all(key in value and _fits(value[key], part) for key, part in properties.items())
    return True
