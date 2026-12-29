"""Add your own search and a recommender to a menu.

    python examples/search_and_recommender.py

Both are plain functions here. In an app they would call Elasticsearch, a database or your model.
"""

from quickstart import items

import tekmor

SKU = {"HD-200": "thing-2", "CS-7": "thing-3"}  # part numbers that only your own search knows
BORROWED = {"thing-16": 3, "thing-21": 2, "thing-17": 1}  # what this person had before


def our_search(text: str, count: int) -> list[str]:
    """The ids of what your search finds, best first."""
    return [SKU[text]][:count] if text in SKU else []


def our_recommender(spot: tekmor.Spot) -> dict[str, float]:
    """A score for each id, on any scale. Leave out what you know nothing about."""
    return {key: float(BORROWED[key]) for key in spot.items if key in BORROWED}


menu = tekmor.fit(items, search=our_search)

screen = menu.screen("HD-200")
print("Our search adds", [entry.label for entry in screen.more])

plain = menu.search("weekend", limit=3)
liked = menu.search("weekend", limit=3, likes=our_recommender)
print("Without the recommender", [entry.label for entry in plain])
print("With it", [entry.label for entry in liked])
