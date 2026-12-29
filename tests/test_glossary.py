"""Words in names that mean something else in one catalog than a reader would think."""

import json

import tekmor
from toys import embedder

THICK = "How thick the yarn is."


def test_the_words_are_saved_with_the_menu(tmp_path):
    items = [tekmor.Item(str(n), f"Worsted yarn {n}") for n in range(4)]
    path = tmp_path / "menu.json"
    tekmor.fit(items, embedder=embedder()).save(path)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["described"] = {"levels": [], "words": {"worst": THICK}, "by_id": {}}
    path.write_text(json.dumps(body))
    tekmor.Menu.load(path, embedder=embedder()).save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["described"]["words"] == {"worst": THICK}
