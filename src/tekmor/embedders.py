"""The models that turn text into vectors. Anything with the same two members works in their place."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from tekmor.errors import SavedMenuError, TekmorError
from tekmor.models import database
from tekmor.vectors import Vectors, checked


class Embedder(Protocol):
    @property
    def name(self) -> str:
        """Saved with a menu, because vectors from two models cannot be compared."""
        ...

    def vectors(self, texts: Sequence[str]) -> Vectors:
        """One unit vector for each text."""
        ...


class _VectorFile:
    """Vectors on disk, so that a menu opened again does not have to embed its catalog again."""

    def __init__(self, path: str | Path, model: str):
        self._model = model
        self._db = database(path, "vectors (key BLOB PRIMARY KEY, vector BLOB)")

    def read(self, texts: Sequence[str]) -> dict[str, Vectors]:
        text_of = {self._key(text): text for text in texts}
        keys, found = list(text_of), {}
        for start in range(0, len(keys), 500):
            some = keys[start : start + 500]
            marks = ",".join("?" * len(some))
            for key, blob in self._db.execute(
                f"SELECT key, vector FROM vectors WHERE key IN ({marks})", some
            ):
                found[text_of[key]] = np.frombuffer(blob, dtype=np.float32)
        return found

    def write(self, vectors: dict[str, Vectors]) -> None:
        rows = [(self._key(text), vector.tobytes()) for text, vector in vectors.items()]
        with self._db:  # Commits, or rolls back when writing fails.
            self._db.execute("BEGIN IMMEDIATE")
            self._db.executemany("INSERT OR IGNORE INTO vectors VALUES (?, ?)", rows)

    def _key(self, text: str) -> bytes:
        return hashlib.sha256(f"{self._model}\0{text}".encode()).digest()


class RememberingEmbedder:
    """Turns text into unit vectors, and remembers the most recent ones.

    With ``file`` it also keeps them all on disk. That is worth it for slow models.
    """

    def __init__(
        self,
        name: str,
        encode: Callable[[list[str]], Vectors],
        remember: int = 100_000,
        file: str | Path | None = None,
    ):
        self.name = name
        self._encode = checked(lambda texts: encode(list(texts)))
        self._remember = remember
        self._known: dict[str, Vectors] = {}
        self._file = _VectorFile(file, name) if file else None
        self._lock = threading.Lock()

    def vectors(self, texts: Sequence[str]) -> Vectors:
        if not len(texts):
            raise ValueError("There is nothing to embed.")
        with self._lock:
            new = [text for text in dict.fromkeys(texts) if text not in self._known]
            if new and self._file:
                self._known.update(self._file.read(new))
                new = [text for text in new if text not in self._known]
            if new:
                raw = self._encode(new)
                lengths = np.linalg.norm(raw, axis=1, keepdims=True)
                made = dict(zip(new, raw / np.maximum(lengths, 1e-12), strict=True))
                self._known.update(made)
                if self._file:
                    self._file.write(made)
            try:
                found = np.stack([self._known[text] for text in texts])
            except ValueError as error:
                raise TekmorError(
                    f"Not all vectors by {self.name} have the same length. Were some kept in a file "
                    "by another model with that name?"
                ) from error
            for text in list(self._known)[: max(0, len(self._known) - self._remember)]:
                del self._known[text]
        return found

    def closeness(self, text: str, others: Sequence[str]) -> Vectors:
        scores: Vectors = self.vectors(others) @ self.vectors([text])[0]
        return scores


SMALL, SENTENCE = "potion-base-8M", "all-MiniLM-L6-v2"


def small_embedder() -> RememberingEmbedder:
    """The default: small and fast. Needs ``pip install tekmor[embed]``, and downloads 30 MB once."""
    try:
        from model2vec import StaticModel
    except ImportError as error:
        raise TekmorError(
            "No embedding model. Run `pip install 'tekmor[embed]'`, or pass your own embedder."
        ) from error
    model = StaticModel.from_pretrained(f"minishlab/{SMALL}")
    return RememberingEmbedder(SMALL, lambda texts: model.encode(texts))


def sentence_embedder(
    cache: str | Path | None = None, *, file: str | Path | None = None
) -> RememberingEmbedder:
    """Slower and better. Needs ``pip install tekmor[sentence]``, and downloads 90 MB once.

    Pass a ``file`` to keep vectors in. Without one, a large menu takes a minute to open.
    """
    try:
        from fastembed import TextEmbedding
    except ImportError as error:
        raise TekmorError("Run `pip install 'tekmor[sentence]'` to use this embedder.") from error
    model = TextEmbedding(
        f"sentence-transformers/{SENTENCE}", cache_dir=str(cache) if cache else None
    )
    return RememberingEmbedder(
        SENTENCE, lambda texts: np.stack(list(model.embed(texts))), file=file
    )


def embedder_named(name: str) -> Embedder:
    """The embedder a saved menu was made with, when it is one of ours."""
    made = {SMALL: small_embedder, SENTENCE: sentence_embedder}.get(name)
    if made is None:
        raise SavedMenuError(f"This menu was made with {name}. Pass that embedder.")
    return made()
