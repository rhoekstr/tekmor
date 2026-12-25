"""Score what a recommender adds, with real shopping baskets. Asks no model.

Needs the Instacart Market Basket data, which may not be passed on, so point it at your own copy:
https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis
Half of a basket is known, and the next thing that person added is what they want.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

import tekmor
from tekmor.menu import Category, Option
from tekmor_bench.embedders import menu_embedder

PRODUCTS = 2000
"""The most bought products. The rest are too rare to learn anything about."""
KNOWN = 0.8
"""The share of baskets that the recommenders learn from. Tuning gets the next tenth."""
FIRST = 5

Basket = tuple[list[int], int]
"""The products known, and the next one."""
Recommender = Callable[[Sequence[int]], dict[str, float] | None]


class Shop:
    def __init__(self, folder: Path, *, held_out: bool, people: int):
        def read(name: str) -> list[dict[str, str]]:
            with (folder / name).open(encoding="utf-8") as file:
                return list(csv.DictReader(file))

        aisles = {row["aisle_id"]: row["aisle"] for row in read("aisles.csv")}
        products = {int(row["product_id"]): row for row in read("products.csv")}
        path = folder / "order_products__train.csv"
        rows = np.loadtxt(path, delimiter=",", skiprows=1, dtype=np.int64)
        rows = rows[np.lexsort((rows[:, 2], rows[:, 0]))]
        _, order = np.unique(rows[:, 0], return_inverse=True)
        luck = np.random.default_rng(1).random(order.max() + 1)[order]
        ids, bought = np.unique(rows[luck < KNOWN, 1], return_counts=True)
        best = np.argsort(-bought, kind="stable")[:PRODUCTS]
        self.keys = [str(key) for key in ids[best]]
        self.names = [products[int(key)]["product_name"] for key in ids[best]]
        self.popular = bought[best].astype(np.float64)
        column = {int(key): n for n, key in enumerate(ids[best])}
        place = np.array([column.get(int(key), -1) for key in rows[:, 1]])
        known = (luck < KNOWN) & (place >= 0)
        self.close = _cosines(order[known], place[known])
        low, high = (0.9, 1.0) if held_out else (0.8, 0.9)
        kept = (luck >= low) & (luck < high) & (place >= 0)
        cuts = np.flatnonzero(np.diff(order[kept])) + 1
        found = [part.tolist() for part in np.split(place[kept], cuts) if len(part) >= 6]
        self.baskets: list[Basket] = [
            (basket[: len(basket) // 2], basket[len(basket) // 2]) for basket in found[:people]
        ]
        # In order of name, because the menu keeps the order of its items.
        items = [
            {
                "id": key,
                "name": name,
                "text": f"{name}. {aisles[products[int(key)]['aisle_id']]}",
            }
            for name, key in sorted(zip(self.names, self.keys, strict=True))
        ]
        self.menu = tekmor.fit(items, embedder=menu_embedder())

    def word(self, product: int) -> str:
        """The one word someone would type for it: the last of its name, such as "milk"."""
        words = re.findall(r"[a-z]{3,}", re.split(r",|\(", self.names[product].lower())[0])
        return words[-1] if words else self.names[product]

    def recommenders(self) -> dict[str, Recommender]:
        luck = np.random.default_rng(2)

        def scores(of: NDArray[np.float64], basket: Sequence[int]) -> dict[str, float]:
            of = of.copy()
            of[list(basket)] = -np.inf
            return dict(zip(self.keys, of.tolist(), strict=True))

        return {
            "none": lambda _: None,
            "popular": lambda basket: scores(self.popular, basket),
            "basket": lambda basket: scores(self.close[list(basket)].sum(axis=0), basket),
            "random": lambda basket: scores(luck.random(len(self.keys)), basket),
        }


def _cosines(order: NDArray[np.int64], place: NDArray[np.int64]) -> NDArray[np.float64]:
    """How often two products are in one basket, next to how often they are bought at all."""
    together = np.zeros((PRODUCTS, PRODUCTS), dtype=np.float32)
    for start in range(0, int(order.max()) + 1, 10_000):
        here = (order >= start) & (order < start + 10_000)
        baskets = np.zeros((10_000, PRODUCTS), dtype=np.float32)
        baskets[order[here] - start, place[here]] = 1
        together += baskets.T @ baskets
    alone = together.diagonal().copy()
    np.fill_diagonal(together, 0)
    return np.asarray(together / np.sqrt(np.outer(alone, alone)), dtype=np.float64)


def _holds(options: Iterable[Option], key: str) -> bool:
    return any(
        key in entry.item_ids
        for option in options
        for entry in (option.entries() if isinstance(option, Category) else (option,))
    )


def score(shop: Shop, likes: Recommender) -> NDArray[np.float64]:
    """For each person: shown and within a click after typing a word, the same on an empty box, and
    among the first few when they open the right category, without and with a word typed."""
    menu, rows = shop.menu, []
    home = {
        entry.id: category
        for category in menu.top.categories()
        for entry in category.options
        if isinstance(entry, tekmor.Entry)
    }
    for basket, wanted in shop.baskets:
        key, word, liked = shop.keys[wanted], shop.word(wanted), likes(basket)
        row: list[bool] = []
        for typed in (word, None):
            screen = menu.screen(typed, likes=liked)
            row += [_holds(screen.results, key), _holds(screen.options, key)]
        for typed in (None, word):
            opened = menu.open(home[key].id, typed, limit=FIRST, likes=liked)
            row.append(_holds(opened.items, key))
        rows.append(row)
    return np.array(rows, dtype=np.float64) * 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="where the Instacart files are")
    parser.add_argument("--people", type=int, default=2000)
    parser.add_argument("--held-out", action="store_true", help="people no setting was chosen on")
    args = parser.parse_args()
    shop = Shop(args.folder, held_out=args.held_out, people=args.people)
    print(f"{len(shop.baskets)} people, {PRODUCTS} products. Change against none, 95% range")
    parts = ["typed: shown", "one click", "empty: shown", "one click", "open", "typed, open"]
    print(f"{'':9}" + "".join(f"{part:>21}" for part in parts))
    draws = np.random.default_rng(3).integers(0, len(shop.baskets), (2000, len(shop.baskets)))
    plain = None
    for name, likes in shop.recommenders().items():
        found = score(shop, likes)
        plain = found if plain is None else plain
        change = found - plain
        ranges = np.quantile(change[draws].mean(axis=1), (0.025, 0.975), axis=0)
        cells = [
            f"{mean:.0f}% [{low:+.0f}, {high:+.0f}]"
            for mean, low, high in zip(found.mean(axis=0), *ranges, strict=True)
        ]
        print(f"{name:9}" + "".join(f"{cell:>21}" for cell in cells), flush=True)


if __name__ == "__main__":
    main()
