"""Everything that depends on the language of a catalog. The rest of Tekmor knows nothing about it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from string import punctuation

from tekmor.wordsearch import english_words

Words = Callable[[str], Iterable[str]]
"""Splits a text into the words that count in a search, in the form in which they are compared."""


@dataclass(frozen=True)
class Language:
    """The words, limits and labels of one language. What is not given is as in English.

    The embedder and the model must know the language too, and those are passed in on their own.
    """

    name: str = "English"
    """Saved with a menu, because words split in two ways cannot be compared."""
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

    by: str = "By {}"
    """The heading of another way to look. The braces stand for its title, such as "Author"."""
    similar: str = "Similar"
    same_way: str = "Same {}"
    similar_way: str = "Similar {}"
    other: str = "Other"
    group: str = "Group {}"
    """A heading when there is nothing better, with its number."""
    everything: str = "Everything, by category"
    closest: str = "Closest in meaning to: {}"

    def __post_init__(self) -> None:
        if min(self.heading_words, self.heading_letters, self.name_words, self.name_letters) < 1:
            raise ValueError("Headings and names need room for at least one word and one letter.")
        for label in ("by", "same_way", "similar_way", "group", "closest"):
            if getattr(self, label).count("{}") != 1:
                raise ValueError(
                    f"The label {label!r} needs one pair of braces for what goes in it."
                )

    def told(self, system: str) -> str:
        """What a model is told, with the note and with limits that are not the usual ones."""
        usual = ENGLISH
        lines = [self.note] if self.note else []
        if (self.heading_words, self.heading_letters) != (
            usual.heading_words,
            usual.heading_letters,
        ):
            lines.append(
                f"Here a heading has at most {self.heading_words} words and {self.heading_letters} "
                "letters, whatever is said above."
            )
        if (self.name_words, self.name_letters) != (usual.name_words, usual.name_letters):
            lines.append(
                f"Here a short name has at most {self.name_words} words and {self.name_letters} "
                "letters, whatever is said above."
            )
        return "\n\n".join([system, *lines])

    def counted(self, text: str) -> Counter[str]:
        """How often each word is used. Kept for the next time, so never change what this returns."""
        return _counted(self.words, text)

    def fits_a_menu(self, name: str) -> bool:
        """Whether an official name is short enough to stand in a menu as it is."""
        return count_words(name) <= self.name_words and len(name) <= self.name_letters

    def tidy(self, text: str) -> str:
        """One space between words, "&" for "and", and no full stop."""
        parts = ("&" if part.lower() in self.joining else part for part in text.split())
        return " ".join(parts).strip(" .")

    def heading_problem(self, text: str) -> str:
        """Why a heading cannot be used, or nothing when it can."""
        if problem := _problem(text, self.heading_words, self.heading_letters):
            return problem
        if "," in text or "/" in text:
            return "is a list"
        if any(word.strip(punctuation) in self.vague for word in text.lower().split()):
            return "is vague"
        return ""

    def name_problem(self, text: str) -> str:
        """Why a short name cannot be used, or nothing when it can."""
        return _problem(text, self.name_words, self.name_letters)

    def says_nothing(self, value: str) -> bool:
        return value.casefold() in self.nothing or value.casefold() in self.vague


def count_words(text: str) -> int:
    """Words as they are read. A lone "&" does not count."""
    return sum(part != "&" for part in text.split())


def repeated(texts: Sequence[str]) -> set[str]:
    """Texts used more than once, whatever their capitals."""
    counts = Counter(text.casefold() for text in texts if text)
    return {text for text, count in counts.items() if count > 1}


def _problem(text: str, words: int, letters: int) -> str:
    if not text:
        return "is missing"
    if not any(map(str.isalnum, text)):
        return "has no words"
    if count_words(text) > words:
        return f"has more than {words} words"
    if len(text) > letters:
        return f"has more than {letters} letters"
    return ""


@lru_cache(maxsize=50_000)
def _counted(words: Words, text: str) -> Counter[str]:
    return Counter(words(text))


ENGLISH = Language()
