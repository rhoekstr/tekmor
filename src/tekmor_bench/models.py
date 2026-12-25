"""The paid model behind the benchmark, under a spending cap."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, ClassVar

from tekmor.errors import ContextFullError, ModelError, RefusalError, TooLongError
from tekmor.models import CachedModel, Schema
from tekmor.models import LanguageModel as Model
from tekmor_bench.spend import Price, SpendGuard, project_guard

__all__ = ["HAIKU", "CachedModel", "ClaudeModel", "Model", "kept_claude"]

HAIKU = "claude-haiku-5-5"
REPLIES = Path(".cache/claude.sqlite")


class ClaudeModel:
    """Claude through the paid API. Only models priced here can run, and only under a spend cap."""

    PRICES: ClassVar = {HAIKU: Price(input=0.10, output=0.50)}
    LONGEST_PROMPT = 100_000  # Haiku costs five times as much past this many tokens.
    TRIES = 2
    AT_ONCE = 24

    def __init__(
        self,
        guard: SpendGuard,
        model: str = HAIKU,
        *,
        max_tokens: int = 4000,
        effort: str = "low",
        thinks: bool = True,
        client: Any = None,
    ):
        if model not in self.PRICES:
            raise ValueError(f"{model} has no price listed, so its cost cannot be capped.")
        if client is None:
            import anthropic

            # A key in the shell would win over `ant auth login`, and could belong to a workspace
            # without this project's spending limit. Only this process forgets it.
            for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
                os.environ.pop(name, None)
            client = anthropic.Anthropic(max_retries=self.TRIES - 1)
        self._client = client
        self._guard = guard
        self._model = model
        self._max_tokens = max_tokens
        self._effort = effort
        self._thinks = thinks
        self._room = threading.BoundedSemaphore(self.AT_ONCE)
        # The name is part of the cache key, and more thought gives a different answer.
        self.name = model if effort == "low" else f"{model}-{effort}"
        if not thinks:
            self.name += "-at-a-glance"

    def complete(self, system: str, user: str, schema: Schema | None = None) -> str:
        try:
            return self._ask(system, user, schema, self._effort)
        except TooLongError:
            if self._effort == "low":
                raise
            # Thinking can use up the whole reply. Less of it leaves room for the answer.
            return self._ask(system, user, schema, "low")

    def _ask(self, system: str, user: str, schema: Schema | None, effort: str) -> str:
        shape = json.dumps(schema) if schema else ""
        # A token is at least one byte, so bytes are a safe upper limit. The rest is for hidden extras.
        most_input = len((system + user + shape).encode("utf-8")) + 2_000
        if most_input > self.LONGEST_PROMPT:
            raise ContextFullError(
                "Prompts this long cost five times as much. Split the work instead."
            )
        price = self.PRICES[self._model]
        held = self._guard.reserve(
            self._model, self.TRIES * price.cost(most_input, self._max_tokens)
        )
        config: dict[str, Any] = {"effort": effort}
        if schema:
            config["format"] = {"type": "json_schema", "schema": schema}
        try:
            with self._room:
                reply = self._client.messages.create(
                    model=self._model,
                    max_tokens=self._max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                    output_config=config,
                    **({} if self._thinks else {"thinking": {"type": "disabled"}}),
                )
        except Exception as error:
            # A request the API turned away was not billed. Anything else might have been.
            if 400 <= getattr(error, "status_code", 0) < 500:
                self._guard.settle(held, 0)
            raise ModelError(f"{self.name} failed: {error}") from error
        usage = reply.usage
        used_input = (
            usage.input_tokens
            + 2 * (getattr(usage, "cache_creation_input_tokens", 0) or 0)
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        )
        self._guard.settle(held, price.cost(used_input, usage.output_tokens))
        if reply.stop_reason == "refusal":
            raise RefusalError(f"{self.name} declined to answer.")
        if reply.stop_reason == "max_tokens":
            raise TooLongError(f"{self.name} stopped early: its reply was too long.")
        if reply.stop_reason != "end_turn":
            raise ModelError(f"{self.name} stopped early: {reply.stop_reason}.")
        return "".join(block.text for block in reply.content if block.type == "text")


def kept_claude(replies: Path = REPLIES, **settings: Any) -> CachedModel:
    """Claude under the project's cap. Its replies are kept, so asking the same again costs nothing."""
    return CachedModel(ClaudeModel(project_guard(), **settings), replies)
