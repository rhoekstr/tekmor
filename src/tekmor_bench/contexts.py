"""What an app might know about a person at the moment a menu opens."""

from __future__ import annotations

from dataclasses import dataclass

from tekmor_bench.rows import FILES, read_rows

CONTEXTS = FILES / "contexts"
KINDS = ("clear", "vague", "two meanings", "layered", "misleading history")
LAYERS = ("now", "typed", "person", "history")  # Most important first, as in the PRD.


@dataclass(frozen=True)
class Want:
    """A goal the person may turn out to have, and the items that would satisfy it."""

    goal: str
    item: str
    answers: frozenset[str]


@dataclass(frozen=True)
class Context:
    kind: str
    layers: tuple[tuple[str, str], ...]
    wants: tuple[Want, ...]  # Two when the context has two meanings. Both are scored.
    split: str

    @property
    def text(self) -> str:
        return "\n".join(f"{name}: {words}" for name, words in self.layers)


def load_contexts(catalog: str) -> list[Context]:
    return [
        Context(
            row["kind"],
            tuple((name, row["layers"][name]) for name in LAYERS if name in row["layers"]),
            tuple(Want(w["goal"], w["answers"][0], frozenset(w["answers"])) for w in row["wants"]),
            row["split"],
        )
        for row in read_rows(CONTEXTS / f"{catalog}.jsonl")
    ]
