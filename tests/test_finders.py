"""The simulated people: how they walk through a menu, and what a walk costs."""

import pytest

from tekmor.errors import RefusalError, TooLongError
from tekmor.items import Entry
from tekmor.menu import Category
from tekmor_bench.finders import COST, MAX_MOVES, ModelFinder, find
from toys import entry

FRUIT = Category("fruit", "Fruit", (entry("apple"), entry("pear"), entry("fig")))
TOOLS = Category("tools", "Tools", (entry("saw"), entry("drill")))
TOP = Category("top", "Top", (FRUIT, TOOLS))


class Script:
    """Picks these labels, one after another. None is the way out."""

    def __init__(self, *labels):
        self.labels = list(labels)
        self.seen = []

    def choose(self, goal, options, way_out, path=()):
        self.seen.append({option.label for option in options})
        label = self.labels.pop(0)
        return next((o for o in options if o.label == label), None)


class First:
    """Always picks the first thing that is no menu, and a menu when there is nothing else."""

    def __init__(self):
        self.seen = []

    def choose(self, goal, options, way_out, path=()):
        self.seen.append({option.label for option in options})
        return next((o for o in options if isinstance(o, Entry)), options[0])


def walk(finder, answer="apple", top=TOP, **more):
    return find("g", frozenset({answer}), top, finder, seed="seed", **more)


def flat(labels):
    return Category("top", "Top", tuple(map(entry, labels)))


def test_a_straight_path_costs_two_openings_and_what_was_read():
    visit = walk(Script("Fruit", "apple"))
    assert visit.found
    assert visit.first_choice_right
    assert visit.effort == 2 * 18 + 2 + 3


def test_a_wrong_turn_costs_an_opening_its_options_and_a_step_back():
    visit = walk(Script("Tools", None, "Fruit", "apple"))
    assert visit.found
    assert not visit.first_choice_right
    assert visit.backs == 1
    assert visit.effort == 3 * 18 + 2 + 2 + 3 + 36


def test_a_wrong_item_costs_a_step_back_and_is_not_offered_again():
    visit = walk(Script("Fruit", "pear", "apple"))
    assert visit.found
    assert visit.effort == 2 * 18 + 5 + 36
    assert visit.moves == 4


def test_an_impatient_person_leaves_a_screen_after_two_wrong_items():
    finder = Script("a", "b", "Fruit", "apple")
    top = Category("top", "Top", (*map(entry, "abc"), FRUIT))
    assert walk(finder, top=top, patience=2).found
    assert finder.seen[2] == {"Fruit"}


def test_an_impatient_person_with_only_results_gives_up():
    visit = walk(First(), "none", flat("abcd"), patience=2)
    assert not visit.found
    assert visit.path.count("(wrong item, back)") == 2


def test_someone_who_can_type_other_words_stops_after_two_wrong_items_anywhere():
    finder = Script("Fruit", "pear", None, "Tools", "saw")
    visit = walk(finder, "none", patience=2, leave="Type other words")
    assert visit.wrong == ("pear", "saw")
    assert visit.spent == 3 * 18 + 2 + 3 + 2 + 3 * 36
    assert visit.effort == COST.giving_up(MAX_MOVES)


def test_items_that_were_tried_before_are_not_shown_again():
    finder = Script(None)
    walk(finder, "none", flat("abc"), known={"a"})
    assert finder.seen == [{"b", "c"}]


def test_the_way_out_is_named_and_an_open_menu_can_be_left():
    ways_out = []

    class Leaves(Script):
        def choose(self, goal, options, way_out, path=()):
            ways_out.append((way_out, tuple(path)))
            return super().choose(goal, options, way_out, path)

    walk(Leaves("Fruit", None, None), "none", leave="Type")
    assert ways_out == [("Type", ()), ("Go back", ("Fruit",)), ("Type", ())]


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        (("pear", "Fruit", "apple"), [{"pear", "Fruit"}, {"Fruit"}, {"apple", "fig"}]),
        (
            ("Fruit", "pear", None, None),
            [{"pear", "Fruit"}, {"apple", "pear", "fig"}, {"apple", "fig"}],
        ),
    ],
    ids=["then under a heading", "then on the screen they go back to"],
)
def test_a_wrong_item_is_offered_nowhere_again(steps, expected):
    """It can stand on the screen and in a menu, or have two homes."""
    screen = Category("screen", "Screen", (entry("pear"), FRUIT))
    finder = Script(*steps)
    walk(finder, top=screen)
    assert finder.seen == expected


def test_a_goal_nobody_reaches_costs_all_fifteen_moves():
    visit = walk(Script("Tools", None, None))
    assert not visit.found
    assert visit.effort == COST.giving_up(MAX_MOVES) == 15 * (18 + 12)


def test_no_finder_can_go_past_the_move_limit():
    visit = walk(First(), "missing", flat(map(str, range(40))))
    assert MAX_MOVES <= visit.moves <= MAX_MOVES + 1


class Fake:
    name = "fake"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def complete(self, system, user, schema=None):
        self.prompts.append(user)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply(user) if callable(self.reply) else self.reply


@pytest.mark.parametrize(
    ("reply", "picked"), [("2", "b"), ("2.", "b"), ("0", None), ("9", None), ("no idea", None)]
)
def test_only_numbers_that_were_offered_count(reply, picked):
    choice = ModelFinder(Fake(reply)).choose("g", [entry("a"), entry("b")], "Go back")
    assert (choice.id if choice else None) == picked


@pytest.mark.parametrize("error", [RefusalError("no"), TooLongError("cut off")])
def test_a_goal_without_a_usable_answer_is_remembered_so_it_can_be_dropped(error):
    finder = ModelFinder(Fake(error))
    assert finder.choose("bolt cutters", [entry("a")], "") is None
    assert finder.refused == {"bolt cutters"}


def test_long_menus_are_read_in_chunks():
    options = [entry(f"item {i}") for i in range(150)]

    def reply(prompt):
        lines = [line for line in prompt.splitlines() if line.endswith(". item 130")]
        return lines[0].split(".")[0] if lines else "0"

    model = Fake(reply)
    assert ModelFinder(model).choose("g", options, "").id == "item 130"
    assert len(model.prompts) == 4
