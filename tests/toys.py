"""Pretend models and catalogs that several tests share. Nothing here needs a network."""

import json

import numpy as np

import tekmor
from tekmor.items import Entry, Item
from tekmor.menu import Category

TOPICS = ("whales", "bridges", "bread", "clocks", "roses")
WRITERS = ("Ames, Ann", "Boyd, Bo", "Cole, Cy", "Dunn, Di")
MAKERS = ("Ames", "Boyd", "Cole", "Dunn")


def entry(key, name=None, text=None):
    return Entry(key, name or key, text or name or key, (key,))


def embed(texts):
    """One unit vector for each text. Texts that share words are close."""
    rows = np.zeros((len(texts), 256), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in text.lower().replace(".", " ").replace(",", " ").split():
            rows[row, sum(ord(c) * (n + 7) for n, c in enumerate(word)) % 256] += 1
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)


def embedder():
    return tekmor.RememberingEmbedder("bag", embed)


def books(count=60):
    return [
        {
            "id": f"b{n}",
            "text": f"{TOPICS[n % 5]} book{n}",
            "fields": {"author": WRITERS[n % 4]},
        }
        for n in range(count)
    ]


def novels(count=150):
    """Three subjects, and five books by each writer. The first has none."""
    kinds = ["whale sea ship", "murder clue detective", "robot planet rocket"]
    return [
        {
            "id": f"b{n}",
            "name": f"Book {n}",
            "text": kinds[n % 3],
            "fields": {"author": f"Writer{n // 5:02}, Ann"} if n else {},
        }
        for n in range(count)
    ]


def goods(count=60):
    """Things of four makers. Their color and serial number narrow nothing down."""
    return [
        Item(
            f"i{n}",
            f"thing {n}",
            fields={"maker": MAKERS[n % 4], "color": "red", "serial": str(n), "hint": "x"},
        )
        for n in range(count)
    ]


def shelf(kind, count=6):
    """A category of things named after it, such as ``pets0`` in ``pets``."""
    return Category(kind, kind.title(), tuple(entry(f"{kind}{n}") for n in range(count)))


def shelved(items):
    """A menu that holds these items ten to a shelf."""
    entries = [entry(item.id, item.text) for item in items]
    shelves = [
        Category(f"menu:{n}", f"Shelf {n}", tuple(entries[n * 10 : n * 10 + 10]))
        for n in range(-(-len(entries) // 10))
    ]
    return Category("menu:", "Top", tuple(shelves))


class Counting:
    """A language model that answers nothing useful, and counts how often it is asked."""

    name = "counting"

    def __init__(self):
        self.asked = 0

    def complete(self, system, user, schema=None):
        self.asked += 1
        if "how to describe" in system:
            levels = [{"name": "Area", "question": "?", "closed": True, "values": ["A"]}]
            return json.dumps({"levels": levels})
        if "answer each level" in system:
            count = len(user.split("Things:\n")[1].splitlines())
            rows = [{"thing": n, "levels": ["A"], "also": []} for n in range(1, count + 1)]
            return json.dumps({"things": rows})
        raise tekmor.RefusalError("no")
