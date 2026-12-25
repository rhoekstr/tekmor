"""The embedding models the benchmark uses."""

from __future__ import annotations

from tekmor.embedders import RememberingEmbedder, sentence_embedder, small_embedder


def menu_embedder() -> RememberingEmbedder:
    """The sentence model. The menus being scored are built and searched with it."""
    return sentence_embedder(".cache/fastembed", file=".cache/vectors.sqlite")


def both_embedders() -> list[RememberingEmbedder]:
    """For writing goals, so that neither model alone decides which items look alike."""
    return [small_embedder(), menu_embedder()]
