"""Make text from outside safe to use: what people type, and what models write."""

from __future__ import annotations


def whole(text: str) -> str:
    """The text without half characters.

    A program that cuts text in the middle of an emoji leaves half of it. No file can hold that.
    """
    try:
        text.encode()
    except UnicodeEncodeError:
        # Two halves that belong together become one character again.
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")
    return text


def typed(text: str | None) -> str:
    """What someone typed, or nothing for None, as an empty profile field often is."""
    if text is None:
        return ""
    if not isinstance(text, str):
        raise TypeError(f"This must be text, not {type(text).__name__}: {text!r:.60}")
    return whole(text)
