"""Divide items into groups of similar meaning, with limits on how lopsided the groups can be."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

from tekmor.menu import MIN_CATEGORY_SIZE
from tekmor.vectors import Vectors

Groups = NDArray[np.int64]
"""The number of its group, for each row."""

ROUNDS = 25


def nearest_with_room(scores: Vectors, room: int) -> Groups:
    """Give each row its best column, but no column more than ``room`` rows.

    Rows with the most to lose from a second choice go first.
    """
    order = np.argsort(-scores, axis=1, kind="stable")
    rows = np.arange(len(scores))
    if scores.shape[1] == 1:
        return np.zeros(len(scores), dtype=np.int64)
    regret = scores[rows, order[:, 0]] - scores[rows, order[:, 1]]
    left = [room] * scores.shape[1]
    groups = np.zeros(len(scores), dtype=np.int64)
    for row in np.argsort(-regret, kind="stable"):
        group = next(int(g) for g in order[row] if left[g] > 0)
        groups[row] = group
        left[group] -= 1
    return groups


def absorb_small(groups: Groups, scores: Vectors) -> Groups:
    """Move the members of groups that are too small to their next best group."""
    groups = groups.copy()
    while True:
        sizes = np.bincount(groups, minlength=scores.shape[1])
        small = [g for g in range(len(sizes)) if 0 < sizes[g] < MIN_CATEGORY_SIZE]
        if not small or np.count_nonzero(sizes) == 1:
            return groups
        gone = min(small, key=lambda g: sizes[g])
        open_groups = np.flatnonzero((sizes > 0) & (np.arange(len(sizes)) != gone))
        members = np.flatnonzero(groups == gone)
        groups[members] = open_groups[scores[np.ix_(members, open_groups)].argmax(axis=1)]


def room_for(items: int, ways: int, slack: float) -> int:
    return max(MIN_CATEGORY_SIZE, math.ceil(slack * items / ways))


def split(vectors: Vectors, ways: int, *, slack: float) -> Groups:
    """K-means on directions, with a size limit of ``slack`` times an even share."""
    rng = np.random.default_rng(0)
    centers = vectors[[int(rng.integers(len(vectors)))]]
    while len(centers) < ways:
        far = np.maximum(1 - (vectors @ centers.T).max(axis=1), 0) ** 2
        chance = far / far.sum() if far.sum() > 0 else None
        centers = np.vstack([centers, vectors[[int(rng.choice(len(vectors), p=chance))]]])
    room = room_for(len(vectors), ways, slack)
    groups = np.full(len(vectors), -1, dtype=np.int64)
    for _ in range(ROUNDS):
        scores = vectors @ centers.T
        new = nearest_with_room(scores, room)
        if np.array_equal(new, groups):
            break
        groups = new
        for group in range(ways):
            members = vectors[groups == group]
            if len(members):
                middle = members.mean(axis=0)
                centers[group] = middle / max(float(np.linalg.norm(middle)), 1e-12)
    return absorb_small(groups, vectors @ centers.T)
