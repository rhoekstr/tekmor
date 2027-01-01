"""A menu, a search and related products for a small shop.

    python examples/shop.py

The first run downloads the embedding model, about 30 MB.
"""

import tekmor

# Your own table. Prices, stock and pictures stay here. Tekmor gives back ids to look them up with.
products = {
    "sku-101": ("Claw hammer", "Drives and pulls nails", "Hand tools", 18.00),
    "sku-102": ("Screwdriver set", "Turns screws of every common size", "Hand tools", 24.00),
    "sku-103": (
        "Spirit level",
        "Shows whether a shelf or picture is straight",
        "Hand tools",
        15.00,
    ),
    "sku-104": ("Cordless drill", "Drills holes and drives screws in wood", "Power tools", 89.00),
    "sku-105": ("Orbital sander", "Sands wood smooth before painting", "Power tools", 59.00),
    "sku-106": ("Jigsaw", "Cuts curves in wood", "Power tools", 65.00),
    "sku-107": ("Wall paint, white", "Covers a room in two coats", "Painting", 32.00),
    "sku-108": ("Paint roller", "Spreads paint on walls and ceilings", "Painting", 9.00),
    "sku-109": ("Masking tape", "Keeps paint off window frames", "Painting", 4.00),
    "sku-110": ("Garden rake", "Gathers leaves and cut grass", "Garden", 22.00),
    "sku-111": ("Tulip bulbs", "Plant in autumn, flowers in spring", "Garden", 7.00),
    "sku-112": ("Watering can", "Waters seedlings gently", "Garden", 14.00),
}

menu = tekmor.fit(
    (
        {"id": sku, "name": name, "text": text, "fields": {"department": department}}
        for sku, (name, text, department, _) in products.items()
    ),
    type_field="department",  # so that each result says which one it is from
)


def show(option: tekmor.Entry | tekmor.Category) -> str:
    if isinstance(option, tekmor.Category):
        return f"› {option.label} ({len(option.distinct())})"
    return f"{option.label} ({option.type}), ${products[option.id][3]:.2f}"


print("The departments")
departments = menu.top.options[-1]
for heading in departments.options:
    print("  ", show(heading))

print('\nSomeone types "hang a picture"')
screen = menu.screen("hang a picture")
for option in screen.options:  # products to pick, then headings to open
    print("  ", show(option))

print('\nSomeone is still typing "pai"')
for entry in menu.screen("pai", typing=True).results:
    print("  ", show(entry))

print("\nThey open a heading")
for option in menu.open(screen.menus[0].id, "hang a picture").options:
    print("  ", show(option))

print("\nOn the page of the white paint")
for group in menu.beside("sku-107", limit=3):
    print("  ", group.title + ":", ", ".join(entry.label for entry in group.options))
