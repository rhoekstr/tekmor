"""Run a job of the core, and give it what only the app has: its models, its search and more.

The core never calls anything itself. It says what it needs, and goes on when that is there. Questions
for a language model are asked side by side, each in a thread of its own.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field
from functools import lru_cache
from queue import SimpleQueue
from typing import TYPE_CHECKING, Any

from tekmor.errors import (
    ContextFullError,
    GarbledReplyError,
    ModelError,
    RefusalError,
    TooLongError,
    UnusableReplyError,
)
from tekmor.words import whole

if TYPE_CHECKING:
    from tekmor import _core
    from tekmor.embedders import Embedder
    from tekmor.language import Words
    from tekmor.models import LanguageModel

log = logging.getLogger(__name__)

Search = Callable[[str, int], Iterable[str]]
"""An app's own search: the words typed and how many results are wanted, to item IDs, best first."""

Liking = Callable[[Sequence[str], Sequence[str], Sequence[str]], list[tuple[str, float]]]
"""A recommender, told what was typed, which categories are open and which items to put in order."""

WAITING = 8
"""Questions at work at once for people who wait for a screen. Past that, the core goes without."""


@dataclass(frozen=True)
class Host:
    """What an app brought along for its menu."""

    embedder: Embedder | None = None
    llm: LanguageModel | None = None
    planner: LanguageModel | None = None
    search: Search | None = None
    words: Words | None = None
    _free: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(WAITING))

    def run(
        self,
        job: _core.Job,
        *,
        likes: Liking | None = None,
        seconds: float | None = None,
    ) -> Any:
        """The result of a job. ``seconds`` is how long a person can wait for the language model."""
        replies: SimpleQueue[tuple[int, str | BaseException]] = SimpleQueue()
        failed: dict[str, ModelError] = {}
        asked = 0
        while (needs := job.step()) is not None:
            for ticket, kind, *need in needs:
                if kind in ("reply", "plan"):
                    # The core asks no more at once than it may. A daemon, so that a program that
                    # stops does not wait for the model.
                    given = (replies, ticket, kind, *need)
                    threading.Thread(target=self._reply, args=given, daemon=True).start()
                    asked += 1
                else:
                    self._answer(job, ticket, kind, need, likes, seconds)
            # Nothing goes on without an answer, unless one was given just now.
            waiting = all(kind in ("reply", "plan") for _, kind, *_ in needs)
            while asked and (waiting or not replies.empty()):
                ticket, reply = replies.get()
                asked, waiting = asked - 1, False
                if isinstance(reply, ModelError):
                    failed[str(reply)] = reply
                    job.fail(ticket, _kind(reply), str(reply))
                elif isinstance(reply, BaseException):
                    raise reply
                else:
                    job.text(ticket, reply)
        try:
            return job.result()
        except ModelError as error:
            # The app's own error says more, such as what caused it.
            raise failed.get(str(error), error) from None

    def _reply(
        self,
        replies: SimpleQueue[tuple[int, str | BaseException]],
        ticket: int,
        kind: str,
        system: str,
        prompt: str,
        shape: str,
    ) -> None:
        try:
            model = self.planner if kind == "plan" and self.planner else self.llm
            assert model is not None
            replies.put((ticket, _text(model.complete(system, prompt, _read(shape)))))
        except BaseException as error:  # For whoever waits for it, in their own thread.
            replies.put((ticket, error))

    def _answer(
        self,
        job: _core.Job,
        ticket: int,
        kind: str,
        need: Sequence[Any],
        likes: Liking | None,
        seconds: float | None,
    ) -> None:
        if kind == "vectors":
            from tekmor.embedders import packed

            assert self.embedder is not None
            job.vectors(ticket, *packed(self.embedder.vectors(need[0]), len(need[0])))
        elif kind == "words":
            assert self.words is not None
            job.words(ticket, [list(self.words(text)) for text in need[0]])
        elif kind == "quick":
            self._answer_quickly(job, ticket, need, seconds)
        else:
            # The menu works without an app's search and recommender, so a failure only gets logged.
            try:
                if kind == "search":
                    assert self.search is not None
                    job.ids(ticket, id_list(self.search(*need)))
                else:
                    assert likes is not None
                    job.scores(ticket, likes(*need))
            except Exception as error:
                whose = "own search" if kind == "search" else "recommender"
                log.warning("The app's %s failed, so the menu goes without.", whose, exc_info=True)
                job.fail(ticket, "TekmorError", str(error))

    def _answer_quickly(
        self, job: _core.Job, ticket: int, need: Sequence[Any], seconds: float | None
    ) -> None:
        """Ask the model for someone who waits. When it fails or is late, the menu goes without."""
        problem = "Too many questions are on their way."
        if self._free.acquire(blocking=seconds is None):
            answer: Future[str] = Future()
            # A daemon, so that a model that never answers cannot keep the app from closing.
            asking = threading.Thread(target=self._ask, args=(answer, *need), daemon=True)
            try:
                asking.start()
            except BaseException:
                self._free.release()
                raise
            try:
                limit = None if seconds is None else min(seconds, threading.TIMEOUT_MAX)
                job.text(ticket, answer.result(limit))
                return
            except TimeoutError:
                problem = "The model took too long."
            except Exception as error:
                log.warning("The model could not read a context.", exc_info=True)
                problem = str(error)
        job.fail(ticket, "ModelError", problem)

    def _ask(self, answer: Future[str], system: str, prompt: str, shape: str) -> None:
        try:
            assert self.llm is not None
            reply = _text(self.llm.complete(system, prompt, _read(shape)))
        except BaseException as error:  # Nothing a model does may leave the caller waiting.
            self._free.release()
            answer.set_exception(error if isinstance(error, Exception) else ModelError(str(error)))
        else:
            self._free.release()
            answer.set_result(reply)


def _kind(error: ModelError) -> str:
    """What the core calls this error, also when it is one of an app's own kinds."""
    for kind in (RefusalError, TooLongError, ContextFullError, GarbledReplyError):
        if isinstance(error, kind):
            return kind.__name__
    return "RefusalError" if isinstance(error, UnusableReplyError) else "ModelError"


def _text(reply: Any) -> str:
    if not isinstance(reply, str):
        raise TypeError(f"A language model must reply with text, not {type(reply).__name__}.")
    return whole(reply)


def run(job: _core.Job) -> Any:
    """The result of a job that needs nothing from an app."""
    return Host().run(job)


def id_list(ids: Iterable[str]) -> list[str]:
    """These IDs, or an error for anything else. Every letter of a single text would pass for one."""
    if isinstance(ids, str):
        raise TypeError("Item IDs must come as a list, not as one text.")
    found = list(ids)
    if strange := [key for key in found if not isinstance(key, str)]:
        raise TypeError(f"Item IDs must be text, not {strange[0]!r:.60}.")
    return found


@lru_cache
def _shape(text: str) -> dict[str, Any]:
    shape: dict[str, Any] = json.loads(text)
    return shape


def _read(shape: str) -> dict[str, Any]:
    return dict(_shape(shape))
