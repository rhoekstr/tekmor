"""The catalogs that are scored: Tekmor's own samples, kept in this repository's folder."""

from __future__ import annotations

import csv
from collections.abc import Callable
from functools import partial
from pathlib import Path

from tekmor.items import Item, group_variants
from tekmor.lab import samples
from tekmor.lab.samples import SAMPLE_SEED, SOURCES, Catalog
from tekmor_bench.rows import FILES

__all__ = ["DATA", "LOADERS", "SAMPLE_SEED", "SOURCES", "UNFAMILIAR", "Catalog", "load_unfamiliar"]

DATA = Path("data")
UNFAMILIAR = FILES / "unfamiliar.csv"
LOADERS: dict[str, Callable[[], Catalog]] = {
    name: partial(load, DATA) for name, load in samples.LOADERS.items()
}


def load_unfamiliar() -> Catalog:
    """Measures for an agency that does not exist. This one is ours, so it lives in the repository.

    It joins ``LOADERS``, and so the commands, once Robert has edited the draft.
    """
    with UNFAMILIAR.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    items = [Item(row["id"], f"{row['name']}. {row['description']}", row["name"]) for row in rows]
    return Catalog("unfamiliar", tuple(group_variants(items)), None)
