"""What a catalog is made of."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from tekmor import _core
from tekmor._core import Entry
from tekmor.errors import CatalogError
from tekmor.words import whole

__all__ = ["Entry", "Item", "group_variants", "item_parts"]


@dataclass(frozen=True)
class Item:
    """One thing in the catalog. ``name`` is official and is always shown exactly as given."""

    id: str
    text: str
    name: str = ""
    fields: Mapping[str, str] = field(default_factory=dict)
    variant_of: str | None = None


def group_variants(items: Iterable[Item | Mapping[str, Any]]) -> list[Entry]:
    """The lines these items make in a menu, in catalog order. Variants share one.

    That one takes its name from the item the variants point to, or from the first variant when that
    item is not in the catalog.
    """
    return _core.group_variants(item_parts(items))


def item_parts(items: Iterable[Item | Mapping[str, Any]]) -> list[_core.ItemParts]:
    """The items as the core takes them, or an error that names the first one that is no item."""
    return [_parts(number, row) for number, row in enumerate(items)]


def _parts(number: int, row: Item | Mapping[str, Any]) -> _core.ItemParts:
    try:
        item = row if isinstance(row, Item) else Item(**row)
    except TypeError as error:
        raise CatalogError(f"Item {number} needs an id and a text: {error}") from error
    for name in ("id", "text", "name"):
        if not isinstance(getattr(item, name), str):
            raise CatalogError(f"Item {number}: {name} must be text.")
    if item.variant_of is not None and not isinstance(item.variant_of, str):
        raise CatalogError(f"Item {number}: variant_of must be the ID of an item.")
    if not isinstance(item.fields, Mapping):
        raise CatalogError(f"Item {number}: fields must be names with values.")
    fields = list(item.fields.items())
    if not all(isinstance(part, str) for pair in fields for part in pair):
        raise CatalogError(f"Item {number}: every field must be text.")
    texts = (item.id, item.text, item.name, item.variant_of or "")
    if any(whole(text) != text for text in (*texts, *(part for pair in fields for part in pair))):
        raise CatalogError(f"Item {number} has half a character in it, such as a cut emoji.")
    return item.id, item.text, item.name, fields, item.variant_of
