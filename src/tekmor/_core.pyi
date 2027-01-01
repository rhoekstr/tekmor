"""Tekmor's core, which is written in Rust. Use the rest of the package, and not this directly."""

from collections.abc import Iterable, Sequence
from typing import Any

__version__: str
ROOT: str
SMALL_WORDS: list[str]
"""Every category ID starts with this, and no item ID may, so the two never clash."""
LARGEST_MENU: int
MIN_CATEGORY_SIZE: int

ItemParts = tuple[str, str, str, list[tuple[str, str]], str | None]
VisitParts = tuple[list[str], str | None, str | None]
Layers = Sequence[tuple[str, str]]
Liked = tuple[list[tuple[str, float]] | None, bool]

class Entry:
    """One line in a menu: a single item, or a group of variants behind a picker."""

    def __new__(
        cls,
        id: str,
        name: str,
        text: str,
        item_ids: Sequence[str],
        hint: str = "",
        short: str = "",
        category: str = "",
        type: str = "",
        detail: str = "",
    ) -> Entry: ...
    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def text(self) -> str: ...
    @property
    def item_ids(self) -> tuple[str, ...]: ...
    @property
    def hint(self) -> str: ...
    @property
    def short(self) -> str:
        """A name of at most four words, for when the official one is too long for a menu."""
    @property
    def category(self) -> str:
        """Where the owner of the catalog keeps it. Only used when the name alone is unclear."""
    @property
    def type(self) -> str:
        """What type of thing it is, when the menu was given a ``type_field``. If not, it is empty."""
    @property
    def detail(self) -> str:
        """What sets it apart from others in the menu with its name and type: another of its fields,
        or the heading it stands under. Empty when no other has both. Show it beside the name."""
    @property
    def label(self) -> str:
        """What a menu shows."""
    @property
    def full(self) -> str:
        """The official name, with the hint. What a model gets to see."""
    @property
    def embedded(self) -> str:
        """What is turned into a vector to compare it with others."""

class Category:
    """An option that opens another menu. The top of a menu is a category too."""

    def __new__(
        cls,
        id: str,
        title: str,
        options: Iterable[Category | Entry],
        under: str = "",
        step: bool = False,
    ) -> Category: ...
    @property
    def id(self) -> str: ...
    @property
    def title(self) -> str: ...
    @property
    def options(self) -> tuple[Category | Entry, ...]: ...
    @property
    def under(self) -> str:
        """The heading above this one, given when the category is shown away from its own menu."""
    @property
    def step(self) -> bool:
        """Whether this only leads on to other headings, such as a stretch of the alphabet."""
    @property
    def label(self) -> str:
        """What a menu shows."""
    def categories(self) -> list[Category]:
        """This category and every category below it, top first."""
    def entries(self) -> list[Entry]:
        """Every entry below this category, once for each home it has."""
    def distinct(self) -> list[Entry]:
        """Every entry below this category once, in menu order, even when it has several homes."""
    def by_item(self) -> dict[str, Entry]:
        """The entry that shows each item, and the entry for its own ID when no item has that ID."""

class EffortModel:
    """What opening a menu, reading a line and going back cost a person, counted in lines read."""

    def __new__(
        cls, open_cost: float = 18.0, read_cost: float = 1.0, back_in_opens: float = 2.0
    ) -> EffortModel: ...
    @property
    def open_cost(self) -> float: ...
    @property
    def read_cost(self) -> float: ...
    @property
    def back_in_opens(self) -> float: ...
    @property
    def back_cost(self) -> float: ...
    def opening(self, options: int) -> float:
        """Open one menu and read all of its options."""
    def best_size(self) -> float:
        """How many options a menu has when finding something costs the least."""
    def giving_up(self, moves: int) -> float:
        """The effort charged for a goal nobody reached: that many openings of a best-size menu."""

