"""What a catalog is made of."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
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


_KEYS = tuple(field.name for field in fields(Item))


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
    if isinstance(row, Item):
        item = row
    elif not isinstance(row, Mapping):
        raise CatalogError(f"Item {number} must be a dictionary or an Item, with an id and a text.")
    else:
        if strange := next((key for key in row if key not in _KEYS), None):
            raise CatalogError(
                f"Item {number} has {strange!r}, which is not part of an item. Keep it in your own "
                f"data and look it up by the item's id. Or put it in 'fields', as text, if people "
                f"would look for things by it. An item may have {', '.join(_KEYS)}."
            )
        if missing := next((key for key in ("id", "text") if key not in row), None):
            raise CatalogError(
                f"Item {number} has no {missing}. Every item needs an id and a text."
            )
        item = Item(**row)
    for name in ("id", "text", "name"):
        if not isinstance(getattr(item, name), str):
            raise CatalogError(
                f"Item {number}: {name} must be text, not {getattr(item, name)!r:.40}."
            )
    if item.variant_of is not None and not isinstance(item.variant_of, str):
        raise CatalogError(f"Item {number}: variant_of must be the ID of an item.")
    if not isinstance(item.fields, Mapping):
        raise CatalogError(f"Item {number}: fields must be names with values.")
    pairs = list(item.fields.items())
    for name, value in pairs:
        if not (isinstance(name, str) and isinstance(value, str)):
            raise CatalogError(
                f"Item {number}: the field {name!r} must be text, not {value!r:.40}."
            )
    texts = (item.id, item.text, item.name, item.variant_of or "")
    if any(whole(text) != text for text in (*texts, *(part for pair in pairs for part in pair))):
        raise CatalogError(f"Item {number} has half a character in it, such as a cut emoji.")
    return item.id, item.text, item.name, pairs, item.variant_of
