"""Everything that making a menu takes, from a list of entries to finished categories."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from tekmor.asking import Turns, told
from tekmor.crowd import Crowd
from tekmor.describe import Describer
from tekmor.described import Described
from tekmor.editor import Editor
from tekmor.effort import EffortModel, MenuSizer
from tekmor.embedders import Embedder
from tekmor.errors import ModelError
from tekmor.filing import ModelFiler
from tekmor.fit import Fitter
from tekmor.homes import MoreHomes
from tekmor.items import Entry, Item
from tekmor.language import ENGLISH, Language
from tekmor.lookalikes import Neighborhood
from tekmor.mend import Mender
from tekmor.menu import Category
from tekmor.misfits import ModelChecker
from tekmor.models import LanguageModel
from tekmor.settle import Settler
from tekmor.titles import ExampleTitler, ModelTitler
from tekmor.tree import TreeFiler
from tekmor.tuning import Tuning
from tekmor.vectors import checked
from tekmor.visits import Visit
from tekmor.wayfinder import WayFinder, evidence_of, searches_of
from tekmor.ways import Way, headings_of, planned

WORKERS = 16
"""Questions the models get at once, unless the app says otherwise."""


class Builder:
    """Describes entries, divides them into categories, and finds the other ways people look.

    ``llm`` does the bulk of the work. ``planner`` can be a more thoughtful model for the few calls
    that plan and check. Without ``llm`` nothing is described and the embeddings do the rest.
    """

    def __init__(
        self,
        embedder: Embedder,
        llm: LanguageModel | None,
        planner: LanguageModel | None = None,
        workers: int = WORKERS,
        language: Language = ENGLISH,
        tuning: Tuning | None = None,
    ):
        self._tuning = tuning
        self._language = language
        self._embed = checked(embedder.vectors)
        self._write = self._plan = self._describer = None
        if llm is not None:
            turns = Turns(workers)
            self._write = turns.taken(told(llm, language))
            self._plan = turns.taken(told(planner or llm, language))
            self._describer = Describer(
                self._write, plan=self._plan, embed=self._embed, language=language
            )

    @property
    def has_model(self) -> bool:
        return self._describer is not None

    def describe(self, entries: Sequence[Entry]) -> Described | None:
        """What a model says about a whole catalog."""
        if self._describer is None:
            return None
        return self._noted(entries, self._describer.describe(entries), entries)

    def describe_more(
        self, described: Described, entries: Sequence[Entry], there: Sequence[Entry]
    ) -> Described:
        """Describe ``entries`` as well, told apart from those that are ``there`` already.

        Without a model, or when it fails, they are left without a description.
        """
        new = {entry.id for entry in entries}
        # What was said about an earlier version of these entries may no longer be true.
        described = described.only(described.by_id.keys() - new)
        if self._describer is None or not entries:
            return described
        others = [entry for entry in there if entry.id not in new]
        try:
            more = self._describer.describe(entries, described, beside=others)
        except ModelError:
            return described
        described = replace(described, by_id={**described.by_id, **more.by_id})
        everyone = [*others, *more.enrich(entries)]
        return Neighborhood(everyone, self._embed).remember(described, [e.id for e in entries])

    def refresh(self, described: Described, entries: Sequence[Entry]) -> Described:
        """Write again what sets entries apart, for those whose lookalikes are no longer the same."""
        assert self._describer is not None
        near = Neighborhood(described.enrich(entries), self._embed)
        moved = near.moved(described)
        by_id = {entry.id: entry for entry in entries}
        others = {k: [by_id[i] for i in ids] for k, ids in near.lookalikes(moved).items()}
        fresh = self._describer.refresh(described, [by_id[key] for key in moved], others)
        # What the model gave nothing for is still out of date, so it stays on the list.
        done = [by_id[key] for key in fresh.differing(described)]
        return self._noted(entries, fresh, done)

    def _noted(
        self, entries: Sequence[Entry], described: Described, done: Sequence[Entry]
    ) -> Described:
        near = Neighborhood(described.enrich(entries), self._embed)
        return near.remember(described, [entry.id for entry in done])

    def menu(
        self,
        entries: Sequence[Entry],
        described: Described | None,
        effort: EffortModel,
        multiple_homes: bool,
    ) -> Category:
        """The categories. Without a model every entry gets one home, because closeness is no sign
        that people would look in a second place."""
        language = self._language
        plain = ExampleTitler(language)
        if described is not None:
            entries = described.enrich(entries)
        if self._write is None or self._plan is None or described is None:
            return Fitter(self._embed, plain, effort=effort, other=language.other).fit(entries)
        levels = {entry.id: described.about(entry.id).levels for entry in entries}
        filer = ModelFiler(self._write, plan=self._plan, language=language)
        tree = TreeFiler(described, filer, self._embed, MenuSizer(effort))
        checker = ModelChecker(self._plan)
        fitter = Fitter(
            self._embed,
            ModelTitler(self._plan, plain, embed=self._embed, levels=levels, language=language),
            filer=tree,
            mender=Mender(self._plan, tree, checker, language),
            effort=effort,
            other=language.other,
        )
        top = Settler(self._plan, checker, self._embed).settle(fitter.fit(entries))
        top = Editor(self._plan, language).edit(top)
        if not multiple_homes:
            return top
        crowd = Crowd(self._write)
        return MoreHomes(self._write, filer, checker, crowd, MenuSizer(effort)).add(top, described)

    def ways(
        self,
        top: Category,
        items: Sequence[Item],
        described: Described | None,
        known: Sequence[Way] = (),
        visits: Sequence[Visit] = (),
        show_searches: bool = False,
    ) -> tuple[Way, ...]:
        """The other ways people look, judged by the model and corrected by what ``visits`` show."""
        found = WayFinder(self._plan, self._language, self._tuning).find(
            top,
            items,
            described,
            known,
            evidence_of(visits, top, items, described, self._language) if visits else None,
            searches_of(visits, top) if show_searches else (),
        )
        return tuple(
            planned(way, headings_of(way, items, described, self._embed, self._language), top)
            for way in found
        )
