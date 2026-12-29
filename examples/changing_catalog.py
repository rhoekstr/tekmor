"""Keep a saved menu in step with a catalog that changes.

    python examples/changing_catalog.py

Run this every night, or whenever the catalog changes. The menu keeps its headings, so people still
find things where they were.
"""

import tempfile
from pathlib import Path

import tekmor


def bring_up_to_date(menu: tekmor.Menu, catalog: list[dict]) -> None:
    """Make the menu hold exactly what the catalog holds."""
    here = {item.id for item in menu.items}
    now = {row["id"] for row in catalog}
    menu.remove(here - now)
    changed = menu.update(row for row in catalog if row["id"] in here)  # skips what is the same
    filed = menu.add(row for row in catalog if row["id"] not in here)
    print(f"{len(here - now)} gone, {len(changed)} changed, {len(filed)} new")


yesterday = [
    {"id": "a1", "name": "Claw hammer", "text": "Drives and pulls nails"},
    {"id": "a2", "name": "Spirit level", "text": "Shows whether a shelf or picture is straight"},
    {"id": "a3", "name": "Tulip bulbs", "text": "Plant in autumn, flowers in spring"},
    {"id": "a4", "name": "Garden rake", "text": "Gathers leaves and cut grass"},
]
today = [
    {"id": "a1", "name": "Claw hammer", "text": "Drives and pulls nails"},
    {"id": "a2", "name": "Laser level", "text": "Draws a straight line of light across a wall"},
    {"id": "a4", "name": "Garden rake", "text": "Gathers leaves and cut grass"},
    {"id": "a5", "name": "Cake pans", "text": "Bakes round and square cakes"},
]

file = Path(tempfile.mkdtemp()) / "catalog.tekmor.json"
tekmor.fit(yesterday).save(file)

menu = tekmor.Menu.load(file)
bring_up_to_date(menu, today)
assert {item.id for item in menu.items} == {row["id"] for row in today}

if menu.health().retrain:  # many new things, or a category that has grown too long
    draft = menu.retrain()
    print("A retrain would add", draft.diff().added, "and remove", draft.diff().removed)
    draft.accept()  # or look at draft.top first, and decide yourself
menu.save(file)
