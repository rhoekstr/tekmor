"""Things worth knowing about that were not asked for."""

import json

import tekmor
from tekmor.describe import Describer
from tekmor.discover import Discoverer
from toys import Counting, books, embed, embedder, entry, novels


def test_beside_a_book_are_similar_ones_and_its_authors_others():
    library = tekmor.fit(novels(), embedder=embedder())
    groups = {group.title: [e.id for e in group.options] for group in library.beside("b7")}
    assert set(groups["Same Author"]) == {"b5", "b6", "b8", "b9"}
    assert all(int(key[1:]) % 3 == 1 for key in groups["Similar"])
    # One each from several other authors, not five by the closest one.
    writers = [int(key[1:]) // 5 for key in groups["Similar Author"]]
    assert len(set(writers)) == len(writers) == 5
    assert 1 not in writers
    assert [group.title for group in library.beside("b0")] == ["Similar"]


def test_discovery_shows_what_serves_the_need_once_and_not_what_is_shown():
    entries = [
        entry("gini", "inequality index"),
        entry("gini2", "inequality index"),
        entry("poor", "poverty count"),
        entry("bus", "bus ride"),
    ]
    nearby = {"gini": ["poverty"], "gini2": ["poverty"], "poor": ["poverty"], "bus": ["traffic"]}
    found = Discoverer(entries, nearby, embed).related("poverty", {"poor"})
    assert [e.id for e in found] == ["gini"]
    assert Discoverer(entries, {}, embed).related("poverty", set()) == ()


def test_a_blank_first_layer_does_not_hide_related_things():
    class Needs(Counting):
        def complete(self, system, user, schema=None):
            if system != Describer.NEARBY:
                return super().complete(system, user, schema)
            count = len(user.split("Things:\n")[1].splitlines())
            rows = [{"thing": n, "searches": ["sleepy whales"]} for n in range(1, count + 1)]
            return json.dumps({"things": rows})

    library = tekmor.fit(books(), llm=Needs(), embedder=embedder())
    assert library.place({"now": "whales"}).related
    assert library.place({"now": " ", "typed": "whales"}).related
