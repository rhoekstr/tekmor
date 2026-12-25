"""What an app uses: build a menu, open it in the right place, and keep it going."""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from tekmor import saved
from tekmor.branches import homes
from tekmor.build import WORKERS, Builder
from tekmor.catalog import check_items, check_variants, group
from tekmor.changes import Changes, Filed
from tekmor.draft import Draft
from tekmor.effort import EffortModel
from tekmor.embedders import Embedder, embedder_named, small_embedder
from tekmor.engine import Engine
from tekmor.errors import CatalogError, SavedMenuError, TekmorError
from tekmor.health import Health, health
from tekmor.items import Entry, Item
from tekmor.layout import Layout, Screen, Search
from tekmor.memory import Memory
from tekmor.menu import Category
from tekmor.models import LanguageModel
from tekmor.recommend import Context, Start, layers_of
from tekmor.retrain import retrained
from tekmor.saved import State
from tekmor.vectors import checked
from tekmor.visits import Visit
from tekmor.words import typed


class Menu:
    """A layered menu. Only ``fit`` and an accepted ``retrain`` create or change its categories.

    It can be read and changed from several threads. Readers never wait for a change.
    """

    def __init__(
        self,
        state: State,
        embedder: Embedder,
        *,
        llm: LanguageModel | None = None,
        planner: LanguageModel | None = None,
        search: Search | None = None,
        visits: Iterable[Visit] = (),
    ):
        self._embedder = embedder
        self._llm = llm
        self._planner = planner
        self._search = search
        self._visits = list(visits)
        self._earlier: State | None = None
        self._changing = threading.RLock()
        """Held while the menu changes, so that two changes at once are both kept."""
        self._recording = threading.Lock()
        self._memory = Memory(checked(embedder.vectors), self._visits)
        self._engine = self._engine_for(state)

    @property
    def _state(self) -> State:
        """Kept in the engine, so that a reader in another thread never sees one without the other."""
        return self._engine.state

    @property
    def top(self) -> Category:
        """The whole menu. An option is a ``Category`` to open, or an ``Entry`` to pick.

        Branches for the other ways people look, such as "By Author", come last.
        """
        return self._engine.top

    @property
    def items(self) -> tuple[Item, ...]:
        return self._state.items

    @property
    def visits(self) -> tuple[Visit, ...]:
        return tuple(self._visits)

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
        text: str | None,
        layout: Layout | None = None,
        *,
        also: Iterable[str] | None = None,
    ) -> Screen:
        """Search results with the menus around them, each part as long as ``layout`` says.

        The app's own ``search``, when the menu was given one, fills a second part with what
        Tekmor's search did not show. An app that has already searched can pass those IDs as
        ``also`` instead, best first. Never asks the model.
        """
        return self._engine.arranger.arrange(typed(text), layout or Layout(), also)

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

    def add(self, items: Iterable[Item | Mapping[str, Any]]) -> list[Filed]:
        """File new items into the categories that suit them best. Categories never change."""
        with self._changing:
            after, filed = self._changes.add(items)
            self._change(after)
        return filed

    def update(self, items: Iterable[Item | Mapping[str, Any]]) -> tuple[str, ...]:
        """Take in new versions of items that are here already, and say which entries changed.

        Only entries whose text, name, hint or category changed are described again, so passing the
        whole catalog costs no more than passing the changes. Everything stays where it is in the
        menu. An entry that no longer suits its place is listed by ``health`` as weak.
        """
        with self._changing:
            after, changed = self._changes.update(items)
            self._change(after)
        return changed

    def remove(self, item_ids: Iterable[str]) -> None:
        """Take items out. A category may be left short, and ``health`` will say so."""
        with self._changing:
            self._change(self._changes.remove(item_ids))

    def health(self) -> Health:
        return health(self._state, self._engine.unclear, self._engine.moved)

    def record(self, visit: Visit) -> None:
        """Remember one person's path.

        A visit with what they typed as its ``context`` and the item they opened as ``found`` counts
        from now on: ``search``, ``screen`` and ``place`` bring that item up for words like those.
        """
        if not isinstance(visit, Visit):
            raise TypeError(f"Only a Visit can be recorded, not {type(visit).__name__}.")
        with self._recording:
            self._memory.add(visit)
            self._visits.append(visit)

    def retrain(
        self,
        *,
        refresh_lookalikes: bool = False,
        show_searches: bool = False,
        workers: int = WORKERS,
    ) -> Draft:
        """Build the menu again from the items it holds now. Nothing changes until ``accept``.

        Popular things that many people first looked for elsewhere get a home there. The recorded
        visits decide that, and ``diff().learned`` lists them.

        Every description is kept, so a language model is only asked about the menu itself. Use
        ``refresh_lookalikes`` after big changes to the catalog. It writes the sentence that sets an
        entry apart again, for the entries that ``health().moved`` lists and no others.

        Visits also teach which other ways people look, such as by maker, and that is counted here
        on the device. With ``show_searches`` the model also reads up to 40 of the searches people
        typed. Those can be personal, so nothing is sent unless you ask for it.

        ``workers`` is how many questions the model gets at once, as in ``fit``.
        """
        if refresh_lookalikes and self._llm is None:
            raise TekmorError("Refreshing lookalikes needs a language model.")
        before = self._state
        after = retrained(
            before,
            self._builder(workers),
            self._visits,
            refresh_lookalikes=refresh_lookalikes,
            show_searches=show_searches,
        )
        return Draft(before, after, self._accept)

    def undo(self) -> None:
        """Go back to the menu as it was before the last accepted retrain."""
        with self._changing:
            if self._earlier is None:
                raise TekmorError("There is no earlier version to go back to.")
            # The count goes on, so that the IDs of the menu that is dropped are never given again.
            earlier = replace(self._earlier, generation=self._state.generation)
            self._engine, self._earlier = self._engine_for(earlier), None

    def save(self, path: str | Path) -> None:
        saved.save(Path(path), self._state, self._embedder.name, self.visits)

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        llm: LanguageModel | None = None,
        planner: LanguageModel | None = None,
        embedder: Embedder | None = None,
        search: Search | None = None,
    ) -> Menu:
        state, name, visits = saved.load(Path(path))
        embedder = embedder or embedder_named(name)
        if embedder.name != name:
            raise SavedMenuError(f"This menu was made with {name}, not {embedder.name}.")
        return cls(state, embedder, llm=llm, planner=planner, search=search, visits=visits)

    @property
    def _changes(self) -> Changes:
        return Changes(self._engine, self._builder())

    def _builder(self, workers: int = WORKERS) -> Builder:
        return Builder(self._embedder, self._llm, self._planner, workers)

    def _change(self, state: State) -> None:
        if state.items == self._state.items and state.top is self._state.top:
            return
        self._earlier = None
        self._engine = self._engine_for(state, self._engine)

    def _engine_for(self, state: State, earlier: Engine | None = None) -> Engine:
        return Engine(state, self._embedder, self._llm, self._search, self._memory, earlier)

    def _accept(self, before: State, after: State) -> None:
        with self._changing:
            if self._state is not before:
                raise TekmorError("The menu has changed since this draft was made. Retrain again.")
            self._change(after)
            self._earlier = before


