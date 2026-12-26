"""A hard cap on what this project may spend on a paid API.

Money is reserved before a call is made, at the most that call could cost, and settled afterwards
at what it did cost. A call that would pass the cap is refused before anything is sent. If a run
dies halfway, its reservation stays counted, so the mistake is always on the side of spending less.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

DOLLAR = 1_000_000_000  # Money is kept in whole billionths of a dollar, so sums are exact.

# For the whole project, not per month. Robert raised it from 50 on December 25, 2026. One month's
# included credits are 100, so other work still has room.
PROJECT_CAP_DOLLARS = 80.0
# Outside .cache/, so clearing the cache cannot reset it, and the same file from whatever folder a
# command is started in.
PROJECT_LEDGER = Path(__file__).resolve().parents[2] / "spend.sqlite"


class SpendCapError(RuntimeError):
    """The next call could take spending past the cap, so it was not made."""


@dataclass(frozen=True)
class Price:
    """Dollars per million tokens."""

    input: float
    output: float

    def cost(self, input_tokens: int, output_tokens: int) -> int:
        # A dollar per million tokens is a thousand billionths per token, so whole numbers will do.
        return input_tokens * round(self.input * 1000) + output_tokens * round(self.output * 1000)


class SpendGuard:
    """Counts spending in one file, shared safely by every process that uses it."""

    def __init__(self, path: Path, cap_dollars: float):
        if cap_dollars <= 0:
            raise ValueError("The cap must be more than zero.")
        self._path = path
        self._cap = int(cap_dollars * DOLLAR)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._changing() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls "
                "(id INTEGER PRIMARY KEY, at REAL, model TEXT, amount INTEGER, settled INTEGER)"
            )

    @contextmanager
    def _changing(self) -> Iterator[sqlite3.Connection]:
        """The file, locked for one change. After an error nothing is kept, because it closes first."""
        with closing(sqlite3.connect(self._path, timeout=30, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")

    def reserve(self, model: str, most: int) -> int:
        with self._changing() as db:
            spent = self._spent(db)
            if spent + most > self._cap:
                raise SpendCapError(
                    f"Stopped before spending: ${spent / DOLLAR:.4f} is used or held, this call could "
                    f"cost ${most / DOLLAR:.4f}, and the cap is ${self._cap / DOLLAR:.2f}."
                )
            row = db.execute(
                "INSERT INTO calls (at, model, amount, settled) VALUES (?, ?, ?, 0)",
                (time.time(), model, most),
            )
        assert row.lastrowid is not None
        return row.lastrowid

    def settle(self, reservation: int, actual: int) -> None:
        with self._changing() as db:
            db.execute(
                "UPDATE calls SET amount = ?, settled = 1 WHERE id = ?", (actual, reservation)
            )

    def spent_dollars(self) -> float:
        with self._changing() as db:
            return self._spent(db) / DOLLAR

    def _spent(self, db: sqlite3.Connection) -> int:
        total: int = db.execute("SELECT COALESCE(SUM(amount), 0) FROM calls").fetchone()[0]
        return total


def project_guard() -> SpendGuard:
    """The one guard every paid call in this project goes through."""
    return SpendGuard(PROJECT_LEDGER, PROJECT_CAP_DOLLARS)
