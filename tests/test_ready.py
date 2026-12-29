"""Building the menus that are scored, and commands that must not spend anything unasked."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tekmor.items import Entry
from tekmor_bench import ready, review, write_unfamiliar
from tekmor_bench.catalogs import Catalog
from toys import Counting, books, embedder


@pytest.fixture
def workshop(monkeypatch, tmp_path):
    """A catalog and pretend models, so that the command can run without spending anything."""
    model = Counting()
    entries = tuple(Entry(b["id"], b["text"], b["text"], (b["id"],)) for b in books())
    monkeypatch.setattr(ready, "LOADERS", {"toy": lambda: Catalog("toy", entries, None)})
    monkeypatch.setattr(ready, "builders", lambda: (model, model))
    monkeypatch.setattr(ready, "menu_embedder", embedder)
    return SimpleNamespace(model=model, menus=str(tmp_path / "menus" / "{name}-{kind}.json"))


def test_the_command_builds_both_menus_and_never_overwrites_one_unasked(workshop, capsys):
    asked = ["toy", "--menus", workshop.menus]
    ready.main(asked)
    menus = [ready.saved_menu("toy", kind, embedder(), workshop.menus) for kind in ready.KINDS]
    saved = [
        json.loads(Path(workshop.menus.format(name="toy", kind=k)).read_text(encoding="utf-8"))
        for k in ready.KINDS
    ]
    assert [body["multiple_homes"] for body in saved] == [False, True]
    assert all(menu.health().items == 60 for menu in menus)
    paid = workshop.model.asked
    assert paid
    ready.main(asked)
    assert workshop.model.asked == paid
    assert "Leaving it alone" in capsys.readouterr().out
    ready.main([*asked, "--replace"])
    assert workshop.model.asked > paid


def test_two_menus_cannot_be_saved_in_one_file(workshop):
    with pytest.raises(SystemExit):
        ready.main(["toy", "--menus", workshop.menus.replace("-{kind}", "")])
    assert workshop.model.asked == 0


def test_a_missing_menu_names_the_command_that_builds_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match=r"`python -m tekmor_bench.ready census`"):
        ready.saved_menu("census", "plain", embedder())
    with pytest.raises(SystemExit, match=r"ready census --menus 'x-\{name\}-\{kind\}'"):
        ready.saved_menu("census", "plain", embedder(), "x-{name}-{kind}")


@pytest.mark.parametrize("module", [write_unfamiliar, review])
def test_asking_for_help_runs_nothing(module, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["command", "--help"])
    monkeypatch.setattr(write_unfamiliar, "project_guard", lambda: pytest.fail("Money at risk."))
    with pytest.raises(SystemExit) as stopped:
        module.main()
    assert stopped.value.code == 0
    assert list(tmp_path.iterdir()) == []
