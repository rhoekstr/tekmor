"""Words in names that mean something else in one catalog than a reader would think."""

import json

import tekmor
from tekmor.describe import Describer
from tekmor.errors import RefusalError
from tekmor.glossary import Glossary, explained
from tekmor.language import ENGLISH
from toys import embedder, entry

YARNS = [entry(str(n), f"Worsted {color} {n}") for n, color in enumerate(["red", "blue"] * 6)]
THICK = "How thick the yarn is."


def glossary(*answers):
    """Answers each reading with the words to list, each by the letters it is shown with."""
    prompts, waiting = [], list(answers)

    def complete(system, prompt, shape):
        assert system == Glossary.SYSTEM
        prompts.append(prompt)
        shown = [line.split(". ")[1].split(" (in ")[0] for line in prompt.splitlines()[1:]]
        rows = [{"thing": shown.index(w) + 1, "meaning": f" {THICK} "} for w in waiting.pop()]
        return json.dumps({"words": [*rows, {"thing": 99, "meaning": "stray"}]})

    return Glossary(complete, ENGLISH), prompts


def test_a_word_counts_when_every_reading_says_that_it_misleads():
    one, prompts = glossary(["Worsted"], ["Worsted", "red"], ["red", "Worsted"])
    assert list(one.words(YARNS).values()) == [THICK]
    assert len(prompts) == 3
    assert "Worsted (in 12 of 12 names): " in prompts[0]
    assert "(in 6 of 12 names)" in prompts[0]


def test_numbers_and_rare_words_are_not_asked_about():
    few = [entry(str(n), f"2007 {word}") for n, word in enumerate(["ant", "bee", "cow"] * 3)]
    assert Glossary(None, ENGLISH).words(few) == {}


def test_only_the_words_in_these_names_are_explained():
    words = dict.fromkeys(ENGLISH.counted("Worsted"), THICK) | {"lace": "Thin."}
    assert explained(words, ["Worsted red"], ENGLISH)[1:] == [f"- {THICK}", ""]
    assert explained(words, ["Red"], ENGLISH) == []


def test_every_question_about_a_thing_explains_its_words():
    asked = {}

    def complete(system, prompt, shape):
        asked[system] = prompt
        if system == Glossary.SYSTEM:
            return json.dumps({"words": [{"thing": 1, "meaning": THICK}]})
        if system == Describer.GUIDE:
            level = {"name": "Kind", "question": "What?", "closed": False, "values": []}
            return json.dumps({"levels": [level]})
        raise RefusalError("no")

    described = Describer(complete).describe(YARNS)
    told = {system for system, prompt in asked.items() if THICK in prompt}
    assert told == {Describer.DESCRIBE, Describer.PLAIN, Describer.NEARBY}
    asked.clear()
    more = Describer(complete).describe([entry("new", "Worsted green")], described)
    assert Glossary.SYSTEM not in asked
    assert THICK in asked[Describer.DESCRIBE]
    assert more.words == described.words


def test_the_words_are_saved_with_the_menu(tmp_path):
    items = [tekmor.Item(str(n), f"Worsted yarn {n}") for n in range(4)]
    path = tmp_path / "menu.json"
    tekmor.fit(items, embedder=embedder()).save(path)
    body = json.loads(path.read_text())
    body["described"] = {"levels": [], "words": {"worst": THICK}, "by_id": {}}
    path.write_text(json.dumps(body))
    tekmor.Menu.load(path, embedder=embedder()).save(path)
    assert json.loads(path.read_text())["described"]["words"] == {"worst": THICK}
