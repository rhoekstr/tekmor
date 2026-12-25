"""What a catalog is made of."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Item:
    """One thing in the catalog. ``name`` is official and is always shown exactly as given."""

    id: str
    text: str
    name: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)
    variant_of: str | None = None

    @property
    def shown_name(self) -> str:
        return self.name or self.text


@dataclass(frozen=True)
class Entry:
    """One line in a menu: a single item, or a group of variants behind a picker."""

    id: str
    name: str
    text: str
    item_ids: tuple[str, ...]
    hint: str = ""
    short: str = ""
    """A name of at most four words, for when the official one is too long for a menu."""
    category: str = ""
    """Where the owner of the catalog keeps it. Only used when the name alone is unclear."""

    @property
    def label(self) -> str:
        """What a menu shows."""
        name = self.short or self.name
        return f"{name}: {self.hint}" if self.hint else name

    @property
    def explained(self) -> str:
        """The text, with the owner's category when there is one."""
        return f"{self.text}. Listed under {self.category}" if self.category else self.text

    @property
    def full(self) -> str:
        """The official name, with the hint. What a model gets to see."""
        return f"{self.name}: {self.hint}" if self.hint else self.name

    @property
    def embedded(self) -> str:
        """What is turned into a vector to compare it with others."""
        return self.name if self.text == self.name else f"{self.name}. {self.text}"

    def summary(self, longest: int) -> str:
        """The name and the start of the text. The name alone when the text adds nothing."""
        if self.text == self.name:
            return self.name
        return f"{self.name}: {' '.join(self.text.split())[:longest]}"


def group_variants(items: Iterable[Item]) -> list[Entry]:
    """Combine items that share ``variant_of`` into one entry, in catalog order.

    The entry takes its name from the item the variants point to, or from the first variant when
    that item is not in the catalog.
    """
    groups: dict[str, list[Item]] = defaultdict(list)
    seen: set[str] = set()
    for item in items:
        if item.id in seen:
            raise ValueError(f"Two items share the id {item.id!r}.")
        seen.add(item.id)
        groups[item.variant_of or item.id].append(item)
    entries = []
    for key, members in groups.items():
        lead = next((item for item in members if item.id == key), members[0])
        ids = tuple(item.id for item in members)
        entries.append(
            Entry(
                key,
                lead.shown_name,
                lead.text,
                ids,
                lead.fields.get("hint", ""),
                category=lead.fields.get("category", ""),
            )
        )
    return entries
