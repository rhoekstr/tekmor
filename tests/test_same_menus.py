"""Every part of a build at once: the same catalog and replies must keep giving the same menu.

``same_menus.json`` holds what came out before. When a change is meant to change menus, look at some,
then write the file again with ``python tests/test_same_menus.py``.
"""

import hashlib
import json
from pathlib import Path

import pytest

import tekmor
from pretend import Pretend, exact, odds_and_ends
from tekmor_bench.rules import rule_breaks

KEPT = Path(__file__).with_name("same_menus.json")
BUILDS = {
    "one home": (90, True, False),
    "more homes": (90, True, True),
    "large": (400, True, True),
    "no model": (400, False, False),
}


def rounded(value):
    """Without the last digits, which differ between machines."""
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, dict):
        return {key: rounded(inside) for key, inside in value.items()}
    return [rounded(inside) for inside in value] if isinstance(value, list | tuple) else value


def digest(value):
    return hashlib.sha256(json.dumps(rounded(value)).encode()).hexdigest()[:16]


def built(count, model, repeats, folder):
    """What a menu holds and answers after each thing an app can do to it."""
    items = odds_and_ends(count, seed=count)
    late, first = items[-5:], items[:-5]
    settings = {"llm": Pretend()} if model else {}
    menu = tekmor.fit(
        first, embedder=tekmor.OwnEmbedder("exact", exact), multiple_homes=repeats, **settings
    )
    found = {}

    def look(step):
        menu.save(folder / "m.json")
        found[step] = digest(json.loads((folder / "m.json").read_text(encoding="utf-8")))
        screens = [menu.screen(item.text[:12]) for item in items[::9]]
        found[f"{step}, screens"] = digest([[o.id for o in s.options] for s in screens])
        starts = [menu.place(item.text[:12], seconds=None) for item in items[::30]]
        found[f"{step}, starts"] = digest([[o.id for o in s.menu.options] for s in starts])
        beside = [menu.beside(item.id) for item in first[::30] if item.id != "i0"]
        found[f"{step}, beside"] = digest([[c.label for c in row] for row in beside])

    look("fit")
    category = menu.top.categories()[2]
    for n in range(60):
        menu.record(tekmor.Visit((category.id,), first[n % 4].id, first[n % 4].text))
    menu.add(late)
    menu.remove(["i0"])
    look("changed")
    menu.retrain(refresh_lookalikes=model, show_searches=model).accept()
    look("retrained")
    assert not rule_breaks(menu.top, menu.top.distinct(), max_homes=99).small_categories
    return found


@pytest.mark.parametrize("name", BUILDS)
def test_the_same_menus_come_out(name, tmp_path):
    assert built(*BUILDS[name], tmp_path) == json.loads(KEPT.read_text(encoding="utf-8"))[name]


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        made = {name: built(*settings, Path(folder)) for name, settings in BUILDS.items()}
    KEPT.write_text(json.dumps(made, indent=1) + "\n")
