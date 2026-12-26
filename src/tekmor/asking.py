"""Ask a language model for rows of JSON, and get past the things it will not answer."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from tekmor.errors import GarbledReplyError, UnusableReplyError
from tekmor.language import Language
from tekmor.models import LanguageModel
from tekmor.words import whole

# Asks a language model: system prompt, user prompt, JSON shape. Returns the reply's text.
Complete = Callable[[str, str, dict[str, Any]], str]

Thing = TypeVar("Thing")
Key = TypeVar("Key")
Answer = TypeVar("Answer")

THREADS = 32
"""Batches prepared at once. ``Turns`` decides how many of them are with the model."""

_TYPES: dict[str, type] = {
    "string": str,
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def ask(complete: Complete, system: str, prompt: str, shape: Mapping[str, Any]) -> dict[str, Any]:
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


def told(model: LanguageModel, language: Language) -> Complete:
    """Asks the model, and tells it what this language needs each time."""

    def complete(system: str, prompt: str, shape: dict[str, Any]) -> str:
        return model.complete(language.told(system), prompt, shape)

    return complete


def numbered(
    rows: Iterable[Mapping[str, Any]], things: Sequence[Thing], number: str = "thing"
) -> Iterator[tuple[Mapping[str, Any], Thing]]:
    """Each row of a reply with the thing it is about. Rows about things that do not exist are dropped."""
    for row in rows:
        if 1 <= row[number] <= len(things):
            yield row, things[row[number] - 1]


def path_above(titles: Sequence[str]) -> list[str]:
    """The first lines of a prompt about a menu that is not the first one."""
    return [f"Path above this menu: {' > '.join(titles)}", ""] if titles else []


class Turns:
    """Lets a model work on only so many questions at once, whichever parts of a build ask them.

    Everything that can be asked side by side is, so this is the one place that holds it back.
    """

    def __init__(self, workers: int):
        if workers < 1:
            raise ValueError("A model needs at least one worker to answer anything.")
        self._free = threading.Semaphore(workers)

    def taken(self, complete: Complete) -> Complete:
        def complete_in_turn(system: str, prompt: str, shape: dict[str, Any]) -> str:
            with self._free:
                return complete(system, prompt, shape)

        return complete_in_turn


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


def _fits(value: Any, shape: Mapping[str, Any]) -> bool:
    kind = shape["type"]
    if not isinstance(value, _TYPES[kind]) or (kind == "integer" and isinstance(value, bool)):
        return False
    if isinstance(value, list):
        return all(_fits(item, shape["items"]) for item in value)
    if isinstance(value, dict):
        properties = shape["properties"]
        return all(key in value and _fits(value[key], part) for key, part in properties.items())
    return True
