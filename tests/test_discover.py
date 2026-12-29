"""Things worth knowing about that were not asked for."""

import tekmor
from toys import embedder, novels


def test_beside_a_book_are_similar_ones_and_its_authors_others():
    library = tekmor.fit(novels(), embedder=embedder())
    groups = {group.title: [e.id for e in group.options] for group in library.beside("b7")}
    assert set(groups["Writer01, Ann"]) == {"b5", "b6", "b8", "b9"}
    assert all(int(key[1:]) % 3 == 1 for key in groups["Similar"])
    # One each from several other authors, not five by the closest one.
    writers = [int(key[1:]) // 5 for key in groups["Author"]]
    assert len(set(writers)) == len(writers) == 5
    assert 1 not in writers
    assert [group.title for group in library.beside("b0")] == ["Similar"]
