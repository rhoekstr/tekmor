"""Show people useful things they did not ask for."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

import numpy as np

from tekmor.items import Entry
from tekmor.language import ENGLISH, Language
from tekmor.menu import Category
from tekmor.vectors import Embed


class Discoverer:
    """Finds entries by the needs they also serve, not by what they are.

    ``nearby`` holds, for each entry, short searches made by people who would be glad to find it but
    would not think to ask for it.
    """

    ALIKE = 0.85
    """Entries closer than this say the same thing twice, so only the first is shown."""

    LEAST = 0.35
    """Needs less close than this to what was typed have nothing to do with it."""

    def __init__(
        self,
        entries: Sequence[Entry],
        nearby: Mapping[str, Sequence[str]],
        embed: Embed,
        language: Language = ENGLISH,
    ):
        self._language = language
        pairs = [(row, need) for row, e in enumerate(entries) for need in nearby.get(e.id, ())]
        self._entries = entries
        self._embed = embed
        self._row = np.array([row for row, _ in pairs], dtype=np.int64)
        self._needs = embed([need for _, need in pairs]) if pairs else None
        self._vectors = embed([entry.embedded for entry in entries])
        self._place = {entry.id: row for row, entry in enumerate(entries)}

    def related(self, text: str, shown: Collection[str], limit: int = 5) -> tuple[Entry, ...]:
        """Entries that serve this need, without those already ``shown`` and without near copies."""
        if self._needs is None or not text.strip():
            return ()
        close = self._needs @ self._embed([text])[0]
        best = np.full(len(self._entries), -1.0, dtype=np.float32)
        np.maximum.at(best, self._row, close)
        picked: list[int] = []
        for row in np.argsort(-best, kind="stable"):
            if len(picked) == limit or best[row] < self.LEAST:
                break
            alike = float((self._vectors[picked] @ self._vectors[row]).max()) if picked else 0.0
            if self._entries[int(row)].id not in shown and alike < self.ALIKE:
                picked.append(int(row))
        return tuple(self._entries[row] for row in picked)

    def beside(
        self, entry_id: str, ways: Mapping[str, Mapping[str, str]], limit: int = 5
    ) -> tuple[Category, ...]:
        """What to show next to one entry: things like it, and its fellows in every other way
        people look.

        For a book that is similar books, others by its author, and one book each by similar authors.
        The second goes by the name of that author, and the third by the heading of the way, such as
        "Authors". ``ways`` holds, for each heading, the value of every entry that has one.
        """
        row = self._place[entry_id]
        close = self._vectors @ self._vectors[row]
        order = [int(i) for i in np.argsort(-close, kind="stable") if int(i) != row]
        groups = [("beside:similar", self._language.similar, order)]
        for title, values in ways.items():
            mine = values.get(entry_id)
            if not mine:
                continue
            same = [i for i in order if self._value(values, i) == mine]
            groups.append((f"beside:same:{title}", mine, same))
            alike = [
                next(i for i in order if self._value(values, i) == near)
                for near in self._most_similar(values, mine, limit)
            ]
            groups.append((f"beside:near:{title}", title, alike))
        return tuple(
            Category(key, title, tuple(self._entries[i] for i in rows[:limit]))
            for key, title, rows in groups
            if rows
        )

    def _value(self, values: Mapping[str, str], row: int) -> str:
        return values.get(self._entries[row].id, "")

    def _most_similar(self, values: Mapping[str, str], mine: str, limit: int) -> list[str]:
        """The values whose entries are, on the whole, closest in meaning to those with this one."""
        rows: dict[str, list[int]] = {}
        for entry_id, value in values.items():
            if value and entry_id in self._place:
                rows.setdefault(value, []).append(self._place[entry_id])
        others = sorted(value for value in rows if value != mine and len(rows[value]) > 1)
        if not others or mine not in rows:
            return []
        middles = np.stack([self._vectors[rows[value]].mean(axis=0) for value in others])
        middles /= np.maximum(np.linalg.norm(middles, axis=1, keepdims=True), 1e-12)
        close = middles @ self._vectors[rows[mine]].mean(axis=0)
        return [others[int(i)] for i in np.argsort(-close, kind="stable")[:limit]]
