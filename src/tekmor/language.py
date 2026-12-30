"""Everything that depends on the language of a catalog. The rest of Tekmor knows nothing about it."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import KW_ONLY, dataclass

from tekmor import _core
from tekmor._core import english_words, plain_words

Words = Callable[[str], Iterable[str]]
"""Splits a text into the words that count in a search, in the form in which they are compared."""


@dataclass(frozen=True)
class Language:
    """The words, limits and labels of one language. What is not given is as in English.

    The embedder and the model must know the language too, and those are passed in on their own.
    """

    name: str = "English"
    """Saved with a menu, because words split in two ways cannot be compared."""
    _: KW_ONLY
    words: Words = english_words
    note: str = ""
    """Added to everything the models are told, such as "Write everything in Welsh"."""

    heading_words: int = 2
    heading_letters: int = 24
    name_words: int = 4
    name_letters: int = 36

    joining: frozenset[str] = frozenset(["and"])
    """Written as "&" in a heading."""
    vague: frozenset[str] = frozenset(
        [
            "other",
            "others",
            "misc",
            "miscellaneous",
            "various",
            "general",
            "more",
            "stuff",
            "things",
        ]
    )
    """No heading may use these."""
    nothing: frozenset[str] = frozenset(
        ["none", "n/a", "na", "unknown", "unspecified", "not applicable", "any", "all"]
    )
    """What a model writes when it has nothing to say. Not worth a heading, and neither is a vague
    word alone."""
    small: frozenset[str] = frozenset(
        ["and", "for", "the", "with", "from", "not", "other", "all", "per"]
    )
    """Words in names that say nothing about a thing. Used for headings made without a model."""

    similar: str = "Similar"
    """The heading of things that are close in meaning to the one that is open."""
    other: str = "Other"
    group: str = "Group {}"
    """A heading when there is nothing better, with its number."""
    everything: str = "Everything, by category"
    closest: str = "Closest in meaning to: {}"

    def __post_init__(self) -> None:
        self._for_core()

    def _for_core(self) -> _core.Language:
        built_in: dict[Words, str] = {english_words: "english", plain_words: "plain"}
        limits = (self.heading_words, self.heading_letters, self.name_words, self.name_letters)
        if min(limits) < 0:
            raise ValueError("Headings and names need room for at least one word and one letter.")
        return _core.Language(
            self.name,
            built_in.get(self.words, "own"),
            self.note,
            limits,
            set(self.joining),
            set(self.vague),
            set(self.nothing),
            set(self.small),
            (self.similar, self.other, self.group, self.everything, self.closest),
        )


ENGLISH = Language()
