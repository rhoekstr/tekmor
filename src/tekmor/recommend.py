"""Recommend where to open a menu, from whatever an app knows about the person and the moment."""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from tekmor.items import Entry
from tekmor.language import ENGLISH, Language
from tekmor.menu import Category
from tekmor.place import Placer
from tekmor.reader import Reader, Reading
from tekmor.tuning import Tuning
from tekmor.words import typed

log = logging.getLogger(__name__)

Chances = NDArray[np.float64]
Context = str | Mapping[str, str | None] | None
"""Plain text, or named layers with the most important first. Empty layers are left out."""


@dataclass(frozen=True)
class Start:
    """Where to open the menu, and why."""

    menu: Category
    paths: dict[str, tuple[str, ...]]
    """For each option shown, the titles above it in the full menu."""
    confidence: Literal["high", "medium", "low"]
    reason: str
    source: Literal["llm", "embeddings"]
    related: tuple[Entry, ...] = ()
    """Things that were not asked for but may serve the same need. Show them under their own heading."""


class Recommender:
    """Turns a context into a start screen. Works without a reader, only less precisely.

    The reader is only asked when it is given ``seconds`` to answer, or None for as long as it takes.
    When it takes longer or fails, closeness alone decides.
    """

    WAITING = 8
    """Readers at work at once. Past that, a caller with limited time goes by closeness alone."""

    def __init__(
        self,
        top: Category,
        placer: Placer,
        reader: Reader | None = None,
        language: Language = ENGLISH,
        tuning: Tuning | None = None,
    ):
        self._trust = (tuning or Tuning()).trust
        self._language = language
        self._placer = placer
        self._reader = reader
        self._paths = _paths(top)
        self._free = threading.Semaphore(self.WAITING)

    def place(
        self,
        context: Context,
        *,
        seconds: float | None = 0,
        likes: Mapping[str, float] | None = None,
    ) -> Start:
        layers = layers_of(context)
        chances, reading = self._estimate(layers, seconds, likes)
        menu = self._placer.screen(chances)
        reason = reading.reason if reading else ""
        return Start(
            menu=menu,
            paths={option.id: self._paths.get(option.id, ()) for option in menu.options},
            confidence=self._confidence(chances),
            reason=reason or self._language.closest.format(layers[0][1]) if layers else "",
            source="llm" if reading else "embeddings",
        )

    def chances(self, context: Context, *, seconds: float | None = 0) -> Chances:
        """How likely each entry is to be the one wanted."""
        return self._estimate(layers_of(context), seconds)[0]

    def _estimate(
        self,
        layers: Sequence[tuple[str, str]],
        seconds: float | None,
        likes: Mapping[str, float] | None = None,
    ) -> tuple[Chances, Reading | None]:
        chances = self._placer.chances(*(words for _, words in layers), likes=likes)
        reading = self._read(layers, seconds)
        if reading:
            chances = self._trust * self.guessed(reading, likes) + (1 - self._trust) * chances
        return chances, reading

    def guessed(self, reading: Reading, likes: Mapping[str, float] | None = None) -> Chances:
        """Chances from the reader's guesses. Half of each stays in the branches it named."""
        total = np.zeros(self._placer.size, dtype=np.float64)
        for guess in reading.guesses:
            anywhere = self._placer.chances(guess.words, likes=likes)
            inside = anywhere * self._placer.within(guess.branches)
            share = inside.sum()
            chances = 0.5 * anywhere + 0.5 * inside / share if share > 0 else anywhere
            total += guess.weight * chances
        return np.asarray(total / total.sum(), dtype=np.float64)

    def _read(self, layers: Sequence[tuple[str, str]], seconds: float | None) -> Reading | None:
        if self._reader is None or not layers or not self._placer.size:
            return None
        if seconds is not None and not seconds > 0:  # An app may have used up its time already.
            return None
        if not self._free.acquire(blocking=seconds is None):
            return None
        reader, answer = self._reader, Future[Reading | None]()

        def ask_reader() -> None:
            reading = None
            try:
                reading = reader.read(layers)
            except BaseException:  # Nothing a model does may leave the caller waiting.
                log.warning("The model could not read a context.", exc_info=True)
            self._free.release()
            answer.set_result(reading)

        # A daemon, so that a model that never answers cannot keep the app from closing.
        try:
            threading.Thread(target=ask_reader, daemon=True).start()
        except RuntimeError:  # The system has no thread to spare.
            self._free.release()
            log.warning("The model could not be asked about a context.", exc_info=True)
            return None
        try:
            reading = answer.result(
                None if seconds is None else min(seconds, threading.TIMEOUT_MAX)
            )
        except TimeoutError:
            return None
        return reading if reading and reading.guesses else None

    def _confidence(self, chances: Chances) -> Literal["high", "medium", "low"]:
        """From the chance held by the five likeliest things, which tracked success on tuning contexts."""
        held = float(np.sort(chances)[-5:].sum())
        return "high" if held >= 0.5 else "medium" if held >= 0.25 else "low"


def _paths(top: Category) -> dict[str, tuple[str, ...]]:
    """The titles above every option. Of several homes the first counts, which is in the main menu."""
    paths: dict[str, tuple[str, ...]] = {top.id: ()}

    def walk(category: Category, above: tuple[str, ...]) -> None:
        for option in category.options:
            paths.setdefault(option.id, above)
            if isinstance(option, Category):
                walk(option, (*above, option.title))

    walk(top, ())
    return paths


def layers_of(context: Context) -> list[tuple[str, str]]:
    """The name and words of every layer that says something."""
    layers = context if isinstance(context, Mapping) else {"context": context}
    return [(name, words) for name, value in layers.items() if (words := typed(value)).strip()]
