"""Everything that can be asked of a menu, for the whole menu and for what one person may see."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from tekmor import _core
from tekmor.host import Host, id_list
from tekmor.items import Entry
from tekmor.likes import Likes, Spot, scored
from tekmor.menu import Category
from tekmor.screens import Layout, Opened, Screen, Start, by_type
from tekmor.words import typed

if TYPE_CHECKING:
    from tekmor.api import Menu

Context = str | Mapping[str, str | None] | None
"""Plain text, or named layers with the most important first. Empty layers are left out."""

CanSee = Iterable[str] | Callable[[str], bool]
"""The IDs of the items someone may see, or a function that says so for one ID."""


class Readable:
    """The questions, all answered from one engine. So what the engine does not hold cannot show."""

    _host: Host

    @property
    def _engine(self) -> _core.Engine:
        raise NotImplementedError

    @property
    def top(self) -> Category:
        """The whole menu. An option is a ``Category`` to open, or an ``Entry`` to pick.

        Branches for the other ways people look, such as "Authors", come last.
        """
        top: Category = self._host.run(self._engine.top())
        return top

    def place(
        self, context: Context, *, seconds: float | None = 0, likes: Likes | None = None
    ) -> Start:
        """Where to open the menu for this person: likely items first, then the best branches.

        No model is asked, so opening a menu costs nothing. An app that wants the model's guess as
        well can give it ``seconds`` to answer, or None for as long as it takes. After that,
        closeness decides. ``likes`` works as in ``screen``.
        """
        ask = seconds is None or seconds > 0  # An app may have used up its time already.
        menu, paths, confidence, reason, guessed, related = self._liked(
            self._engine, likes, lambda e, liked: e.place(layers_of(context), ask, liked), seconds
        )
        return Start(
            menu, paths, confidence, reason, "llm" if guessed else "embeddings", tuple(related)
        )

    def screen(
        self,
        context: Context,
        layout: Layout | None = None,
        *,
        typing: bool = False,
        also: Iterable[str] | None = None,
        likes: Likes | None = None,
    ) -> Screen:
        """Search results with the menus around them, each part as long as ``layout`` says.

        ``context`` is what someone typed. Before they type, it can be what the app knows about them,
        such as their agency or the page they are on, so that the screen is never blank. Several facts
        go in as named layers, the most important first.

        Turn ``typing`` on while someone is still typing, and off when they are done. The last word
        may then be half a word, so "oh" finds Ohio.

        The app's own ``search``, when the menu was given one, fills a second part with what
        Tekmor's search did not show. An app that has already searched can pass those IDs as
        ``also`` instead, best first. Never asks the model.

        ``likes`` is what a recommender says about this person or the basket in front of them: a
        score for each item ID on any scale, or only the IDs, best first. It can also be a function
        that is given a ``Spot`` and returns those. It moves results and headings up, and with an
        empty context it decides alone.
        """
        shown = layout or Layout()
        lines = (shown.results, shown.fewest, shown.more, shown.menus, shown.above, shown.close)
        found = None if also is None else id_list(also)
        results, more, menus, matched, guesses, corrected = self._liked(
            self._engine,
            likes,
            lambda e, liked: e.screen(layers_of(context), typing, lines, found, liked),
        )
        picks = (*results, *more)
        groups = shown.group_from is not None and len(picks) >= shown.group_from
        return Screen(
            tuple(results),
            tuple(more),
            tuple(menus),
            matched,
            guesses,
            by_type(picks) if groups else (),
            dict(corrected),
        )

    def open(
        self,
        category_id: str,
        context: Context = None,
        *,
        limit: int | None = None,
        likes: Likes | None = None,
    ) -> Opened:
        """What is in one category, the likeliest things first and at most ``limit`` of them.

        ``context`` is what someone typed before they opened it, if anything. ``likes`` works as in
        ``screen``, and a function is told which categories lead here. With neither, things stay in
        the order of the menu. Those past the limit are in ``rest``, and headings always all show.
        """
        count = None if limit is None else _checked_limit(limit)
        category, items, headings, rest = self._liked(
            self._engine,
            likes,
            lambda e, liked: e.open(category_id, layers_of(context), count, liked),
        )
        return Opened(category, tuple(items), tuple(headings), tuple(rest))

    def beside(self, item_id: str, limit: int = 5) -> tuple[Category, ...]:
        """What to show next to one item: similar ones, and its fellows in every way people look."""
        return tuple(self._host.run(self._engine.beside(item_id, _checked_limit(limit))))

    def search(
        self,
        text: str | None,
        limit: int = 20,
        *,
        typing: bool = False,
        likes: Likes | None = None,
    ) -> tuple[Entry, ...]:
        """The entries closest to these words, in meaning and in wording. Never asks the model.

        ``typing`` and ``likes`` work as in ``screen``.
        """
        words, limit = typed(text), _checked_limit(limit)
        return tuple(
            self._liked(self._engine, likes, lambda e, liked: e.search(words, typing, limit, liked))
        )

    def path(self, item_id: str) -> tuple[str, ...]:
        """The titles above an item."""
        return self._engine.path(item_id)

    def _liked(
        self,
        engine: _core.Engine,
        likes: Likes | None,
        job: Callable[[_core.Engine, _core.Liked], _core.Job],
        seconds: float | None = None,
    ) -> Any:
        """The answer to a question that a recommender may have a say in."""
        if not callable(likes):
            return self._host.run(
                job(engine, (None if likes is None else scored(likes), False)), seconds=seconds
            )
        ask = likes

        def at(
            texts: Sequence[str], path: Sequence[str], items: Sequence[str]
        ) -> list[tuple[str, float]]:
            opened = self._host.run(engine.trail(path[-1])) if path else ()
            return scored(ask(Spot(tuple(texts), tuple(opened), tuple(items))))

        return self._host.run(job(engine, (None, True)), likes=at, seconds=seconds)


class View(Readable):
    """A menu as one person sees it. Make one with ``menu.seen_by``.

    It follows the menu when that changes. Asked about something hidden, it answers as if there were
    no such item.
    """

    def __init__(self, menu: Menu, can_see: CanSee):
        self._menu = menu
        self._host = menu._host
        self._sees = _checked_sight(can_see)
        self._made = self._make()

    @property
    def _engine(self) -> _core.Engine:
        whole, mine = self._made
        if not whole.is_same(self._menu._engine):
            whole, mine = self._made = self._make()
        return mine

    def _make(self) -> tuple[_core.Engine, _core.Engine]:
        """The engine of the whole menu, and what is left of it for this person."""
        whole = self._menu._engine
        return whole, whole.seen_by({key for key in whole.item_ids() if self._sees(key)})


def layers_of(context: Context) -> list[tuple[str, str]]:
    """The name and words of every layer that says something."""
    layers = context if isinstance(context, Mapping) else {"context": context}
    return [(name, words) for name, value in layers.items() if (words := typed(value)).strip()]


def _checked_sight(can_see: CanSee) -> Callable[[str], bool]:
    """One question for each item. Anything but a clear yes or no is an error, never a yes."""
    if callable(can_see):
        ask = can_see

        def asked(item_id: str) -> bool:
            answer = ask(item_id)
            # An async function that nobody awaited gives an object, which would pass for a yes.
            if not isinstance(answer, bool) and type(answer).__name__ not in ("bool", "bool_"):
                raise TypeError(f"can_see must answer True or False, not {type(answer).__name__}.")
            return bool(answer)

        return asked
    # Of a mapping only the keys would count, so {"a": False} would pass for a yes.
    if isinstance(can_see, str | Mapping) or not isinstance(can_see, Iterable):
        raise TypeError("can_see must be the IDs of items, or a function that takes one ID.")
    return frozenset(can_see).__contains__


def _checked_limit(limit: int) -> int:
    if limit < 0:
        raise ValueError("A limit must be zero or more.")
    return limit
