"""What a model has said about a catalog."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace

from tekmor.items import Entry


@dataclass(frozen=True)
class Level:
    """One way of describing things. ``values`` is the full list for a broad level, else examples."""

    name: str
    question: str
    values: tuple[str, ...]
    closed: bool


@dataclass(frozen=True)
class Description:
    levels: tuple[str, ...]
    """One descriptor per level, in the guide's order. Empty where the model gave none."""
    also: tuple[str, ...] = ()
    """Other words people use for the same thing."""
    sentences: tuple[str, ...] = ()
    """What it is, for someone who cannot name it, and what sets it apart from its lookalikes. In that
    order, and empty where the model gave none."""
    short: str = ""
    """At most four words, when the official name is longer than that."""
    nearby: tuple[str, ...] = ()
    """Searches by people who would be glad to find it, but would not think to ask for it."""
    unclear: bool = False
    """Whether the name alone does not say what the thing is."""
    lookalikes: tuple[str, ...] = ()
    """IDs of the closest others when this was written. The second sentence tells it from those."""


@dataclass(frozen=True)
class Described:
    """A catalog with a description for every entry."""

    levels: tuple[Level, ...]
    by_id: dict[str, Description]
    words: Mapping[str, str] = field(default_factory=dict)
    """What to know about words in the names that mislead, by the word in the form it is counted in."""

    def about(self, entry_id: str) -> Description:
        """What was said about an entry, or an empty description when it has none yet."""
        return self.by_id.get(entry_id) or Description(("",) * len(self.levels))

    def only(self, entry_ids: Collection[str]) -> Described:
        """The same, for these entries alone."""
        return replace(self, by_id={k: a for k, a in self.by_id.items() if k in entry_ids})

    def differing(self, earlier: Described | None) -> tuple[str, ...]:
        """Entries that are described in other words than before."""
        old = earlier.by_id if earlier else {}

        def said(about: Description | None) -> Description | None:
            return replace(about, lookalikes=()) if about else None

        return tuple(
            sorted(k for k, about in self.by_id.items() if said(about) != said(old.get(k)))
        )

    def enrich(self, entries: Sequence[Entry]) -> list[Entry]:
        """The same entries, with a short name and with their descriptors in the text."""
        return [
            replace(entry, text=self._text(entry), short=self.about(entry.id).short)
            for entry in entries
        ]

    def _text(self, entry: Entry) -> str:
        about = self.about(entry.id)
        # The sentences go first, because embedding models stop reading long texts partway.
        parts = [*about.sentences, ", ".join(about.also), *reversed(about.levels)]
        if entry.text != entry.name:
            parts.append(entry.text)
        return ". ".join(part for part in parts if part) or entry.text
