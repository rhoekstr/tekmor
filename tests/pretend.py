"""A pretend model and catalog that give a build plenty of odd replies, the same ones every time."""

import hashlib
import json
import random
import re
from dataclasses import replace

import numpy as np

import tekmor

WORDS = [
    "red",
    "blue",
    "oak",
    "iron",
    "silk",
    "warm",
    "cold",
    "tall",
    "wild",
    "green",
    "lamp",
    "chair",
    "rope",
    "nail",
    "coat",
    "boot",
    "soup",
    "jam",
    "tea",
    "seed",
    "fern",
    "drum",
    "harp",
    "mask",
    "kite",
    "sail",
    "oar",
    "tent",
    "map",
    "ink",
]


class Pretend:
    """Replies in the right shape, mostly. What they say is made up from a hash of the question."""

    name = "pretend"

    def complete(self, system, user, schema=None):
        question = json.dumps([system, user, schema], sort_keys=True)
        luck = random.Random(hashlib.sha256(question.encode()).hexdigest())
        if luck.random() < 0.03:
            raise tekmor.RefusalError("no")
        if luck.random() < 0.02:
            raise tekmor.TooLongError("long")
        if luck.random() < 0.02:
            return "not json"
        words, lines = re.findall(r"[A-Za-z]{3,}", user) or ["thing"], user.count("\n") + 1
        reply = made_up(schema, luck, words, lines)
        # Mostly one row for each thing, so that the replies are of some use.
        for rows in reply.values():
            if (
                isinstance(rows, list)
                and rows
                and isinstance(rows[0], dict)
                and luck.random() < 0.9
            ):
                about = ("thing", "number", "pair", "word", "menu", "heading")
                if column := next((name for name in about if name in rows[0]), None):
                    for number, row in enumerate(rows, 1):
                        row[column] = number
        return json.dumps(reply)


def made_up(shape, luck, words, lines, part=""):
    kind = shape["type"]
    if kind == "string":
        brief = part in ("title", "name", "short") or luck.random() < 0.5
        some = [luck.choice(words) for _ in range(luck.choice([1, 2, 2, 3]) if brief else 8)]
        return " ".join(word.capitalize() if brief else word for word in some)
    if kind == "integer":
        most = 100 if part in ("weight", "share") else max(2, min(lines, luck.choice([5, 12, 60])))
        return luck.randint(1, most)
    if kind == "boolean":
        return luck.random() < 0.3
    if kind == "array":
        inside = shape["items"]
        count = (
            luck.choice([3, 12, lines, lines]) if inside["type"] == "object" else luck.randint(0, 4)
        )
        return [made_up(inside, luck, words, lines, part) for _ in range(min(count, 60))]
    return {
        key: made_up(inside, luck, words, lines, key) for key, inside in shape["properties"].items()
    }


def exact(texts):
    """Vectors whose numbers are all a sixteenth, so that no machine can round them differently."""
    rows = np.zeros((len(texts), 256), dtype=np.int64)
    for row, text in zip(rows, texts, strict=True):
        for word in re.findall(r"\w+", text.lower()):
            bits = hashlib.sha256(word.encode()).digest()
            row += 2 * np.unpackbits(np.frombuffer(bits, dtype=np.uint8)).astype(np.int64) - 1
    return np.where(rows >= 0, 1 / 16, -1 / 16).astype(np.float32)


def odds_and_ends(count, seed):
    """Things with names, makers, hints and variants, all by chance."""
    luck, items = random.Random(seed), []
    for n in range(count):
        text = " ".join(luck.sample(WORDS, luck.randint(1, 6)))
        fields = {}
        if luck.random() < 0.7:
            fields["maker"] = luck.choice(["Ann", "Bob Lee", "Cy", "Di & Co", "Ed"])
        if luck.random() < 0.2:
            fields["hint"] = luck.choice(WORDS)
        if luck.random() < 0.2:
            fields["category"] = luck.choice(["Home", "Outdoors > Camp"])
        name = " ".join(text.split()[: luck.randint(1, 5)]).title() if luck.random() < 0.8 else ""
        items.append(tekmor.Item(f"i{n}", text, name, fields))
    # Only the first half may have variants, so that no variant has variants of its own.
    return [
        replace(item, variant_of=f"i{luck.randrange(count // 2)}")
        if n >= count // 2 and luck.random() < 0.15
        else item
        for n, item in enumerate(items)
    ]
