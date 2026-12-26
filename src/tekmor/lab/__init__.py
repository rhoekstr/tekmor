"""Try Tekmor on public catalogs, and score a menu of your own. ``python -m tekmor.lab groceries``"""

from tekmor.lab.cases import Case, read_cases, read_items, searches
from tekmor.lab.people import ModelFinder
from tekmor.lab.samples import Catalog, catalog
from tekmor.lab.scoring import Score, score

__all__ = [
    "Case",
    "Catalog",
    "ModelFinder",
    "Score",
    "catalog",
    "read_cases",
    "read_items",
    "score",
    "searches",
]
