"""Finding things by the words in them, and what a start screen shows for a search."""

import numpy as np

import tekmor
from tekmor.menu import Category
from toys import embedder


def test_an_exact_word_is_found_even_when_the_embedding_misses_it():
    def blind(texts):
        rows = np.ones((len(texts), 4), dtype=np.float32) / 2
        return rows

    rows = [{"id": str(n), "text": f"thing{n} gadget"} for n in range(40)]
    menu = tekmor.fit(rows, embedder=tekmor.OwnEmbedder("blind", blind))
    assert menu.search("thing33")[0].id == "33"
    assert "33" in {o.id for o in menu.place("thing33").menu.options}


def test_the_start_screen_is_short_when_it_is_sure_and_longer_when_it_is_not():
    rows = [{"id": str(n), "text": f"gadget thing{n} kind{n % 5}"} for n in range(120)]
    menu = tekmor.fit(rows, embedder=embedder())
    sure = menu.place("thing33 thing33 thing33").menu.options
    unsure = menu.place("gadget").menu.options
    assert len(sure) < len(unsure) <= 20
    assert len(sure) >= 6
    assert "33" in {option.id for option in sure}


def test_a_search_that_matches_nothing_shows_the_main_headings_and_no_suggestions():
    rows = [{"id": str(n), "text": f"gadget thing{n} kind{n % 5}"} for n in range(120)]
    menu = tekmor.fit(rows, embedder=embedder())
    lost = menu.place("bulgur")
    covered = {e.id for o in lost.menu.options[:-1] if isinstance(o, Category) for e in o.entries()}
    assert len(covered) > 0.8 * len(rows)
    assert lost.related == ()
    found = menu.place("thing33 kind3")
    assert "33" in {option.id for option in found.menu.options}
