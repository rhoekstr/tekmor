"""Score what a recommender adds, with real shopping baskets. Asks no model.

Needs the Instacart Market Basket data, which may not be passed on, so point it at your own copy:
https://www.kaggle.com/datasets/psparks/instacart-market-basket-analysis
Half of a basket is known, and the next thing that person added is what they want. The things they
added after that and had never bought before are what they could come across.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Shopper:
    order: int
    basket: list[int]
    """The products known."""
    wanted: int
    """The next one."""
    new: list[int]
    """What they went on to buy for the first time."""
    again: list[int]
    """What they went on to buy, and had bought before."""


Recommender = Callable[[Shopper], dict[str, float] | None]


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
        found = [part for part in np.split(np.flatnonzero(kept), cuts) if len(part) >= 6]
        self.shoppers = [self._shopper(rows[part], place[part]) for part in found[:people]]
        self.bought = self._bought(folder, column)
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

    @staticmethod
    def _shopper(rows: NDArray[np.int64], place: NDArray[np.int64]) -> Shopper:
        half = len(place) // 2
        later, before = place[half + 1 :], rows[half + 1 :, 3] == 1
        return Shopper(
            int(rows[0, 0]),
            place[:half].tolist(),
            int(place[half]),
            later[~before].tolist(),
            later[before].tolist(),
        )

    def _bought(self, folder: Path, column: dict[int, int]) -> dict[int, Counter[int]]:
        """How often each shopper bought each product in earlier orders, by their last order."""
        last = {shopper.order for shopper in self.shoppers}
        with (folder / "orders.csv").open(encoding="utf-8") as file:
            orders = [
                (row["order_id"], row["user_id"], row["eval_set"]) for row in csv.DictReader(file)
            ]
        order_of = {user: int(order) for order, user, _ in orders if int(order) in last}
        earlier = {
            order: order_of[user]
            for order, user, kind in orders
            if kind == "prior" and user in order_of
        }
        bought: dict[int, Counter[int]] = {order: Counter() for order in last}
        with (folder / "order_products__prior.csv").open(encoding="utf-8") as file:
            for line in file:
                order, product, _ = line.split(",", 2)
                if order in earlier and int(product) in column:
                    bought[earlier[order]][column[int(product)]] += 1
        return bought

    def word(self, product: int) -> str:
        """The one word someone would type for it: the last of its name, such as "milk"."""
        words = re.findall(r"[a-z]{3,}", re.split(r",|\(", self.names[product].lower())[0])
        return words[-1] if words else self.names[product]

    def recommenders(self) -> dict[str, Recommender]:
        luck = np.random.default_rng(2)

        def scores(of: NDArray[np.float64], shopper: Shopper) -> dict[str, float]:
            of = of.copy()
            of[shopper.basket] = -np.inf
            return dict(zip(self.keys, of.tolist(), strict=True))

        def again(shopper: Shopper) -> dict[str, float]:
            of = self.popular / self.popular.sum()
            for product, times in self.bought[shopper.order].items():
                of[product] += times
            return scores(of, shopper)

        def together(shopper: Shopper) -> NDArray[np.float64]:
            return np.asarray(self.close[shopper.basket].sum(axis=0))

        def new(shopper: Shopper) -> dict[str, float]:
            of = together(shopper)
            of[list(self.bought[shopper.order])] = -1
            return scores(of, shopper)

        return {
            "none": lambda _: None,
            "popular": lambda shopper: scores(self.popular, shopper),
            "basket": lambda shopper: scores(together(shopper), shopper),
            "again": again,
            "new only": new,
            "random": lambda shopper: scores(luck.random(len(self.keys)), shopper),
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


FINDING = ("typed: shown", "one click", "empty: shown", "one click", "open", "typed, open")
DISCOVERY = ("typed: one click", "empty: shown", "one click", "open", "open, had before")


def score(shop: Shop, likes: Recommender) -> NDArray[np.float64]:
    """For each person, whether they find the next thing: shown and within a click after typing a word,
    the same on an empty box, and among the first few when they open the right category, without and
    with a word typed. Then the share of their later new things that they come across on the way."""
    menu, rows = shop.menu, []
    home = {
        entry.id: category.id
        for category in menu.top.categories()
        for entry in category.options
        if isinstance(entry, tekmor.Entry)
    }
    for person in shop.shoppers:
        key, word, liked = shop.keys[person.wanted], shop.word(person.wanted), likes(person)
        screens = [menu.screen(typed, likes=liked) for typed in (word, None)]

        def in_first(
            product: int, typed: str | None = None, liked: dict[str, float] | None = liked
        ) -> bool:
            place = home[shop.keys[product]]
            opened = menu.open(place, typed, limit=FIRST, likes=liked)
            return _holds(opened.items, shop.keys[product])

        row: list[float] = []
        for screen in screens:
            row += [_holds(screen.results, key), _holds(screen.options, key)]
        row += [in_first(person.wanted), in_first(person.wanted, word)]
        # What the word itself asks for is no discovery.
        new = [n for n in person.new if word not in shop.names[n].lower()]
        row += [
            _share(_holds(options, shop.keys[n]) for n in new)
            for options in (screens[0].options, screens[1].results, screens[1].options)
        ]
        row += [_share(map(in_first, new)), _share(map(in_first, person.again))]
        rows.append(row)
    return np.array(rows, dtype=np.float64) * 100


def _share(found: Iterable[bool]) -> float:
    kept = list(found)
    return sum(kept) / len(kept) if kept else np.nan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="where the Instacart files are")
    parser.add_argument("--people", type=int, default=2000, help="how many shoppers")
    parser.add_argument("--held-out", action="store_true", help="people no setting was chosen on")
    args = parser.parse_args()
    shop = Shop(args.folder, held_out=args.held_out, people=args.people)
    people = len(shop.shoppers)
    print(f"{people} people, {PRODUCTS} products. Change against none, 95% range", flush=True)
    draws = np.random.default_rng(3).integers(0, people, (2000, people))
    scores = {name: score(shop, likes) for name, likes in shop.recommenders().items()}
    for title, parts, first in (
        ("Finding the next thing", FINDING, 0),
        ("Coming across things that are new to them", DISCOVERY, len(FINDING)),
    ):
        print(f"\n{title}\n{'':9}" + "".join(f"{part:>21}" for part in parts))
        for name, everything in scores.items():
            here = slice(first, first + len(parts))
            found, change = everything[:, here], (everything - scores["none"])[:, here]
            low, high = np.quantile(np.nanmean(change[draws], axis=1), (0.025, 0.975), axis=0)
            cells = [
                f"{mean:.0f}% [{down:+.0f}, {up:+.0f}]"
                for mean, down, up in zip(np.nanmean(found, axis=0), low, high, strict=True)
            ]
            print(f"{name:9}" + "".join(f"{cell:>21}" for cell in cells))


if __name__ == "__main__":
    main()
