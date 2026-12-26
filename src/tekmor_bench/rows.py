"""Where the test files and results are, and how files with one JSON object on each line are read."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

FILES = Path("benchmark")
"""Where the goals, searches, contexts and discovery pairs are kept."""
RESULTS = Path("results")
"""Where the scoring commands save every walk."""


def read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"There is no {path}. Run this from the top folder of the repository.")
    # Not splitlines(), which also cuts at rare characters that JSON leaves as they are.
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def write_rows(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lines, encoding="utf-8")
