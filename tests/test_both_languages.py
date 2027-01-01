"""Python and JavaScript must give the same menus for the same catalog and replies.

``js/test/both.json`` holds a small catalog, the replies of a pretend model, and what came out here,
and ``python.tekmor.json`` is a menu saved here. ``js/test/both.test.js`` does the same steps in
JavaScript. When a change is meant to change menus, write both files again with
``python tests/test_both_languages.py``.
"""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import tekmor
from pretend import Pretend, odds_and_ends

KEPT = Path(__file__).parents[1] / "js" / "test" / "both.json"
SAVED = KEPT.with_name("python.tekmor.json")


class Noted(Pretend):
    """Keeps every reply under a key that JavaScript can make too."""

    def __init__(self):
        self.replies = {}

    def complete(self, system, user, schema=None):
        key = hashlib.sha256(f"{system}\0{user}".encode()).hexdigest()[:16]
        try:
            self.replies[key] = {"reply": super().complete(system, user, schema)}
        except tekmor.ModelError as error:
            self.replies[key] = {"error": type(error).__name__}
            raise
        return self.replies[key]["reply"]


def outline(option):
    """An item by its ID, and a heading as its ID, its label and what is under it."""
    if isinstance(option, tekmor.Entry):
        return option.id
    return [option.id, option.label, [outline(inside) for inside in option.options]]


def as_javascript(item):
    row = asdict(item)
    lead = row.pop("variant_of")
    return row | ({"variantOf": lead} if lead else {})


def slipped(text):
    """The text with a letter missing from its longest word."""
    word = max(text.split(), key=len)
    return text.replace(word, word[:3] + word[4:], 1)


def while_typing(menu, items):
    """What half a word finds, with its type and what sets it apart."""
    layout, answers = tekmor.Layout(results=8, close=0, group_from=5), []
    halves = [item.text[: 2 + n % 9] for n, item in enumerate(items[::5])]
    for text in halves + [slipped(item.text) for item in items[::6]]:
        screen = menu.screen(text, layout, typing=True)
        groups = [[group.title, [entry.id for entry in group.entries]] for group in screen.groups]
        found = [[e.id, e.type, e.detail] for e in menu.search(text, limit=6, typing=True)]
        answers.append([text, found, groups, list(screen.guesses), screen.matched])
        answers[-1].append(dict(screen.corrected))
    return answers


def made(folder):
    items = odds_and_ends(60, seed=7)
    first, late = items[:55], items[55:]
    model = Noted()
    menu = tekmor.fit(first, embedder=tekmor.words_embedder(), llm=model)
    found = {}

    def look(step):
        texts = [item.text[:12] for item in items[::7]]
        found[step] = {
            "top": outline(menu.top),
            "screens": [[option.id for option in menu.screen(text).options] for text in texts],
            "starts": [
                [option.id for option in menu.place(text, seconds=None).menu.options]
                for text in texts
            ],
            "searches": [[entry.id for entry in menu.search(text, limit=8)] for text in texts],
            "beside": [[one.label for one in menu.beside(item.id)] for item in first[1:55:9]],
            "liked": [entry.id for entry in menu.search("red", limit=5, likes=["i9", "i3"])],
        }

    look("fit")
    menu.save(folder / "menu.json")
    saved = (folder / "menu.json").read_text(encoding="utf-8")
    found["typing"] = while_typing(
        tekmor.Menu.load(folder / "menu.json", type_field="maker"), items
    )
    category = menu.top.categories()[2]
    for n in range(30):
        menu.record(tekmor.Visit((category.id,), first[1 + n % 4].id, first[1 + n % 4].text))
    menu.add(late)
    menu.remove(["i0"])
    look("changed")
    menu.retrain(refresh_lookalikes=True, show_searches=True).accept()
    look("retrained")
    rows = [as_javascript(item) for item in items]
    return {"items": rows, "replies": dict(sorted(model.replies.items())), "found": found}, saved


def test_the_files_that_javascript_goes_by_are_right(tmp_path):
    steps, _ = made(tmp_path)
    assert json.loads(json.dumps(steps)) == json.loads(KEPT.read_text(encoding="utf-8"))
    menu = tekmor.Menu.load(SAVED)
    assert outline(menu.top) == steps["found"]["fit"]["top"]


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        steps, saved = made(Path(folder))
    KEPT.write_text(json.dumps(steps, indent=1) + "\n")
    SAVED.write_text(saved, encoding="utf-8")
