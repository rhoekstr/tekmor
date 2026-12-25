"""Everything that can be asked of a menu, for the whole menu and for what one person may see."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

from tekmor.branches import homes
from tekmor.engine import Engine
from tekmor.items import Entry
from tekmor.layout import Layout, Screen
from tekmor.menu import Category
from tekmor.recommend import Context, Start, layers_of
from tekmor.visible import CanSee, VisibleEngine, checked_sight
from tekmor.words import typed

if TYPE_CHECKING:
    from tekmor.api import Menu


class Readable:
    """The questions, all answered from one engine. So what the engine does not hold cannot show."""

    @property
    def _engine(self) -> Engine:
        raise NotImplementedError

    @property
    def top(self) -> Category:
        """The whole menu. An option is a ``Category`` to open, or an ``Entry`` to pick.

        Branches for the other ways people look, such as "By Author", come last.
        """
        return self._engine.top

    def place(self, context: Context, *, seconds: float | None = 0) -> Start:
        """Where to open the menu for this person: likely items first, then the best branches.

        No model is asked, so opening a menu costs nothing. An app that wants the model's guess as
        well can give it ``seconds`` to answer. After that, closeness decides.
        """
        engine = self._engine
        start = engine.recommender.place(context, seconds=seconds)
        layers = layers_of(context)
        if not layers or not engine.placer.knows(layers[0][1]):
            return start
        shown = {option.id for option in start.menu.options}
        return replace(start, related=engine.discoverer.related(layers[0][1], shown))

    def screen(
        self,
        context: Context,
        layout: Layout | None = None,
        *,
        also: Iterable[str] | None = None,
    ) -> Screen:
        """Search results with the menus around them, each part as long as ``layout`` says.

        ``context`` is what someone typed. Before they type, it can be what the app knows about them,
        such as their agency or the page they are on, so that the screen is never blank. Several facts
        go in as named layers, the most important first.

        The app's own ``search``, when the menu was given one, fills a second part with what
        Tekmor's search did not show. An app that has already searched can pass those IDs as
        ``also`` instead, best first. Never asks the model.
        """
        texts = [words for _, words in layers_of(context)]
        return self._engine.arranger.arrange(texts, layout or Layout(), also)

    def beside(self, item_id: str, limit: int = 5) -> tuple[Category, ...]:
        """What to show next to one item: similar ones, and its fellows in every way people look."""
        engine, limit = self._engine, _checked_limit(limit)
        entry_id = engine.entry_id(item_id)
        return engine.discoverer.beside(entry_id, engine.ways, limit) if limit else ()

    def search(self, text: str | None, limit: int = 20) -> tuple[Entry, ...]:
        """The entries closest to these words, in meaning and in wording. Never asks the model."""
        words, limit = typed(text), _checked_limit(limit)
        return self._engine.placer.search(words, limit) if words.strip() else ()

    def path(self, item_id: str) -> tuple[str, ...]:
        """The titles above an item."""
        engine = self._engine
        return homes(engine.state.top)[engine.entry_id(item_id)][1]


class View(Readable):
    """A menu as one person sees it. Make one with ``menu.seen_by``.

    It follows the menu when that changes. Asked about something hidden, it answers as if there were
    no such item.
    """

    def __init__(self, menu: Menu, can_see: CanSee):
        self._menu = menu
        self._sees = checked_sight(can_see)
        self._made = self._make()

    @property
    def _engine(self) -> Engine:
        whole, mine = self._made
        if whole is not self._menu._engine:
            whole, mine = self._made = self._make()
        return mine

    def _make(self) -> tuple[Engine, Engine]:
        """The engine of the whole menu, and what is left of it for this person."""
        whole = self._menu._engine
        return whole, VisibleEngine.of(whole, self._sees)


def _checked_limit(limit: int) -> int:
    if limit < 0:
        raise ValueError("A limit must be zero or more.")
    return limit
