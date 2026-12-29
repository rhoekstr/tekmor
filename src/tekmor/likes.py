"""What a recommender says about one person."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from tekmor.menu import Category


@dataclass(frozen=True)
class Spot:
    """Where someone is in the menu when a recommender is asked. It holds nothing about who."""

    texts: tuple[str, ...]
    """What they typed, or what the app said it knows, the most important first."""
    path: tuple[Category, ...]
    """The categories that lead here, the outermost first and the one that is open last. Empty on a
    screen or in a search."""
    items: tuple[str, ...]
    """The IDs to put in order. For a view, only what that person may see."""


Scored = Mapping[str, float] | Iterable[str]
"""A score for each item ID, on any scale, or only the IDs, best first. Items may be left out."""

Likes = Scored | Callable[[Spot], Scored | None]
"""The scores themselves, or a function that gives them for one spot in the menu."""


def scored(likes: Scored | None) -> list[tuple[str, float]]:
    """A score for each item, or nothing for None. An ID that is not text is an error, because it
    would match nothing and nobody would notice."""
    if likes is None:
        return []
    if isinstance(likes, str) or not isinstance(likes, Iterable):
        raise TypeError("likes must be a score for each item ID, or item IDs, best first.")
    if isinstance(likes, Mapping):
        found = {key: _number(key, score) for key, score in likes.items()}
    else:
        found = {}
        for place, key in enumerate(likes):
            found.setdefault(key, -float(place))
    for key in found:
        if not isinstance(key, str):
            raise TypeError(f"likes must name items by their ID as text, not {key!r:.60}.")
    return list(found.items())


def _number(key: object, score: object) -> float:
    try:
        number = float(score)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError) as error:
        raise TypeError(f"The score of item {key!r:.60} must be a number.") from error
    if math.isnan(number):
        raise ValueError(f"The score of item {key!r:.60} is not a number.")
    return number
