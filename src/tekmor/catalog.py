"""Check a catalog before any work is spent on it, whether it comes from an app or from a file."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from tekmor.described import Described
from tekmor.errors import CatalogError
from tekmor.items import Entry, Item, group_variants
from tekmor.menu import ROOT
from tekmor.words import whole


def check_items(items: Iterable[Item | Mapping[str, Any]]) -> tuple[Item, ...]:
    """The items, or an error that names the first one that cannot be used."""
    made = []
    for number, row in enumerate(items):
        try:
            item = row if isinstance(row, Item) else Item(**row)
        except TypeError as error:
            raise CatalogError(f"Item {number} needs an id and a text: {error}") from error
        for name in ("id", "text", "name"):
            if not isinstance(getattr(item, name), str):
                raise CatalogError(f"Item {number}: {name} must be text.")
        if not item.id.strip() or not item.text.strip():
            raise CatalogError(f"Item {number} has an empty id or text.")
        if item.variant_of is not None and not isinstance(item.variant_of, str):
            raise CatalogError(f"Item {number}: variant_of must be the ID of an item.")
        if item.id.startswith(ROOT) or (item.variant_of or "").startswith(ROOT):
            raise CatalogError(
                f"Item {number}: IDs that start with {ROOT!r} are kept for categories."
            )
        if not isinstance(item.fields, Mapping):
            raise CatalogError(f"Item {number}: fields must be names with values.")
        if not all(isinstance(part, str) for pair in item.fields.items() for part in pair):
            raise CatalogError(f"Item {number}: every field must be text.")
        texts = (item.id, item.text, item.name, item.variant_of or "")
        if any(whole(text) != text for text in (*texts, *item.fields, *item.fields.values())):
            raise CatalogError(f"Item {number} has half a character in it, such as a cut emoji.")
        # On one line, because the model gets names in numbered lists, one to a line.
        name = " ".join(item.name.splitlines()) if item.name.strip() else ""
        # A copy, so that an app can go on changing its own.
        made.append(replace(item, name=name, fields=dict(item.fields)))
    group(made)
    return tuple(made)


def check_variants(items: Iterable[Item]) -> None:
    """A variant points to the item it is a variant of, never to another variant."""
    lead_of = {item.id: item.variant_of or item.id for item in items}
    for item_id, lead in lead_of.items():
        if lead_of.get(lead, lead) != lead:
            raise CatalogError(
                f"{item_id!r} is a variant of {lead!r}, which is a variant of {lead_of[lead]!r}. "
                f"Both must point to the same item."
            )


def group(items: Sequence[Item]) -> list[Entry]:
    """The entries these items make, with variants together."""
    try:
        return group_variants(items)
    except ValueError as error:
        raise CatalogError(str(error)) from error


def entries_of(items: Sequence[Item], described: Described | None) -> dict[str, Entry]:
    """Every entry by ID, with its descriptors in the text."""
    entries = group(items)
    return {entry.id: entry for entry in (described.enrich(entries) if described else entries)}
