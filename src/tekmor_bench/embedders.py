"""The embedding models the benchmark uses."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from tekmor.embedders import Embedder, sentence_embedder, small_embedder

Closeness = Callable[[Sequence[str], Sequence[str]], NDArray[np.float32]]
"""How close in meaning each of the first texts is to each of the others."""


def menu_embedder() -> Embedder:
    """The sentence model. The menus being scored are built and searched with it."""
    return sentence_embedder(".cache/fastembed", file=".cache/vectors.sqlite")


def both_embedders() -> list[Embedder]:
    """For writing goals, so that neither model alone decides which items look alike."""
    return [small_embedder(), menu_embedder()]


def closeness(embedder: Embedder) -> Closeness:
    def vectors(texts: Sequence[str]) -> NDArray[np.float32]:
        rows = np.stack([np.asarray(row, dtype=np.float32) for row in embedder.vectors(texts)])
        return np.asarray(rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-12))

    return lambda texts, others: np.asarray(vectors(texts) @ vectors(others).T)
