"""What a recommender says about one person, turned into something every ranking can use."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from tekmor.menu import Category

log = logging.getLogger(__name__)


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

Likes = Scored | Callable[[Spot], Scored]
"""The scores themselves, or a function that gives them for one spot in the menu."""


def liked_at(likes: Likes | None, spot: Spot) -> dict[str, float]:
    """The scores for this spot. A recommender that fails is left out, as the menu works without."""
    if not callable(likes):
        return scored(likes)
    try:
        return scored(likes(spot))
    except Exception:
        log.warning("The recommender failed, so the menu goes without.", exc_info=True)
        return {}


def scored(likes: Scored | None) -> dict[str, float]:
    """A score for each item, or nothing for None. An ID that is not text is an error, because it
    would match nothing and nobody would notice."""
    if likes is None:
        return {}
    if isinstance(likes, str) or not isinstance(likes, Iterable):
        raise TypeError("likes must be a score for each item ID, or item IDs, best first.")
    if isinstance(likes, Mapping):
        found = {key: _number(key, score) for key, score in likes.items()}
    else:
        found = {}
        for place, key in enumerate(likes):
            found.setdefault(key, -float(place))
    for key, score in found.items():
        if not isinstance(key, str):
            raise TypeError(f"likes must name items by their ID as text, not {key!r:.60}.")
        if math.isnan(score):
            raise ValueError(f"The score of item {key!r} is not a number.")
    return found


def _number(key: object, score: object) -> float:
    try:
        return float(score)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError) as error:
        raise TypeError(f"The score of item {key!r:.60} must be a number.") from error


def strengths(
    scores: Mapping[str, float], row_of: Mapping[str, int], size: int
) -> NDArray[np.float64]:
    """How much each entry is liked: the share of the menu that scores lower.

    So only the order counts. Every recommender has a scale of its own, and many give numbers that
    mean nothing outside it. An item without a score is below every other, as is one that was ruled
    out with minus infinity.
    """
    best = np.full(size, -np.inf)
    for key, score in scores.items():
        if key in row_of:
            best[row_of[key]] = max(best[row_of[key]], score)
    return np.searchsorted(np.sort(best), best, side="left") / max(size, 1)
