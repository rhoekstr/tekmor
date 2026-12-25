"""Nothing in the engine needs English: an app can replace its words, limits and labels."""

import json

import pytest

import tekmor
from tekmor.language import ENGLISH
from toys import Counting, books, embedder, goods

WELSH = tekmor.Language(
    "Welsh",
    words=tekmor.plain_words,
    note="Write everything in Welsh.",
    heading_words=3,
    joining=frozenset({"a"}),
    vague=frozenset({"arall"}),
    by="Yn ôl {}",
    similar="Tebyg",
    same_way="Yr un {}",
    similar_way="{} tebyg",
    everything="Popeth",
)


def test_plain_words_keep_accents_and_the_marks_of_other_scripts():
    assert tekmor.plain_words("El Jalapeño, ¡ya!") == ["el", "jalapeño", "ya"]
    assert tekmor.plain_words("हिन्दी में") == ["हिन्दी", "में"]


def test_an_app_can_split_words_its_own_way():
    pairs = tekmor.Language("Japanese", words=lambda t: [t[i : i + 2] for i in range(len(t) - 1)])
    items = [
        {"id": str(n), "text": text} for n, text in enumerate(["冷凍食品", "掃除用品", "果物"])
    ]
    menu = tekmor.fit(items, embedder=embedder(), language=pairs)
    assert menu.search("掃除", 1)[0].id == "1"
    assert menu.screen("掃除").matched
    assert not tekmor.fit(items, embedder=embedder()).screen("掃除").matched


def test_the_models_are_told_about_the_language_and_its_limits():
    told = []

    class Listening(Counting):
        def complete(self, system, user, schema=None):
            told.append(system)
            return super().complete(system, user, schema)

    tekmor.fit(books(), embedder=embedder(), llm=Listening(), language=WELSH)
    assert told
    assert all("Write everything in Welsh." in system for system in told)
    assert all("at most 3 words and 24 letters" in system for system in told)


def test_english_adds_nothing_to_what_the_models_are_told():
    assert ENGLISH.told("Do this.") == "Do this."


def test_rules_and_labels_are_those_of_the_language():
    assert WELSH.tidy("bara a chaws") == "bara & chaws"
    assert WELSH.heading_problem("un dau tri") == ""
    assert WELSH.heading_problem("bwyd arall") == "is vague"
    assert ENGLISH.heading_problem("one two three")
    menu = tekmor.fit(goods(), embedder=embedder(), language=WELSH)
    assert "Yn ôl Maker" in [option.label for option in menu.top.options]
    assert [c.title for c in menu.beside("i1")] == ["Tebyg", "Yr un Maker", "Maker tebyg"]
    assert menu.place("thing").menu.options[-1].label == "Popeth"


def test_headings_made_without_a_model_keep_accented_words():
    words = ["café crème", "jalapeño picante", "maçã doce"]
    items = [{"id": str(n), "text": f"{words[n % 3]} número{n}"} for n in range(60)]
    menu = tekmor.fit(items, embedder=embedder(), language=WELSH)
    assert {"Café", "Jalapeño", "Maçã"} & {
        word for c in menu.top.categories() for word in c.title.split()
    }


def test_a_saved_menu_remembers_its_language(tmp_path):
    path = tmp_path / "menu.json"
    tekmor.fit(goods(), embedder=embedder(), language=WELSH).save(path)
    assert json.loads(path.read_text())["language"] == "Welsh"
    with pytest.raises(tekmor.SavedMenuError, match="Welsh"):
        tekmor.Menu.load(path, embedder=embedder())
    menu = tekmor.Menu.load(path, embedder=embedder(), language=WELSH)
    assert "Yn ôl Maker" in [option.label for option in menu.top.options]


@pytest.mark.parametrize("wrong", [{"heading_words": 0}, {"by": "By"}, {"group": "{} of {}"}])
def test_a_language_that_cannot_work_is_refused(wrong):
    with pytest.raises(ValueError, match="need"):
        tekmor.Language("Odd", **wrong)
