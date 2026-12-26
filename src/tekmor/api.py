"""What an app uses: build a menu, open it in the right place, and keep it going."""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from tekmor import saved
from tekmor.build import WORKERS, Builder
from tekmor.catalog import check_items, check_variants, group
from tekmor.changes import Changes, Filed
from tekmor.draft import Draft
from tekmor.effort import EffortModel
from tekmor.embedders import Embedder, embedder_named, small_embedder
from tekmor.engine import Engine
from tekmor.errors import CatalogError, SavedMenuError, TekmorError
from tekmor.health import Health, health
from tekmor.items import Item
from tekmor.language import ENGLISH, Language
from tekmor.layout import Search
from tekmor.memory import Memory
from tekmor.models import LanguageModel
from tekmor.recommend import layers_of
from tekmor.retrain import retrained
from tekmor.saved import State
from tekmor.tuning import Tuning
from tekmor.vectors import checked
from tekmor.view import Readable, View
from tekmor.visible import CanSee
from tekmor.visits import Visit


class Menu(Readable):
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
        language: Language = ENGLISH,
    ):
        self._embedder = embedder
        self._llm = llm
        self._planner = planner
        self._search = search
        self._language = language
        self._visits = list(visits)
        self._earlier: State | None = None
        self._changing = threading.RLock()
        """Held while the menu changes, so that two changes at once are both kept."""
        self._recording = threading.Lock()
        self._memory = self._memory_for(state.tuning)
        self._now = self._engine_for(state)

    @property
    def _engine(self) -> Engine:
        return self._now

    @property
    def _state(self) -> State:
        """Kept in the engine, so that a reader in another thread never sees one without the other."""
        return self._engine.state

    @property
    def items(self) -> tuple[Item, ...]:
        return self._state.items

    @property
    def visits(self) -> tuple[Visit, ...]:
        return tuple(self._visits)

    def seen_by(self, can_see: CanSee) -> View:
        """The menu as one person may see it, with everything in it that only reads: ``screen``,
        ``search``, ``top`` and the rest.

        ``can_see`` is the IDs of the items they may see, or a function that says so for one ID.
        What they may not see is in no result, heading or count, and a heading with nothing left
        under it is gone. Something that is added later stays hidden from a list of IDs. A function
        is asked again whenever the menu changes.

        Making one takes 5 to 75 milliseconds, by the size of the catalog. So keep it for as long as
        the permissions hold, and make a new one when they change.
        """
        return View(self, can_see)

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
        engine = self._engine  # Read once, so that a change halfway cannot mix two menus.
        return health(engine.state, engine.unclear, engine.moved)

    @property
    def tuning(self) -> Tuning:
        """How this menu ranks things, opens and learns. Change it with ``tune``."""
        return self._state.tuning

    def tune(self, tuning: Tuning) -> None:
        """Rank, open and learn by these settings from now on. They are saved with the menu.

        The menu itself stays as it is, and no model is asked. ``way`` and ``guess``, ``people`` and
        ``share`` have their effect at the next retrain.
        """
        with self._changing, self._recording:
            if tuning.remembered != self._memory.keep:
                self._memory = self._memory_for(tuning)
            self._now = self._engine_for(replace(self._state, tuning=tuning), self._engine)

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
            self.visits,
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
            now = self._state
            earlier = replace(self._earlier, generation=now.generation, tuning=now.tuning)
            self._now, self._earlier = self._engine_for(earlier), None

    def save(self, path: str | Path) -> None:
        saved.save(Path(path), self._state, self._embedder.name, self._language.name, self.visits)

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        llm: LanguageModel | None = None,
        planner: LanguageModel | None = None,
        embedder: Embedder | None = None,
        search: Search | None = None,
        language: Language = ENGLISH,
        tuning: Tuning | None = None,
    ) -> Menu:
        """Read a saved menu. ``tuning`` takes the place of the settings it was saved with."""
        state, name, spoken, visits = saved.load(Path(path))
        embedder = embedder or embedder_named(name)
        if embedder.name != name:
            raise SavedMenuError(f"This menu was made with {name}, not {embedder.name}.")
        if language.name != spoken:
            raise SavedMenuError(
                f"This menu was made with the language {spoken}, not {language.name}. Pass that one."
            )
        return cls(
            replace(state, tuning=tuning) if tuning else state,
            embedder,
            llm=llm,
            planner=planner,
            search=search,
            visits=visits,
            language=language,
        )

    @property
    def _changes(self) -> Changes:
        return Changes(self._engine, self._builder())

    def _builder(self, workers: int = WORKERS) -> Builder:
        return Builder(
            self._embedder, self._llm, self._planner, workers, self._language, self.tuning
        )

    def _memory_for(self, tuning: Tuning) -> Memory:
        return Memory(checked(self._embedder.vectors), self._visits, tuning.remembered)

    def _change(self, state: State) -> None:
        if state.items == self._state.items and state.top is self._state.top:
            return
        self._earlier = None
        self._now = self._engine_for(state, self._engine)

    def _engine_for(self, state: State, earlier: Engine | None = None) -> Engine:
        return Engine(
            state,
            self._embedder,
            self._llm,
            self._search,
            self._memory,
            earlier,
            self._language,
        )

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
    language: Language = ENGLISH,
    tuning: Tuning | None = None,
    workers: int = WORKERS,
) -> Menu:
    """Build a menu. Each item needs an ``id`` and a ``text``, and may have a ``name``.

    ``llm`` describes and files items and writes the titles. ``planner`` can be a more thoughtful one
    for the few calls that plan categories and titles. Without either, the embeddings do it all, with
    coarser headings.

    An item that many people would look for in other places is in all of them, unless ``multiple_homes``
    is off. Visits can still give it more homes then.
    When people also look in other ways, such as by author or by what a thing is for, each of those gets
    a branch of its own. ``llm`` judges that from the items' fields and descriptions.

    ``search`` is a search of the app's own. It gets the words typed and how many results are wanted,
    and returns item IDs, best first. ``screen`` adds what it finds to what Tekmor found.

    ``language`` holds the words, limits and labels of a catalog that is not in English. Its embedder
    and its model must know that language too.

    ``tuning`` says how the menu ranks things, opens and learns. ``Menu.tune`` changes it later.

    ``workers`` is how many questions ``llm`` and ``planner`` get at once, together.
    """
    catalog = check_items(items)
    if not catalog:
        raise CatalogError("There are no items to make a menu from.")
    check_variants(catalog)
    embedder = embedder or small_embedder()
    effort = effort or EffortModel()
    builder = Builder(embedder, llm, planner, workers, language, tuning)
    entries = group(catalog)
    described = builder.describe(entries)
    top = builder.menu(entries, described, effort, multiple_homes)
    state = State(
        catalog,
        top,
        described,
        effort,
        tuning=tuning or Tuning(),
        multiple_homes=multiple_homes,
        ways=builder.ways(top, catalog, described),
    )
    return Menu(state, embedder, llm=llm, planner=planner, search=search, language=language)


def context(**layers: str | None) -> dict[str, str]:
    """What is known about a person, most important first: ``now``, ``typed``, ``person``, ``history``."""
    return dict(layers_of(layers))
