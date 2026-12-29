"""What an app reports about the people who used a menu."""

from __future__ import annotations

from dataclasses import dataclass

from tekmor.words import whole


@dataclass(frozen=True)
class Visit:
    """One person's path: what they chose, in order, and the item they ended up opening, if any."""

    chosen: tuple[str, ...] = ()
    """The IDs of the categories they opened. Empty for someone who only searched."""
    found: str | None = None
    context: str | None = None
    """What they typed. Kept only when the app passes it, because it can describe a person."""

    def __post_init__(self) -> None:
        chosen = () if isinstance(self.chosen, str) else tuple(self.chosen)
        texts = (*chosen, *(text for text in (self.found, self.context) if text is not None))
        if isinstance(self.chosen, str) or not all(isinstance(text, str) for text in texts):
            raise TypeError("A visit needs a tuple of category IDs, an item ID and what was typed.")
        object.__setattr__(self, "chosen", tuple(map(whole, chosen)))
        object.__setattr__(self, "found", whole(self.found) if self.found else None)
        object.__setattr__(self, "context", whole(self.context) if self.context else None)
