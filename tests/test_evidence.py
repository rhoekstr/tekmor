"""What people do teaches which other ways of looking matter."""

import json

import pytest

import tekmor
from tekmor.visits import Visit
from toys import Counting, embedder, goods


def test_a_retrain_without_news_never_counts_a_visit_twice(tmp_path):
    library = tekmor.fit(goods(), embedder=embedder())
    for _ in range(40):
        library.record(Visit((), "i1", "thing"))
    shares = []
    for _ in range(3):
        library.retrain().accept()
        library.save(tmp_path / "m.json")
        library = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
        saved = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
        shares.append([way["share"] for way in saved["ways"]])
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
