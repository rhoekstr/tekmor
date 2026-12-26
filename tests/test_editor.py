"""The main headings are widened at the end, within the rules."""

import json

from tekmor.editor import Editor
from tekmor.errors import RefusalError
from tekmor.menu import ROOT, Category
from toys import entry


def shelf(key, title, *names):
    return Category(f"{ROOT}{key}", title, tuple(entry(name) for name in names))


TOP = Category(
    ROOT,
    "Top",
    (
        shelf(1, "Income", "wages", "tips", "pensions"),
        shelf(2, "Health", "doctors", "teeth", "eyes"),
        entry("loose"),
        shelf("other", "Other", "a", "b", "c"),
    ),
)


def edited(*titles):
    prompts = []

    def complete(system, prompt, shape):
        prompts.append(prompt)
        rows = [{"number": number, "title": title} for number, title in titles]
        return json.dumps({"headings": rows})

    top = Editor(complete).edit(TOP)
    assert [o.id for o in top.options] == [o.id for o in TOP.options]
    assert list(top.entries()) == list(TOP.entries())
    return [o.title for o in top.options if isinstance(o, Category)], prompts[0]


def test_a_heading_is_widened_and_the_rest_stay():
    titles, prompt = edited((1, "Income and Pensions."), (2, "Health"))
    assert titles == ["Income & Pensions", "Health", "Other"]
    assert "1. Income (3 things)" in prompt
    assert "Other" not in prompt


def test_a_heading_that_breaks_a_rule_or_is_taken_is_left_out():
    titles, _ = edited((1, "Everything About Your Income"), (2, "income"), (9, "Nowhere"))
    assert titles == ["Income", "Health", "Other"]
    assert edited((1, "Other"), (2, ""))[0] == ["Income", "Health", "Other"]


def test_without_an_answer_or_headings_nothing_changes():
    def refuse(*_):
        raise RefusalError("no")

    assert Editor(refuse).edit(TOP) == TOP
    flat = Category(ROOT, "Top", (entry("a"), entry("b")))
    assert Editor(refuse).edit(flat) == flat
