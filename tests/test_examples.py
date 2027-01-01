"""The programs in examples/ and the code in the documents must run."""

import re
import runpy
import shutil
import sys
from pathlib import Path

import pytest

import tekmor

HERE = Path(__file__).parents[1]
OUTSIDE = ("ClaudeModel", "ServerModel", "lab.catalog(", "import requests")
"""Code with any of these needs a model, a server or a download."""
PROMISED = {
    "quickstart": "They open",
    "shop": "Painting: Paint roller, Masking tape",
    "changing_catalog": "1 gone, 1 changed, 1 new",
    "check_a_menu": "70 of 70 items are in the menu",
    "written_by_an_agent": "0 pages need another heading, 0 lists are long",
    "search_and_recommender": "Our search adds ['Hammer drill']",
}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """The small model has to be downloaded, so here everything goes by words."""
    monkeypatch.setattr("tekmor.api.small_embedder", tekmor.words_embedder)
    monkeypatch.syspath_prepend(str(HERE / "examples"))
    monkeypatch.chdir(tmp_path)
    products = (
        "sku,name,description,department,price\na1,Spirit level,Is a picture straight?,Tools,15\n"
    )
    Path("products.csv").write_text(products, encoding="utf-8")  # the guide reads both of these
    shutil.copy(HERE / "examples" / "library_pages.json", tmp_path)


def test_every_example_is_here():
    assert {path.stem for path in (HERE / "examples").glob("*.py")} == set(PROMISED)


@pytest.mark.parametrize("name", PROMISED)
def test_an_example_does_what_it_says(name, capsys):
    runpy.run_path(str(HERE / "examples" / f"{name}.py"), run_name="__main__")
    assert PROMISED[name] in capsys.readouterr().out


@pytest.mark.parametrize("name", ["README.md", "docs/GUIDE.md"])
def test_the_code_in_the_documents_runs(name):
    text, known = (HERE / name).read_text(encoding="utf-8"), {}
    blocks = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    ran = [block for block in blocks if not any(word in block for word in OUTSIDE)]
    for block in ran:
        exec(compile(block, name, "exec"), known)
    assert len(ran) > 1
    sys.modules.pop("quickstart", None)


def test_a_shop_without_a_match_says_so():
    menu = runpy.run_path(str(HERE / "examples" / "shop.py"))["menu"]
    assert menu.screen("hang a picture").matched
    assert not menu.screen("dog food").matched
    # One shared word is enough to match: this shop sells no paint for faces.
    assert menu.screen("face paint").matched


def test_similar_things_share_a_word_that_says_something():
    """Without a model for meaning, "in" and "a" must not make tulips similar to paint."""
    menu = runpy.run_path(str(HERE / "examples" / "shop.py"))["menu"]
    similar = menu.beside("sku-107")[0]
    assert similar.title == "Similar"
    assert similar.options[0].id == "sku-108"
    assert "sku-111" not in {entry.id for entry in similar.options}


@pytest.mark.parametrize(
    ("row", "says"),
    [
        ({"id": "a", "text": "Hammer", "price": 18}, "has 'price', .*your own data.*'fields'"),
        ({"id": "a", "name": "Hammer"}, "has no text"),
        ({"id": 7, "text": "Hammer"}, "id must be text, not 7"),
        (
            {"id": "a", "text": "Hammer", "fields": {"price": 18}},
            "field 'price' must be text, not 18",
        ),
        ("Hammer", "must be a dictionary"),
    ],
)
def test_a_wrong_item_says_what_to_do(row, says):
    with pytest.raises(tekmor.CatalogError, match=says):
        tekmor.fit([row])
