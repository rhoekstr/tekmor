"""The models Tekmor can use. Anything with the same two methods works in their place."""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from tekmor.errors import (
    ContextFullError,
    GarbledReplyError,
    ModelError,
    RefusalError,
    TekmorError,
    TooLongError,
)
from tekmor.files import database
from tekmor.words import whole

log = logging.getLogger(__name__)

Schema = dict[str, Any]

LONGEST_PAUSE = 60
"""Seconds to wait at most when a busy server says when to come back."""
REFUSALS = ("guardrail", "unsafe", "refusal", "refused to answer", "refused to respond")
"""How servers say in an error that the model declined. Servers that are down say "refused" too."""


class LanguageModel(Protocol):
    @property
    def name(self) -> str: ...

    def complete(self, system: str, user: str, schema: Schema | None = None) -> str:
        """The reply's text. With a schema, the text is JSON of that shape.

        Raise ``RefusalError`` when the model declines and ``TooLongError`` when it is cut off, so
        that Tekmor can ask about fewer things. Raise ``ModelError`` when it cannot be reached.
        """
        ...


class ServerModel:
    """Any server that speaks the OpenAI chat format: `fm serve`, Ollama, LM Studio, llama.cpp."""

    def __init__(
        self,
        url: str,
        model: str,
        *,
        key: str | None = None,
        seconds: float = 120,
        tries: int = 3,
        max_tokens: int = 12_000,
    ):
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError(
                f"The address of a server starts with http:// or https://, not {url!r}."
            )
        if tries < 1:
            raise ValueError("A server needs at least one try to answer anything.")
        self.name = model
        self._url = f"{url.rstrip('/')}/chat/completions"
        self._key = key.strip() if key else ""
        if not (self._key.isascii() and self._key.isprintable()):
            # Said here, because Python's own error would show the key.
            raise ValueError(
                "The key has a character in it that no key can have, such as a new line."
            )
        self._seconds = seconds
        self._tries = tries
        self._max_tokens = max_tokens

    def complete(self, system: str, user: str, schema: Schema | None = None) -> str:
        body: dict[str, Any] = {
            "model": self.name,
            "stream": False,
            "temperature": 0,
            "max_tokens": self._max_tokens,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": schema},
            }
            # Some servers ignore the format, so the prompt asks for it too.
            system = f"{system}\n\nReply with JSON only, in this shape: {json.dumps(schema)}"
        body["messages"] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        try:
            choice = self._send(body)["choices"][0]
            message, reason = choice["message"], choice.get("finish_reason")
            refused, content = message.get("refusal"), message.get("content")
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise ModelError(f"{self._url} did not reply in the OpenAI chat format.") from error
        if refused or reason == "content_filter":
            raise RefusalError(f"{self.name} declined to answer.")
        if reason == "length":
            raise TooLongError(f"{self.name} stopped early: its reply was too long.")
        text = str(content or "")
        return _without_fence(text) if schema is not None else text

    def _send(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        request = urllib.request.Request(self._url, json.dumps(body).encode(), headers)
        if self._key:
            # Not passed on when the server sends us to another address, which may be anyone's.
            request.add_unredirected_header("Authorization", f"Bearer {self._key}")
        for attempt in range(1, self._tries + 1):
            pause = 0.5 * 2**attempt
            try:
                with urllib.request.urlopen(request, timeout=self._seconds) as reply:
                    answer: dict[str, Any] = json.load(reply)
                    return answer
            except urllib.error.HTTPError as error:
                problem = self._explain(error.code, _detail(error))
                if attempt == self._tries or not (error.code == 429 or error.code >= 500):
                    raise problem from error
                if isinstance(problem, RefusalError | ContextFullError):
                    raise problem from error
                pause = max(pause, _asked_pause(error))
            except (OSError, http.client.HTTPException) as error:
                if attempt == self._tries:
                    raise ModelError(f"No answer from {self._url}{self._why(error)}") from error
            except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
                raise ModelError(f"{self._url} did not reply with JSON.") from error
            time.sleep(pause)
        raise AssertionError("unreachable")

    def _why(self, error: Exception) -> str:
        # One that was too late to connect at all comes as a URLError, and may well be down.
        if isinstance(error, TimeoutError):
            return (
                f" within {self._seconds:g} seconds. Give it more `seconds`, or ask it fewer "
                "questions at once with `workers`."
            )
        return ". Is it running?"

    def _explain(self, code: int, detail: str) -> ModelError:
        text = detail.lower()
        if "context size" in text or "context window" in text or "context length" in text:
            return ContextFullError(f"The prompt is too long for {self.name}.")
        if any(words in text for words in REFUSALS):
            return RefusalError(f"{self.name} declined to answer.")
        if self._key:  # Some servers repeat a key that they do not accept.
            detail = detail.replace(self._key, "(key)")
        return ModelError(f"{self.name} failed with {code}: {detail[:200]}")


class ClaudeModel:
    """Claude through Anthropic's API. Needs ``pip install tekmor[claude]`` and costs money."""

    def __init__(
        self,
        model: str = "claude-haiku-5-5",
        *,
        effort: str = "low",
        max_tokens: int = 12_000,
        client: Any = None,
    ):
        if client is None:
            try:
                import anthropic
            except ImportError as error:
                raise TekmorError("Run `pip install 'tekmor[claude]'` to use Claude.") from error
            client = anthropic.Anthropic(max_retries=4)
        self._client = client
        self._model = model
        self._effort = effort
        self._max_tokens = max_tokens
        self.name = f"{model}-{effort}"

    def complete(self, system: str, user: str, schema: Schema | None = None) -> str:
        config: dict[str, Any] = {"effort": self._effort}
        if schema is not None:
            config["format"] = {"type": "json_schema", "schema": schema}
        try:
            reply = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config=config,
            )
        except Exception as error:
            if "prompt is too long" in str(error).lower():
                raise ContextFullError(f"The prompt is too long for {self.name}.") from error
            raise ModelError(f"{self.name} failed: {error}") from error
        if reply.stop_reason == "refusal":
            raise RefusalError(f"{self.name} declined to answer.")
        if reply.stop_reason == "max_tokens":
            raise TooLongError(f"{self.name} stopped early: its reply was too long.")
        if reply.stop_reason == "model_context_window_exceeded":
            raise ContextFullError(f"The prompt left {self.name} too little room to reply.")
        if reply.stop_reason == "schema_enforcement_failed":
            raise GarbledReplyError(f"{self.name} did not reply in the shape that was asked for.")
        if reply.stop_reason != "end_turn":
            raise ModelError(f"{self.name} stopped early: {reply.stop_reason}.")
        return "".join(block.text for block in reply.content if block.type == "text")