class Job:
    def step(self) -> list[tuple[Any, ...]] | None: ...
    def result(self) -> Any: ...
    def text(self, ticket: int, text: str) -> None: ...
    def vectors(self, ticket: int, width: int, numbers: bytes) -> None: ...
    def words(self, ticket: int, words: list[list[str]]) -> None: ...
    def ids(self, ticket: int, ids: list[str]) -> None: ...
    def scores(self, ticket: int, scores: list[tuple[str, float]]) -> None: ...
    def fail(self, ticket: int, error: str, message: str) -> None: ...

class Embedder:
    @staticmethod
    def host(name: str) -> Embedder: ...
    @staticmethod
    def small(tokenizer: bytes, weights: bytes) -> Embedder: ...
    @staticmethod
    def words() -> Embedder: ...
    @property
    def name(self) -> str: ...
    def vectors(self, texts: list[str]) -> Job: ...

class Language:
    def __new__(
        cls,
        name: str,
        words: str,
        note: str,
        limits: tuple[int, int, int, int],
        joining: set[str],
        vague: set[str],
        nothing: set[str],
        small: set[str],
        labels: tuple[str, str, str, str, str],
    ) -> Language: ...

class Tuning:
    def __new__(cls, settings: str) -> Tuning: ...
    def settings(self, only_changed: bool) -> str: ...

class Engine:
    def is_same(self, other: Engine) -> bool: ...
    def seen_by(self, seen: set[str]) -> Engine: ...
    def item_ids(self) -> tuple[str, ...]: ...
    def items(self) -> list[ItemParts]: ...
    def tuning(self) -> Tuning: ...
    def path(self, item: str) -> tuple[str, ...]: ...
    def top(self) -> Job: ...
    def trail(self, category: str) -> Job: ...
    def place(self, layers: Layers, ask_model: bool, liked: Liked) -> Job: ...
    def screen(
        self,
        layers: Layers,
        typing: bool,
        layout: tuple[int, int, int | None, int, int, float],
        also: list[str] | None,
        liked: Liked,
    ) -> Job: ...
    def open(self, category: str, layers: Layers, limit: int | None, liked: Liked) -> Job: ...
    def beside(self, item: str, limit: int) -> Job: ...
    def search(self, text: str, typing: bool, limit: int, liked: Liked) -> Job: ...
    def health(self) -> Job: ...

class Saved:
    def __new__(cls, text: str, place: str) -> Saved: ...
    @property
    def embedder(self) -> str: ...

class Menu:
    @staticmethod
    def fit(
        items: list[ItemParts],
        embedder: Embedder,
        language: Language,
        has_model: bool,
        has_search: bool,
        effort: EffortModel | None,
        tuning: Tuning | None,
        multiple_homes: bool,
        type_field: str | None,
        heading_field: str | None,
        workers: int,
    ) -> Job: ...
    @staticmethod
    def open(
        saved: Saved,
        embedder: Embedder,
        language: Language,
        has_model: bool,
        has_search: bool,
        tuning: Tuning | None,
        type_field: str | None,
    ) -> Menu: ...
    def save(self) -> str: ...
    def now(self) -> Engine: ...
    def visits(self) -> list[VisitParts]: ...
    def add(self, items: list[ItemParts], workers: int) -> Job: ...
    def update(self, items: list[ItemParts], workers: int) -> Job: ...
    def remove(self, ids: list[str]) -> None: ...
    def tune(self, tuning: Tuning) -> None: ...
    def record(self, visit: VisitParts) -> None: ...
    def retrain(self, refresh_lookalikes: bool, show_searches: bool, workers: int) -> Job: ...
    def accept(self, draft: Draft) -> None: ...
    def undo(self) -> None: ...

class Draft:
    def top(self) -> Category: ...
    def diff(self) -> tuple[Any, ...]: ...

def group_variants(items: list[ItemParts]) -> list[Entry]: ...
def english_words(text: str) -> list[str]:
    """English words without the common ones, cut to their stems."""

def plain_words(text: str) -> list[str]:
    """Every word in lower case and nothing more, for any language that puts spaces between words."""
