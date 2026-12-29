"""A layered menu, and what every menu keeps to."""

from tekmor._core import LARGEST_MENU, MIN_CATEGORY_SIZE, ROOT, Category, Entry

__all__ = ["LARGEST_MENU", "MIN_CATEGORY_SIZE", "ROOT", "Category", "Option"]

Option = Category | Entry
"""One line of a menu: a category to open, or an entry to pick."""
