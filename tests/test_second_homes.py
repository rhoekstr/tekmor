"""Second homes that a model gives, where many people would also look."""

import json
from collections import Counter

import tekmor
from tekmor.describe import Describer
from tekmor.effort import EffortModel
from tekmor.errors import RefusalError
from tekmor.filing import ModelFiler
from tekmor.fit import Fitter
from tekmor.menu import Category, rule_breaks
from tekmor.titles import ExampleTitler
from toys import embed, embedder, entry


def kinds(size=120):
    return [tekmor.Item(str(n), f"kind{n % 6} thing{n}") for n in range(size)]


def homes(top):
    return Counter(entry.id for entry in top.entries())


def test_a_second_home_is_given_where_people_would_also_look():
    entries = [entry(str(n), f"thing{n}") for n in range(60)]

    def complete(system, prompt, shape):
        if system == ModelFiler.PLAN:
            rows = [{"title": t, "covers": ""} for t in ("Aa", "Bb", "Cc")]
            return json.dumps({"categories": rows})
        things = prompt.split("Things:\n")[1].splitlines()
        rows = []
        for n, line in enumerate(things, 1):
            number = int(line.split("thing")[1].split(" ")[0])
            place = number % 3 + 1
            if system == ModelFiler.ALSO:
                place = (number + 1) % 3 + 1 if number % 10 == 0 else 0
            rows.append({"thing": n, "category": place})
        return json.dumps({"filed": rows})

    top = Fitter(embed, ExampleTitler(), filer=ModelFiler(complete), multiple_homes=True).fit(
        entries
    )
    assert {key for key, count in homes(top).items() if count == 2} == {
        str(n) for n in range(0, 60, 10)
    }
    assert rule_breaks(top, entries, max_homes=2).total() == 0


def test_second_homes_come_only_from_a_model():
    # Menus are cheap to open here, so there are many, and closeness would repeat things.
    menu = tekmor.fit(kinds(), embedder=embedder(), effort=EffortModel(open_cost=1))
    assert any(isinstance(option, Category) for option in menu.top.options)
    assert set(homes(menu.top).values()) == {1}


class Model:
    """Describes things by the kind in their name, and gives everything a second home in the first
    category."""

    name = "made-up"

    def complete(self, system, prompt, schema=None):
        if system == Describer.GUIDE:
            level = {"name": "Kind", "question": "What?", "closed": False, "values": []}
            return json.dumps({"levels": [level]})
        if "headings" in (schema or {}).get("properties", {}):
            return json.dumps({"headings": []})
        if system not in (Describer.DESCRIBE, ModelFiler.ALSO):
            raise RefusalError("no")
        things = list(enumerate(prompt.split("Things:\n")[1].splitlines(), 1))
        if system == ModelFiler.ALSO:
            return json.dumps({"filed": [{"thing": n, "category": 1} for n, _ in things]})
        rows = [{"thing": n, "levels": [line.split()[1]], "also": []} for n, line in things]
        return json.dumps({"things": rows})


def test_a_menu_made_without_a_model_gets_second_homes_when_one_retrains_it(tmp_path):
    path = tmp_path / "menu.json"
    tekmor.fit(kinds(), embedder=embedder()).save(path)
    assert json.loads(path.read_text())["multiple_homes"] is True
    menu = tekmor.Menu.load(path, embedder=embedder(), llm=Model())
    assert max(homes(menu.retrain().top).values()) == 2
