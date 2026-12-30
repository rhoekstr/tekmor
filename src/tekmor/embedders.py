"""The models that turn text into vectors. Anything with the same two members works in their place."""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import sys
import threading
from array import array
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from tekmor import _core, host
from tekmor.errors import SavedMenuError, TekmorError
from tekmor.files import database, download, kept

log = logging.getLogger(__name__)

Rows = Sequence[Sequence[float]] | Any
"""One row of numbers for each text. An array of NumPy or of another library is fine."""


class Embedder(Protocol):
    @property
    def name(self) -> str:
        """Saved with a menu, because vectors from two models cannot be compared."""
        ...

    def vectors(self, texts: Sequence[str]) -> Rows:
        """One vector for each text, all equally long. Tekmor remembers them."""
        ...


class BuiltIn:
    """An embedder in Tekmor's core."""

    def __init__(self, core: _core.Embedder):
        self._core = core

    @property
    def name(self) -> str:
        return self._core.name

    def vectors(self, texts: Sequence[str]) -> Rows:
        if not texts:
            return []
        width, numbers = host.run(self._core.vectors(list(texts)))
        return memoryview(numbers).cast("f", (len(texts), width))


SMALL, SENTENCE, WORDS = "potion-base-8M", "all-MiniLM-L6-v2", "words"
SOURCE = (
    "https://huggingface.co/minishlab/potion-base-8M/resolve/"
    "bf8b056651a2c21b8d2565580b8569da283cab23/"
)
SMALL_FILES = {
    "tokenizer.json": "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50",
    "model.safetensors": "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2",
}
"""The files of the small model, and what they must add up to."""


def small_embedder(folder: str | Path | None = None) -> BuiltIn:
    """The default: small and fast. Downloads 30 MB once, and keeps it in ``folder``."""
    place = Path(folder) if folder else kept() / "models" / SMALL
    files = [
        download(SOURCE + name, place / name, sha256=known) for name, known in SMALL_FILES.items()
    ]
    return BuiltIn(_core.Embedder.small(*files))


def words_embedder() -> BuiltIn:
    """Goes by shared words alone. Needs no model, and nothing is downloaded."""
    return BuiltIn(_core.Embedder.words())


class OwnEmbedder:
    """An embedder made from any function that turns texts into rows of numbers.

    With ``file`` its vectors are kept on disk, so that a menu that is opened again does not have to
    embed its catalog again. That is worth it for slow models.
    """

    def __init__(
        self, name: str, encode: Callable[[list[str]], Any], *, file: str | Path | None = None
    ):
        self.name = name
        self._encode = encode
        self._file = _VectorFile(file, name) if file else None
        self._core = _core.Embedder.host(name)

    def vectors(self, texts: Sequence[str]) -> Rows:
        known = self._file.read(texts) if self._file else {}
        if new := [text for text in dict.fromkeys(texts) if text not in known]:
            width, numbers = packed(self._encode(new), len(new))
            size = width * 4
            made = {text: numbers[n * size : (n + 1) * size] for n, text in enumerate(new)}
            known |= made
            if self._file:
                self._file.write(made)
        return [memoryview(known[text]).cast("f") for text in texts]


def sentence_embedder(
    cache: str | Path | None = None, *, file: str | Path | None = None
) -> OwnEmbedder:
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
    return OwnEmbedder(SENTENCE, lambda texts: list(model.embed(texts)), file=file)


def embedder_named(name: str) -> Embedder:
    """The embedder a saved menu was made with, when it is one of ours."""
    ours: dict[str, Callable[[], Embedder]] = {
        SMALL: small_embedder,
        SENTENCE: sentence_embedder,
        WORDS: words_embedder,
    }
    if name not in ours:
        raise SavedMenuError(f"This menu was made with {name}. Pass that embedder.")
    return ours[name]()


def core_of(embedder: Embedder) -> _core.Embedder:
    """What the core holds of an embedder, with the vectors it remembers."""
    if isinstance(embedder, BuiltIn | OwnEmbedder):
        return embedder._core
    return _core.Embedder.host(embedder.name)


def packed(rows: Any, count: int) -> tuple[int, bytes]:
    """The width of these rows, and all of their numbers in one piece."""
    try:
        if hasattr(rows, "astype"):  # An array of NumPy, or of a library that works like it.
            made = [memoryview(rows.astype("float32").tobytes()).cast("f")]
            shape = tuple(rows.shape)
        else:
            made = [memoryview(array("f", row)) for row in rows]
            shape = (len(made), len(made[0]) if made else 0)
            if any(len(row) != shape[1] for row in made):
                raise ValueError("they are not equally long")
    except (TypeError, ValueError, OverflowError) as error:
        raise TekmorError(
            f"The embedder must return one row of numbers for each text, all equally long: {error}"
        ) from error
    if len(shape) != 2 or shape[0] != count or not shape[1]:
        raise TekmorError(
            f"The embedder returned an array of shape {shape} for {count} texts. "
            "It must return one row for each text."
        )
    return shape[1], b"".join(made)


class _VectorFile:
    """Vectors on disk. Several programs can use one file."""

    def __init__(self, path: str | Path, model: str):
        self._model = model
        self._db = database(path, "vectors (key BLOB PRIMARY KEY, vector BLOB)")
        self._lock = threading.Lock()

    def read(self, texts: Sequence[str]) -> dict[str, bytes]:
        text_of = {self._key(text): text for text in texts}
        keys, found = list(text_of), {}
        with self._lock:
            for start in range(0, len(keys), 500):
                some = keys[start : start + 500]
                marks = ",".join("?" * len(some))
                query = f"SELECT key, vector FROM vectors WHERE key IN ({marks})"
                for key, vector in self._db.execute(query, some):
                    found[text_of[key]] = _turned(vector)
        return found

    def write(self, vectors: dict[str, bytes]) -> None:
        rows = [(self._key(text), _turned(vector)) for text, vector in vectors.items()]
        try:
            with self._lock, self._db:  # Commits, or rolls back when writing fails.
                self._db.execute("BEGIN IMMEDIATE")
                self._db.executemany("INSERT OR IGNORE INTO vectors VALUES (?, ?)", rows)
        except sqlite3.Error:  # A finished file may be shipped where nothing can be written.
            log.warning("New vectors could not be kept, so they are made again.", exc_info=True)

    def _key(self, text: str) -> bytes:
        return hashlib.sha256(f"{self._model}\0{text}".encode()).digest()


def _turned(vector: bytes) -> bytes:
    """In the order of bytes that files have, or back from it. On most machines that is the same."""
    if sys.byteorder == "little":
        return vector
    numbers = array("f", vector)
    numbers.byteswap()
    return numbers.tobytes()
