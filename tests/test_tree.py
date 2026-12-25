"""The choice of what to split a menu by, from how its things are described."""

import json

from tekmor.describe import Describer
from tekmor.described import Described, Description, Level
from tekmor.effort import EffortModel, MenuSizer
from tekmor.errors import RefusalError
from tekmor.filing import NOWHERE, ModelFiler
from tekmor.fit import Fitter
from tekmor.menu import rule_breaks
from tekmor.titles import ExampleTitler, ModelTitler
from tekmor.tree import TreeFiler
from toys import embed, entry

AREAS = ("kitchen", "garden", "garage", "office")
LEVELS = (
    Level("Area", "Where?", AREAS, closed=True),
    Level("Mood", "Which mood?", ("calm", "loud", "odd"), closed=False),
)


def catalog(size):
    return [entry(str(n), f"thing{n}") for n in range(size)]


def described(entries):
    """The area says something about each thing. The mood is noise."""
    return Described(
        LEVELS,
        {
            e.id: Description((AREAS[int(e.id) % 4], ("calm", "loud", "odd")[int(e.id) // 7 % 3]))
            for e in entries
        },
    )


def never(*_):
    raise AssertionError("The model should not have been asked.")


def tree(about, complete=never):
    return TreeFiler(about, ModelFiler(complete), embed, MenuSizer(EffortModel(), 0.25))


def test_things_described_alike_are_filed_together_without_a_model():
    entries = catalog(80)
    about = described(entries)
    rich = about.enrich(entries)
    filed = tree(about).file([rich])
    assert tree(about).best_question(rich, 4).level == 0
    for area in range(4):
        assert len({filed[str(n)] for n in range(area, 80, 4)}) == 1
    assert len(set(filed.values())) == 4


def test_a_thing_without_a_descriptor_is_left_for_the_fitter_to_place():
    entries = catalog(80)
    about = described(entries)
    about.by_id["3"] = Description(("", ""))
    assert tree(about).file([about.enrich(entries)])["3"] == NOWHERE


def test_when_descriptors_cannot_split_items_are_filed_one_by_one():
    entries = catalog(60)
    same = Described(LEVELS, {e.id: Description(("kitchen", "calm")) for e in entries})
    asked = []

    def complete(system, prompt, shape):
        asked.append(system)
        if system == ModelFiler.PLAN:
            return json.dumps(
                {"categories": [{"title": "One", "covers": ""}, {"title": "Two", "covers": ""}]}
            )
        return json.dumps({"filed": []})

    tree(same, complete).file([entries])
    assert ModelFiler.FILE in asked


def test_a_menu_that_misleads_more_costs_more():
    sizer = MenuSizer(EffortModel(), 0.25)
    assert sizer.expected([50, 50], 0.5) > sizer.expected([50, 50], 0.1)
    assert sizer.expected([95, 5], 0.1) > sizer.expected([50, 50], 0.1)


def follow_the_words(system, prompt, shape):
    """Titles name the area. Things are filed by the area in their text."""
    if system == ModelTitler.SYSTEM:
        groups = [part for part in prompt.split("Category ") if part.strip()]
        rows = []
        for number, part in enumerate(groups, 1):
            told = part.split("Described as: ")[1].split(" (")[0] if "Described as" in part else "x"
            rows.append({"category": number, "title": f"{told} {number}"})
        return json.dumps({"titles": rows})
    head, things = prompt.split("Things:\n")
    titles = head.split("Categories:\n")[1].strip().splitlines()
    rows = []
    for line in things.splitlines():
        place = next((n for n, t in enumerate(titles, 1) if t.split()[1] in line), 0)
        rows.append({"thing": int(line.split(". ")[0]), "category": place})
    return json.dumps({"filed": rows})


def test_a_whole_menu_from_descriptors_keeps_the_hard_rules():
    entries = catalog(200)
    about = described(entries)
    levels = {key: value.levels for key, value in about.by_id.items()}
    titler = ModelTitler(follow_the_words, ExampleTitler(), embed=embed, levels=levels)
    top = Fitter(embed, titler, filer=tree(about, follow_the_words)).fit(about.enrich(entries))
    assert rule_breaks(top, entries).total() == 0


def test_a_model_that_refuses_everything_after_the_guide_still_gives_a_whole_menu():
    def complete(system, prompt, shape):
        if system == Describer.GUIDE:
            rows = [vars(level) | {"values": list(level.values)} for level in LEVELS]
            return json.dumps({"levels": rows})
        raise RefusalError("no")

    entries = catalog(120)
    about = Describer(complete, embed=embed).describe(entries)
    titler = ModelTitler(complete, ExampleTitler(), embed=embed)
    top = Fitter(embed, titler, filer=tree(about, complete)).fit(about.enrich(entries))
    assert rule_breaks(top, entries).total() == 0