class CachedModel:
    """Keeps every usable reply on disk. A build that was interrupted goes on where it stopped, for free."""

    def __init__(self, inner: LanguageModel, path: Path | str):
        self._inner = inner
        self.name = inner.name
        self._lock = threading.Lock()
        self._asking: dict[str, threading.Lock] = {}
        """One lock for each question on its way, so that asking it twice at once pays once."""
        self._db = database(
            path, "replies (key TEXT PRIMARY KEY, model TEXT, reply TEXT, refused INTEGER)"
        )
        self.asked = 0

    def complete(self, system: str, user: str, schema: Schema | None = None) -> str:
        parts = json.dumps([self.name, system, user, schema], sort_keys=True)
        key = hashlib.sha256(parts.encode("utf-8")).hexdigest()
        with self._lock:
            row = self._kept(key)
            if row is None:
                turn = self._asking.setdefault(key, threading.Lock())
        if row is None:
            with turn:
                row = self._ask(key, system, user, schema)
        reply, refused = row
        if refused:
            raise RefusalError(reply)
        return reply

    def _kept(self, key: str) -> tuple[str, int] | None:
        query = "SELECT reply, refused FROM replies WHERE key = ?"
        row: tuple[str, int] | None = self._db.execute(query, (key,)).fetchone()
        return row

    def _ask(self, key: str, system: str, user: str, schema: Schema | None) -> tuple[str, int]:
        """Ask the model, unless someone else did while this question waited its turn."""
        with self._lock:
            if row := self._kept(key):
                return row
        try:
            row = (whole(self._inner.complete(system, user, schema)), 0)
        except RefusalError as refusal:
            row = (str(refusal), 1)
        except BaseException:
            with self._lock:
                self._asking.pop(key, None)
            raise
        with (
            self._lock
        ):  # Kept before the question is free, or someone else would pay for it again.
            self.asked += 1
            if row[1] or _is_usable(row[0], schema):
                self._keep(key, row)
            self._asking.pop(key, None)
        return row

    def _keep(self, key: str, row: tuple[str, int]) -> None:
        try:
            self._db.execute(
                "INSERT OR REPLACE INTO replies VALUES (?, ?, ?, ?)", (key, self.name, *row)
            )
        except sqlite3.Error:  # It was paid for, so use it all the same.
            log.warning("A reply could not be kept, so it may be asked for again.", exc_info=True)


def _is_usable(reply: str, schema: Schema | None) -> bool:
    """Whether it is worth keeping. One that is empty or cut off should be asked for again."""
    if schema is None:
        return bool(reply.strip())
    try:
        json.loads(reply)
    except (ValueError, RecursionError):
        return False
    return True


def _asked_pause(error: urllib.error.HTTPError) -> float:
    """How many seconds a busy server asks us to wait, or 0 when it does not say."""
    try:
        seconds = float(error.headers.get("Retry-After") or 0)
    except ValueError:
        return 0
    return min(max(seconds, 0), LONGEST_PAUSE) if math.isfinite(seconds) else 0


def _detail(error: urllib.error.HTTPError) -> str:
    """What the server said about its error, or nothing when that breaks off."""
    try:
        return error.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        return ""


def _without_fence(text: str) -> str:
    """Small models like to wrap JSON in a code block."""
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        return text[3:-3].removeprefix("json").strip()
    return text
