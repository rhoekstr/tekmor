"""More homes for popular things that many people first look for somewhere else."""

import tekmor
from tekmor.visits import Visit
from toys import books, embedder


def standing(library, wanted):
    """Its homes in the main menu, without the branches for other ways of looking."""
    main = [option for option in library.top.options if not option.id.startswith("menu:by-")]
    return [e for option in main for e in option.entries() if e.id == wanted]


def test_a_retrain_gives_the_home_shows_it_and_keeps_it(tmp_path):
    library = tekmor.fit(books(), embedder=embedder())
    first, second = library.top.categories()[1:3]
    wanted = first.options[0].id
    assert not library.retrain().diff().learned
    for _ in range(30):
        library.record(Visit((second.id, first.id, wanted), wanted))
    draft = library.retrain()
    assert draft.diff().learned == ((wanted, (second.title,)),)
    assert len(standing(library, wanted)) == 1
    assert library.health().repeated == 0
    draft.accept()
    assert library.health().repeated == 1
    library.save(tmp_path / "m.json")
    again = tekmor.Menu.load(tmp_path / "m.json", embedder=embedder())
    assert len(standing(again, wanted)) == 2
    # People now find it there at once, which is no reason to take it away again.
    again.record(Visit((second.id, wanted), wanted))
    again.retrain().accept()
    assert len(standing(again, wanted)) == 2
