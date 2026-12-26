"""What a model says about each item, and what is done when it says nothing useful."""

import json

from tekmor.describe import Describer
from tekmor.described import Described, Description, Level
from tekmor.errors import RefusalError
from tekmor.items import Entry
from tekmor.unclear import ClarityChecker
from toys import embed, entry

LEVELS = (
    Level("Area", "Where?", ("kitchen", "garden"), closed=True),
    Level("Mood", "Which mood?", ("calm", "loud", "odd"), closed=False),
)


def test_the_describer_accepts_only_listed_values_on_closed_levels_and_asks_again():
    calls = []

    def complete(system, prompt, shape):
        if system == Describer.GUIDE:
            rows = [vars(level) | {"values": list(level.values)} for level in LEVELS]
            return json.dumps({"levels": rows})
        if system == ClarityChecker.SYSTEM:
            return json.dumps({"unclear": [2, 99]})
        things = prompt.split("Things:\n")[1].splitlines()
        if system in (Describer.PLAIN, Describer.APART):
            word = "plain" if system == Describer.PLAIN else "apart"
            rows = [{"thing": n, "text": f"{word} {n}"} for n in range(1, len(things) + 1)]
            return json.dumps({"things": [*rows, {"thing": 99, "text": "stray"}]})
        if system == Describer.NEARBY:
            rows = [{"thing": n, "searches": ["Dry  skin"]} for n in range(1, len(things) + 1)]
            return json.dumps({"things": rows})
        calls.append(len(things))
        if len(calls) == 1:
            return json.dumps({"things": []})
        rows = [
            {"thing": n, "levels": ["Kitchen" if n == 1 else "Attic", "Odd"], "also": ["gizmo"]}
            for n in range(1, len(things) + 1)
        ]
        return json.dumps({"things": [*rows, {"thing": 99, "levels": [], "also": []}]})

    entries = [entry(str(n), f"thing{n}") for n in range(4)]
    about = Describer(complete, embed=embed).describe(entries)
    assert calls == [4, 4]
    assert about.by_id["0"] == Description(
        ("kitchen", "odd"), ("gizmo",), ("plain 1", "apart 1"), "", ("dry skin",)
    )
    assert about.by_id["1"].levels == ("", "odd")
    assert [key for key, one in about.by_id.items() if one.unclear] == ["1"]
    assert about.enrich(entries)[0].text == "plain 1. apart 1. gizmo. odd. kitchen"
    assert about.enrich(entries)[0].name == "thing0"


def test_an_unclear_name_is_described_with_the_owners_category_and_a_clear_one_is_not():
    seen = []

    def complete(system, prompt, shape):
        if system == ClarityChecker.SYSTEM:
            return json.dumps({"unclear": [1]})
        seen.append(prompt)
        raise RefusalError("no")

    seal, hammer = (
        Entry(name, name, name, (name,), category="Hardware > Plumbing")
        for name in ("Seal", "Hammer")
    )
    about = Describer(complete, embed=embed).describe([seal, hammer], Described(LEVELS, {}))
    assert about.by_id["Seal"].unclear
    assert not about.by_id["Hammer"].unclear
    things = {line for prompt in seen for line in prompt.splitlines()}
    assert "1. Seal: Seal. Listed under Hardware > Plumbing" in things
    assert "2. Hammer" in things


def test_a_listed_value_with_odd_spaces_is_still_known():
    levels = (Level("Area", "Where?", ("Home  Goods ", "Pets"), closed=True),)

    def complete(system, prompt, shape):
        if system != Describer.DESCRIBE:
            raise RefusalError("no")
        return json.dumps({"things": [{"thing": 1, "levels": ["Home  Goods "], "also": []}]})

    assert Describer(complete).describe([entry("mop")], Described(levels, {})).by_id[
        "mop"
    ].levels == ("Home Goods",)


def test_refreshing_never_keeps_an_outdated_contrast():
    said = "old"

    def complete(system, prompt, shape):
        if system != Describer.APART:
            raise RefusalError("no")
        return json.dumps({"things": [{"thing": n, "text": said} for n in (1, 2)]})

    maker, both = Describer(complete, embed=embed), [entry("mop"), entry("broom")]
    described = maker.describe(
        both, Described((Level("Area", "Where?", ("home",), closed=True),), {})
    )
    said = "new"
    again = maker.refresh(described, both, {"mop": both[1:], "broom": both[:1]})
    assert "old" not in again.by_id["mop"].sentences


def test_a_catalog_without_levels_is_not_planned_again():
    asked = []

    def complete(system, prompt, shape):
        asked.append(system)
        raise RefusalError("no")

    Describer(complete).describe([entry("mop")], Described((), {}))
    assert Describer.GUIDE not in asked
