"""Finding things by the words in them, and what a start screen shows for a search."""

import numpy as np
import pytest

import tekmor
from tekmor.menu import Category
from tekmor.stem import stem
from tekmor.wordsearch import WordIndex, english_words
from toys import embedder


@pytest.mark.parametrize(
    ("word", "root"),
    [("ponies", "poni"), ("renting", "rent"), ("hopping", "hop"), ("filing", "file"),
     ("relational", "relat"), ("adoption", "adopt"), ("sky", "sky"), ("caña", "caña")],
)  # fmt: skip
def test_stems(word, root):
    assert stem(word) == root


def test_words_are_cut_to_stems_and_common_ones_left_out():
    assert english_words("The renter's homes, and U.S. rent") == ["renter", "home", "u.s", "rent"]


def test_word_search_follows_the_formula():
    index = WordIndex(["red mop", "red red pan pan pan", "blue shelf"])
    found = index.scores("mop")
    # One of three texts has the word: ln(1 + 2.5 / 1.5) * 1 / (1 + 1.2 * (0.25 + 0.75 * 2 / 3)).
    assert found[0] == pytest.approx(np.log(1 + 2.5 / 1.5) / (1 + 1.2 * 0.75))
    assert found[1] == found[2] == 0
    assert not index.scores("zebra").any()
    assert WordIndex([]).scores("mop").shape == (0,)


def test_an_exact_word_is_found_even_when_the_embedding_misses_it():
    def blind(texts):
        rows = np.ones((len(texts), 4), dtype=np.float32) / 2
        return rows

    rows = [{"id": str(n), "text": f"thing{n} gadget"} for n in range(40)]
    menu = tekmor.fit(rows, embedder=tekmor.RememberingEmbedder("blind", blind))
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