def fit(
    items: Iterable[Item | Mapping[str, Any]],
    *,
    llm: LanguageModel | None = None,
    planner: LanguageModel | None = None,
    embedder: Embedder | None = None,
    effort: EffortModel | None = None,
    multiple_homes: bool = True,
    search: Search | None = None,
    workers: int = WORKERS,
) -> Menu:
    """Build a menu. Each item needs an ``id`` and a ``text``, and may have a ``name``.

    ``llm`` describes and files items and writes the titles. ``planner`` can be a more thoughtful one
    for the few calls that plan categories and titles. Without either, the embeddings do it all, with
    coarser headings.

    An item that many people would look for in a second place is in both, unless ``multiple_homes``
    is off. Visits can still give it a second home then.
    When people also look in other ways, such as by author or by what a thing is for, each of those gets
    a branch of its own. ``llm`` judges that from the items' fields and descriptions.

    ``search`` is a search of the app's own. It gets the words typed and how many results are wanted,
    and returns item IDs, best first. ``screen`` adds what it finds to what Tekmor found.

    ``workers`` is how many questions ``llm`` and ``planner`` get at once, together.
    """
    catalog = check_items(items)
    if not catalog:
        raise CatalogError("There are no items to make a menu from.")
    check_variants(catalog)
    embedder = embedder or small_embedder()
    effort = effort or EffortModel()
    builder = Builder(embedder, llm, planner, workers)
    entries = group(catalog)
    described = builder.describe(entries)
    top = builder.menu(entries, described, effort, multiple_homes)
    state = State(
        catalog,
        top,
        described,
        effort,
        multiple_homes=multiple_homes,
        ways=builder.ways(top, catalog, described),
    )
    return Menu(state, embedder, llm=llm, planner=planner, search=search)


def _checked_limit(limit: int) -> int:
    if limit < 0:
        raise ValueError("A limit must be zero or more.")
    return limit


def context(**layers: str | None) -> dict[str, str]:
    """What is known about a person, most important first: ``now``, ``typed``, ``person``, ``history``."""
    return dict(layers_of(layers))
