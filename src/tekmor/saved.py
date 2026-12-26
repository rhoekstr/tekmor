"""Save a menu to one readable file, and check it on the way back in."""

from __future__ import annotations

import json
import logging
import os
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tekmor.catalog import check_items, entries_of
from tekmor.described import Described, Description, Level
from tekmor.effort import EffortModel
from tekmor.errors import SavedMenuError
from tekmor.items import Entry, Item
from tekmor.menu import ROOT, Category, Option
from tekmor.tuning import Tuning
from tekmor.visits import Visit
from tekmor.ways import FIELD, LEVEL, Way
from tekmor.words import whole

log = logging.getLogger(__name__)

FORMAT = 1
WIDTH = 120
"""Letters on one line of a saved file. What fits is not broken up."""


@dataclass(frozen=True)
class State:
    """Everything a menu is. It never changes in place, so an earlier one can always be restored."""

    items: tuple[Item, ...]
    top: Category
    described: Described | None = None
    effort: EffortModel = field(default_factory=EffortModel)
    tuning: Tuning = field(default_factory=Tuning)
    added: frozenset[str] = frozenset()
    """Entries filed since the last fit."""
    weak: frozenset[str] = frozenset()
    """Entries that suit their place badly, since they were added or since an update."""
    generation: int = 1
    multiple_homes: bool = False
    ways: tuple[Way, ...] = ()
    """The other ways people look, each with a branch of its own, such as "Authors"."""
    learned: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Entries that stand in some categories because many people looked for them there."""


def save(path: Path, state: State, embedder: str, language: str, visits: tuple[Visit, ...]) -> None:
    """Write the file whole or not at all, so that a crash cannot leave half a menu."""
    body = {
        "format": FORMAT,
        "embedder": embedder,
        "language": language,
        "effort": asdict(state.effort),
        "tuning": state.tuning.changed(),
        "generation": state.generation,
        "multiple_homes": state.multiple_homes,
        "learned": {key: list(places) for key, places in sorted(state.learned.items())},
        "ways": [asdict(way) for way in state.ways],
        "items": [_item(item) for item in state.items],
        "described": _described(state.described),
        "menu": _tree(state.top),
        "added": sorted(state.added),
        "weak": sorted(state.weak),
        "visits": [asdict(visit) for visit in visits],
    }
    text = _readable(body)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        with draft.open("x", encoding="utf-8") as file:
            file.write(text + "\n")
            file.flush()
            os.fsync(file.fileno())  # On the disk before it takes the place of the old one.
        draft.replace(path)
    except BaseException:
        draft.unlink(missing_ok=True)
        raise


def load(path: Path) -> tuple[State, str, str, tuple[Visit, ...]]:
    """The menu, the names of its embedder and its language, and the visits."""
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as error:
        raise SavedMenuError(f"{path} is not a saved menu: {error}") from error
    if not isinstance(body, dict) or "format" not in body:
        raise SavedMenuError(f"{path} is not a saved menu.")
    if body["format"] != FORMAT:
        raise SavedMenuError(
            f"{path} has format {body['format']}, and this version of Tekmor reads {FORMAT}."
        )
    try:
        items = check_items(body["items"])
        described = _read_described(body["described"])
        entries = entries_of(items, described)
        state = State(
            items=items,
            top=_read_tree(body["menu"], entries),
            described=described,
            effort=EffortModel(**body["effort"]),
            tuning=Tuning(**body.get("tuning", {})),
            added=frozenset(body["added"]),
            weak=frozenset(body["weak"]),
            generation=body["generation"],
            multiple_homes=body["multiple_homes"],
            ways=tuple(
                Way(**{**row, "headings": tuple(row["headings"]), "menus": tuple(row["menus"])})
                for row in body["ways"]
            ),
            learned={key: tuple(places) for key, places in body["learned"].items()},
        )
        visits = _read_visits(body["visits"])
        embedder, language = str(body["embedder"]), str(body["language"])
        problem = _problem(state, entries)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as error:
        raise SavedMenuError(f"{path} is damaged: {error!r}") from error
    if problem:
        raise SavedMenuError(f"{path} is damaged: {problem}")
    return state, embedder, language, visits


def _problem(state: State, entries: Mapping[str, Entry]) -> str:
    """Why this cannot be a menu that was saved, or nothing when it can."""
    if not _sound(state):
        return "a value in it is of the wrong kind."
    ids = [category.id for category in state.top.categories()]
    placed = Counter(entry.id for entry in state.top.entries())
    crowded = {key for key, homes in placed.items() if homes > 1}
    allowed = placed.keys() if state.multiple_homes else state.learned.keys()
    if placed.keys() != entries.keys() or not crowded <= allowed or _twice_in_one(state.top):
        return "its menu and its items do not match."
    if len(ids) != len(set(ids)):
        return "two of its categories share an ID."
    if not all(key.startswith(ROOT) for key in ids):
        return f"the ID of a category in it does not start with {ROOT!r}."
    return ""


def _twice_in_one(top: Category) -> bool:
    """Whether some category lists the same thing twice."""
    return any(
        len({option.id for option in category.options}) < len(category.options)
        for category in top.categories()
    )


def _readable(value: Any, indent: str = "") -> str:
    """JSON with short things on one line. Order is kept, because prompts are written in it."""
    line = json.dumps(value, ensure_ascii=False)
    if len(indent) + len(line) <= WIDTH or not value or not isinstance(value, dict | list):
        return line
    deeper = f"{indent} "
    if isinstance(value, dict):
        rows = [
            f"{json.dumps(key, ensure_ascii=False)}: {_readable(inside, deeper)}"
            for key, inside in value.items()
        ]
    else:
        rows = [_readable(inside, deeper) for inside in value]
    start, end = "{}" if isinstance(value, dict) else "[]"
    return f"{start}\n{deeper}" + f",\n{deeper}".join(rows) + f"\n{indent}{end}"


def _read_visits(rows: list[dict[str, Any]]) -> tuple[Visit, ...]:
    """A visit that makes no sense is left out, because a whole menu is worth more than one visit."""
    visits = []
    for row in rows:
        try:
            visits.append(Visit(tuple(row["chosen"]), row["found"], row["context"]))
        except (KeyError, TypeError):
            log.warning("A visit in a saved menu could not be read, so it was left out.")
    return tuple(visits)


def _sound(state: State) -> bool:
    """Whether every value that is only used later is of the kind it should be."""
    texts: list[Any] = [*state.added, *state.weak]
    for places in state.learned.values():
        texts += places
    for category in state.top.categories():
        texts += [category.id, category.title]
    levels = state.described.levels if state.described else ()
    for level in levels:
        texts += [level.name, level.question, *level.values]
    if state.described:
        texts += [*state.described.words.values()]
    abouts = state.described.by_id.values() if state.described else ()
    for a in abouts:
        texts += [*a.levels, *a.also, *a.sentences, a.short, *a.nearby, *a.lookalikes]
    flags = [
        state.multiple_homes,
        *(level.closed for level in levels),
        *(a.unclear for a in abouts),
    ]
    shares: list[float] = []
    for way in state.ways:
        shares += [way.share, way.judged]
        texts += [way.title, way.source, *way.headings, *way.menus]
    known = {f"{LEVEL}{n}" for n in range(len(levels))}
    return (
        all(isinstance(text, str) and whole(text) == text for text in texts)
        and all(isinstance(flag, bool) for flag in flags)
        and all(isinstance(share, int | float) and 0 <= share <= 1 for share in shares)
        and isinstance(state.generation, int)
        and all(len(about.levels) == len(levels) for about in abouts)
        and all(way.source.startswith(FIELD) or way.source in known for way in state.ways)
    )


def _item(item: Item) -> dict[str, Any]:
    row: dict[str, Any] = {"id": item.id, "text": item.text}
    if item.name:
        row["name"] = item.name
    if item.fields:
        row["fields"] = dict(item.fields)
    if item.variant_of is not None:
        row["variant_of"] = item.variant_of
    return row


def _tree(category: Category) -> dict[str, Any]:
    options: list[Any] = [
        _tree(option) if isinstance(option, Category) else option.id for option in category.options
    ]
    return {"id": category.id, "title": category.title, "options": options}


def _read_tree(row: Mapping[str, Any], entries: Mapping[str, Entry]) -> Category:
    options: list[Option] = [
        entries[option] if isinstance(option, str) else _read_tree(option, entries)
        for option in row["options"]
    ]
    return Category(row["id"], row["title"], tuple(options))


def _described(described: Described | None) -> dict[str, Any] | None:
    if described is None:
        return None
    return {
        "levels": [asdict(level) for level in described.levels],
        "words": dict(described.words),
        "by_id": {key: asdict(about) for key, about in described.by_id.items()},
    }


def _read_described(row: Mapping[str, Any] | None) -> Described | None:
    if row is None:
        return None
    levels = tuple(
        Level(level["name"], level["question"], tuple(level["values"]), level["closed"])
        for level in row["levels"]
    )
    by_id = {
        key: Description(
            tuple(a["levels"]),
            tuple(a["also"]),
            tuple(a["sentences"]),
            a["short"],
            tuple(a["nearby"]),
            a["unclear"],
            tuple(a["lookalikes"]),
        )
        for key, a in row["by_id"].items()
    }
    return Described(levels, by_id, dict(row.get("words", {})))
