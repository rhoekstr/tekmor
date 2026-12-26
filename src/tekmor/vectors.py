"""Texts as vectors, which are close together when the texts mean much the same."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from tekmor.errors import TekmorError

log = logging.getLogger(__name__)

Vectors = NDArray[np.float32]
Embed = Callable[[Sequence[str]], Vectors]
"""Turns texts into unit vectors, one for each."""


def checked(embed: Embed) -> Embed:
    """The same, with a clear error when an app's own embedder returns something else.

    A vector with numbers that are none, as a model may give for a text without known words, becomes
    all zeros. That is close to nothing, where the other would spoil every comparison.
    """

    def embed_checked(texts: Sequence[str]) -> Vectors:
        if not len(texts):
            return np.empty((0, 0), dtype=np.float32)
        made = embed(texts)
        try:
            vectors = np.asarray(made, dtype=np.float32)
        except (TypeError, ValueError) as error:
            raise TekmorError(
                f"The embedder must return one row of numbers for each text, all equally long: {error}"
            ) from error
        if vectors.ndim != 2 or len(vectors) != len(texts):
            raise TekmorError(
                f"The embedder returned an array of shape {vectors.shape} for {len(texts)} texts. "
                "It must return one row for each text."
            )
        broken = np.asarray(~np.isfinite(vectors).all(axis=1))
        if broken.any():
            log.warning("The embedder gave no usable vector for %d texts.", broken.sum())
            vectors = np.where(broken[:, None], np.float32(0), vectors)
        return vectors

    return embed_checked


def nearest(vectors: Vectors, rows: Sequence[int], count: int) -> list[list[int]]:
    """The closest other rows for each of ``rows``, closest first and equal ones in order."""
    count = min(count, len(vectors) - 1)
    if count < 1:
        return [[] for _ in rows]
    near: list[list[int]] = []
    for start in range(0, len(rows), 1000):  # Some at a time, to save memory.
        some = np.array(rows[start : start + 1000], dtype=np.int64)
        closeness = vectors[some] @ vectors.T
        closeness[np.arange(len(some)), some] = -np.inf
        least = np.partition(closeness, -count, axis=1)[:, -count]
        for row, limit in zip(closeness, least, strict=True):
            close = np.flatnonzero(row >= limit)
            near.append(close[np.argsort(-row[close], kind="stable")][:count].tolist())
    return near
