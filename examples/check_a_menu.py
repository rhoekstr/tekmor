"""Check a menu in numbers, before anyone sees it.

python examples/check_a_menu.py
"""

from quickstart import items

import tekmor
from tekmor import lab

menu = tekmor.fit(items)

# Is everything in it? These two must be the same.
in_the_menu = {key for entry in menu.top.distinct() for key in entry.item_ids}
print(f"{len(in_the_menu)} of {len(items)} items are in the menu")
assert in_the_menu == {item["id"] for item in items}

# How is it built, and is anything out of place?
health = menu.health()
print(f"{health.categories} categories on {health.levels} levels")
print(f"{health.repeated} items stand in more than one category")
print(f"{len(health.weak)} new items fit badly, retrain: {health.retrain}")

# Do searches find what they should? Write down what people type, and the ids that would do.
name_of = {item["name"]: item["id"] for item in items}
cases = [
    lab.Case("put up a shelf", name_of["Spirit level"]),
    lab.Case("sleep outside", [name_of["Family tent"], name_of["Sleeping bag"]]),
    lab.Case("play music at a party", name_of["Party speaker"]),
    lab.Case("bake a cake", name_of["Cake pans"]),
]
score = lab.score(menu, cases)
print(score)  # "in the results" means the first 3 to 5
