"""What an app uses: build a menu, open it in the right place, and keep it going."""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from tekmor import _core, files
from tekmor._core import EffortModel
from tekmor.embedders import Embedder, core_of, embedder_named, small_embedder
from tekmor.errors import SavedMenuError
from tekmor.host import Host, Search, id_list
from tekmor.items import Item, item_parts
from tekmor.language import ENGLISH, Language
from tekmor.models import LanguageModel
from tekmor.tuning import Tuning
from tekmor.upkeep import Draft, Filed, Health
from tekmor.view import CanSee, Readable, View, layers_of
from tekmor.visits import Visit

WORKERS = 16
"""Questions for a model at once, unless the app says otherwise."""


class Menu(Readable):
    """A layered menu. Only ``fit`` and an accepted ``retrain`` create or change its categories.

    It can be read and changed from several threads. Readers never wait for a change.
    """

    def __init__(self, core: _core.Menu, host: Host):
        """Use ``fit`` or ``Menu.load`` to make one."""
        self._core = core
        self._host = host
        self._changing = threading.RLock()
        """Held while the menu changes, so that two changes at once are both kept."""

    @property
    def _engine(self) -> _core.Engine:
        return self._core.now()

    @property
    def items(self) -> tuple[Item, ...]:
        rows = self._engine.items()
        return tuple(Item(key, text, name, dict(f), lead) for key, text, name, f, lead in rows)

    @property
    def visits(self) -> tuple[Visit, ...]:
        """The latest recorded visits, as many as the menu remembers."""
        return tuple(Visit(tuple(chosen), *rest) for chosen, *rest in self._core.visits())

    def seen_by(self, can_see: CanSee) -> View:
        """The menu as one person may see it, with everything in it that only reads: ``screen``,
        ``search``, ``top`` and the rest.

        ``can_see`` is the IDs of the items they may see, or a function that says so for one ID.
        What they may not see is in no result, heading or count, and a heading with nothing left
        under it is gone. Something that is added later stays hidden from a list of IDs. A function
        is asked again whenever the menu changes.

        Making one takes 1 to 10 milliseconds, by the size of the catalog. So keep it for as long as
        the permissions hold, and make a new one when they change.
        """
        return View(self, can_see)

    def add(
        self, items: Iterable[Item | Mapping[str, Any]], *, workers: int = WORKERS
    ) -> list[Filed]:
        """File new items into the categories that suit them best. Categories never change.

        ``workers`` is how many questions the model gets at once, as in ``fit``.
        One change waits for another, so a model or embedder of your own must not change the menu.
        """
        rows = item_parts(items)
        with self._changing:
            filed = self._host.run(self._core.add(rows, _checked(workers)))
        return [Filed(key, path, "weak" if weak else "strong") for key, path, weak in filed]

    def update(
        self, items: Iterable[Item | Mapping[str, Any]], *, workers: int = WORKERS
    ) -> tuple[str, ...]:
        """Take in new versions of items that are here already, and say which entries changed.

        Only entries whose text, name, hint or category changed are described again, so passing the
        whole catalog costs no more than passing the changes. Everything stays where it is in the
        menu. An entry that no longer suits its place is listed by ``health`` as weak.

        ``workers`` is how many questions the model gets at once, as in ``fit``.
        """
        rows = item_parts(items)
        with self._changing:
            changed: tuple[str, ...] = self._host.run(self._core.update(rows, _checked(workers)))
        return changed

    def remove(self, item_ids: Iterable[str]) -> None:
        """Take items out. A category may be left short, and ``health`` will say so."""
        gone = id_list(item_ids)
        with self._changing:
            self._core.remove(gone)

    def health(self) -> Health:
        counts, lists, retrain, same, unplaced = self._host.run(self._engine.health())
        return Health(*(*counts, *lists, retrain, same, unplaced))

    @property
    def tuning(self) -> Tuning:
        """How this menu ranks things, opens and learns. Change it with ``tune``."""
        return Tuning._from_core(self._engine.tuning())

    def tune(self, tuning: Tuning) -> None:
        """Rank, open and learn by these settings from now on. They are saved with the menu.

        The menu itself stays as it is, and no model is asked. ``way`` and ``guess``, ``people`` and
        ``share`` have their effect at the next retrain.
        """
        with self._changing:
            self._core.tune(tuning._for_core())

    def record(self, visit: Visit) -> None:
        """Remember one person's path.

        A visit with what they typed as its ``context`` and the item they opened as ``found`` counts
        from now on: ``search``, ``screen`` and ``place`` bring that item up for words like those.
        """
        if not isinstance(visit, Visit):
            raise TypeError(f"Only a Visit can be recorded, not {type(visit).__name__}.")
        self._core.record((list(visit.chosen), visit.found, visit.context))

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
        job = self._core.retrain(refresh_lookalikes, show_searches, _checked(workers))
        return Draft(self._core, self._host.run(job), self._changing)

    def undo(self) -> None:
        """Go back to the menu as it was before the last accepted retrain."""
        with self._changing:
            self._core.undo()

    def save(self, path: str | Path) -> None:
        """Write the menu to one readable file, with everything in it but the models."""
        files.write(Path(path), self._core.save().encode())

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
        type_field: str | None = None,
    ) -> Menu:
        """Read a saved menu.

        ``tuning`` takes the place of the settings it was saved with, and ``type_field`` of the field
        it was saved with. So a menu that was made without types can get them here.
        """
        try:
            text = Path(path).read_text(encoding="utf-8")
        except ValueError as error:
            raise SavedMenuError(f"{path} is not a saved menu: {error}") from error
        saved = _core.Saved(text, str(path))
        embedder = embedder or embedder_named(saved.embedder)
        core = _core.Menu.open(
            saved,
            core_of(embedder),
            language._for_core(),
            llm is not None,
            search is not None,
            tuning._for_core() if tuning else None,
            type_field,
        )
        return cls(core, Host(embedder, llm, planner, search, language.words))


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
    type_field: str | None = None,
    heading_field: str | None = None,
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

    ``type_field`` names the field that says what type of thing each item is, such as "kind" with the
    values "Home state" and "Work state". Every entry then has that as its ``type``, so an app can
    show it beside the name.

    ``heading_field`` names the field with the heading each item goes under, such as "Games", or
    "Games > Puzzles" for a heading inside one. These then are the main menu, in the order they first
    come up, and nothing is invented beside them. Use it when you can sort the items yourself, as a
    coding agent can: that needs no ``llm`` and no key. " | " puts an item in two places, as in
    "Games | Gifts". A heading needs three items or more, and ``Menu.health`` lists the items that
    stand under none of their headings as ``unplaced``.

        rows = [
            {"id": "1", "name": "Chess set", "text": "A board game for two. Also: strategy, gift",
             "fields": {"heading": "Games > Board games"}},
            ...
        ]
        menu = tekmor.fit(rows, heading_field="heading")

    ``workers`` is how many questions ``llm`` and ``planner`` get at once, together.
    """
    rows = item_parts(items)
    embedder = embedder or small_embedder()
    host = Host(embedder, llm, planner, search, language.words)
    job = _core.Menu.fit(
        rows,
        core_of(embedder),
        language._for_core(),
        llm is not None,
        search is not None,
        effort,
        tuning._for_core() if tuning else None,
        multiple_homes,
        type_field,
        heading_field,
        _checked(workers),
    )
    return Menu(host.run(job), host)


def _checked(workers: int) -> int:
    if workers < 1:
        raise ValueError("A model needs at least one worker to answer anything.")
    return workers


def context(**layers: str | None) -> dict[str, str]:
    """What is known about a person, most important first: ``now``, ``typed``, ``person``, ``history``."""
    return dict(layers_of(layers))
