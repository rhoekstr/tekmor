"""What people do teaches which other ways of looking matter."""

import json

import pytest

import tekmor
from tekmor.evidence import Evidence
from tekmor.items import Item
from tekmor.visits import Visit
from tekmor.wayfinder import WayFinder, evidence_of
from toys import Counting, embedder, goods, shelved


def judge(makers):
    """A model that says how many of 100 people look by maker."""
    ways = [(1, 100 - makers, "Kind"), (2, makers, "Maker")]
    rows = [{"way": n, "people": p, "title": t, "by_name": t == "Maker"} for n, p, t in ways]
    return lambda *_: json.dumps({"ways": rows})


def learn(makers, *visits):
    """The share of people who look by maker, or 0 when there is no such way any more."""
    items = goods()
    seen = [visit for group in visits for visit in group]
    evidence = evidence_of(seen, shelved(items), items, None)
    ways = WayFinder(judge(makers)).find(shelved(items), items, None, (), evidence)
    return sum(way.share for way in ways)


def typed(words, found, count):
    return [Visit((), found, words)] * count


def test_people_who_type_a_makers_name_teach_that_makers_matter():
    """The model saw no point in makers. The people using the catalog do."""
    assert learn(0) == 0
    assert learn(0, typed("ames", "i0", 3)) == 0, "three people prove nothing"
    taught = learn(0, typed("ames", "i0", 40), typed("thing", "i1", 60))
    assert taught == pytest.approx(40 / 150)


def test_a_way_nobody_uses_fades():
    assert learn(30) == pytest.approx(0.3)
    assert learn(30, typed("thing", "i1", 200)) == 0


def test_opening_a_heading_of_another_way_counts_too():
    opened = [Visit(("menu:by-field:maker/Ames", "i0"), "i0")] * 50
    assert learn(10, opened) == pytest.approx((5 + 50) / 100)


def test_words_from_the_name_or_kind_say_nothing_about_another_way():
    items = [Item(f"i{n}", f"Ames pan {n}", fields={"maker": "Ames"}) for n in range(4)]
    evidence = evidence_of(typed("ames pan", "i1", 100), shelved(items), items, None)
    assert evidence.settle("field:maker", 0.0, 50) == 0.0


def test_a_field_whose_name_begins_like_another_is_told_apart():
    branches = {way: f"menu:by-{way}" for way in ("field:price", "field:price.range")}
    visits = [Visit(("menu:by-field:price.range/Low", "i0"), "i0")] * 50
    evidence = Evidence(visits, {}, {}, branches, {"i0": "i0"})
    assert evidence.settle("field:price", 0, 50) == 0
    assert evidence.settle("field:price.range", 0, 50) == 0.5


def test_a_retrain_without_news_never_counts_a_visit_twice(tmp_path):
    library = tekmor.fit(goods(), embedder=embedder())
    for _ in range(40):
        library.record(Visit((), "i1", "thing"))
    shares = []
    for _ in range(3):
        library.retrain().accept()
        library.save(tmp_path / "m.json")
        library = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
        shares.append([way.share for way in library._state.ways])
    assert shares == [[pytest.approx(0.25 * 50 / 90)]] * 3


def test_what_people_typed_reaches_the_model_only_when_asked():
    class Model(Counting):
        def complete(self, system, user, schema=None):
            prompts.append(user)
            return super().complete(system, user, schema)

    prompts = []
    model = Model()
    library = tekmor.fit(goods(), llm=model, embedder=embedder())
    library.record(Visit((), "i3", "secret words"))
    library.retrain()
    assert not any("secret words" in prompt for prompt in prompts)
    library.retrain(show_searches=True)
    assert any("secret words -> thing 3" in prompt for prompt in prompts)
