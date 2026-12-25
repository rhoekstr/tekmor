"""How long a heading or a name may be. Models are told these limits, and code enforces them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from string import punctuation

HEADING_WORDS = 2
HEADING_LETTERS = 24
NAME_WORDS = 4
NAME_LETTERS = 36
VAGUE = frozenset(
    ["other", "others", "misc", "miscellaneous", "various", "general", "more", "stuff", "things"]
)


def count_words(text: str) -> int:
    """Words as they are read. A lone "&" does not count."""
    return sum(part != "&" for part in text.split())


def fits_a_menu(name: str) -> bool:
    """Whether an official name is short enough to stand in a menu as it is."""
    return count_words(name) <= NAME_WORDS and len(name) <= NAME_LETTERS


def tidy(text: str) -> str:
    """One space between words, "&" for "and", and no full stop."""
    return " ".join("&" if part.lower() == "and" else part for part in text.split()).strip(" .")


def heading_problem(text: str) -> str:
    """Why a heading cannot be used, or nothing when it can."""
    if problem := name_problem(text, HEADING_WORDS, HEADING_LETTERS):
        return problem
    if "," in text or "/" in text:
        return "is a list"
    if any(word.strip(punctuation) in VAGUE for word in text.lower().split()):
        return "is vague"
    return ""


def name_problem(text: str, words: int = NAME_WORDS, letters: int = NAME_LETTERS) -> str:
    """Why a short name cannot be used, or nothing when it can."""
    if not text:
        return "is missing"
    if not any(map(str.isalnum, text)):
        return "has no words"
    if count_words(text) > words:
        return f"has more than {words} words"
    if len(text) > letters:
        return f"has more than {letters} letters"
    return ""


def repeated(texts: Sequence[str]) -> set[str]:
    """Texts used more than once, whatever their capitals."""
    counts = Counter(text.casefold() for text in texts if text)
    return {text for text, count in counts.items() if count > 1}
