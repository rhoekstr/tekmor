"""More homes, where people who see only the headings open another list first."""

import json
import re
from collections import Counter

import tekmor
from tekmor.crowd import Crowd
from tekmor.describe import Describer
from tekmor.described import Described, Description
from tekmor.effort import EffortModel, MenuSizer
from tekmor.errors import RefusalError
from tekmor.homes import MoreHomes
from tekmor.menu import ROOT, Category, rule_breaks
from toys import embedder, entry


def category(key, title, *options):
    return Category(f"{ROOT}{key}", title, options)


def things(name, count=3):
    return [entry(f"{name}{n}") for n in range(count)]


TOP = Category(
    ROOT,
    "Top",
    (
        category(1, "Tools", *things("hammer")),
        category(
            2,
            "Living",
            category("2.1", "Clothes", *things("scarf")),
            category("2.2", "Food", *things("apple")),
            category("2.3", "Pets", *things("leash")),
        ),
        category("other", "Other", *things("kite")),
    ),
)


class Adviser:
    """Stands in for the filer and the checker. ``second`` names the heading a thing is wanted under
    too, and ``wrong`` holds what a heading would not cover."""

    def __init__(self, second=(), wrong=()):
        self.second, self.wrong, self.asked = dict(second), set(wrong), []

    def also(self, titles, entries, home, above=()):
        self.asked += [e.id for e in entries]
        wanted = {e.id: self.second.get(e.id) for e in entries}
        return {
            key: titles.index(title)
            for key, title in wanted.items()
            if title in titles and titles.index(title) != home[key]
        }

    def misfits(self, titles, members, above=()):
        return {(n, e.id) for n, group in enumerate(members) for e in group if e.id in self.wrong}


class Opinion:
    """Stands in for the crowd, with the share of people who look for each thing in each list."""

    def __init__(self, **shares):
        self.given = shares

    def shares(self, top):
        ids = {one.title: one.id for one in top.categories()}
        return {key: {ids[t]: n for t, n in at.items()} for key, at in self.given.items()}


def readers(adviser=None, crowd=None, **said):
    """Gives each named thing its sentences. A sentence is the headings its reader opens."""
    prompts = []
    adviser = adviser or Adviser()

    def complete(system, prompt, shape):
        assert system == MoreHomes.SYSTEM
        prompts.append(prompt)
        menu, wants = prompt.split("People want:\n")
        number = {title: int(n) for n, title in re.findall(r"^(\d+)\. (.+)$", menu, re.M)}
        rows = []
        for line in wants.splitlines():
            person, path = line.split(". ")
            opened = [number[title] for title in path.split(" then ") if title in number]
            rows.append({"person": int(person), "heading": opened[0] if opened else 0})
        return json.dumps({"people": rows})

    about = {key: Description((), sentences=tuple(told)) for key, told in said.items()}
    sizer = MenuSizer(EffortModel())
    more = MoreHomes(complete, adviser, adviser, crowd or Opinion(), sizer)
    return more.add(TOP, Described((), about)), prompts


def homes(top):
    found = {}
    for one in top.categories():
        for option in one.options:
            if not isinstance(option, Category):
                found.setdefault(option.id, []).append(one.title)
    return found


def test_a_thing_is_repeated_where_its_reader_looked():
    top, _ = readers(hammer0=["Living then Food"], hammer1=["Tools"], apple0=["Tools"])
    assert {key: at for key, at in homes(top).items() if len(at) > 1} == {
        "hammer0": ["Tools", "Food"],
        "apple0": ["Tools", "Food"],
    }
    assert not rule_breaks(top, TOP.distinct(), max_homes=2).total()


def test_the_first_reader_who_goes_astray_counts():
    top, _ = readers(hammer0=["Living then Food", "Living then Pets"])
    assert homes(top)["hammer0"] == ["Tools", "Food"]


def test_the_second_reader_counts_when_the_first_was_right():
    top, _ = readers(hammer0=["Tools", "Living then Pets"], hammer1=["", "Living then Food"])
    assert homes(top)["hammer0"] == ["Tools", "Pets"]
    assert homes(top)["hammer1"] == ["Tools", "Food"]


def test_readers_see_no_other_and_no_names():
    top, prompts = readers(hammer0=["Other"], scarf0=["Living then Clothes"])
    assert homes(top) == homes(TOP)
    assert not any("Other" in prompt.split("People want:")[0] for prompt in prompts)
    assert not any("hammer0" in prompt or "scarf0" in prompt for prompt in prompts)
    assert any(prompt.startswith("Path above this menu: Living") for prompt in prompts)


def test_a_menu_without_headings_or_sentences_stays_as_it_is():
    flat = Category(ROOT, "Top", tuple(things("hammer")))
    about = Described((), {"hammer0": Description((), sentences=("Tools",))})
    assert MoreHomes(None, Adviser(), Adviser(), Opinion(), None).add(flat, about) == flat
    assert readers()[0] == TOP


def test_the_filer_is_asked_only_where_no_reader_went_astray():
    adviser = Adviser({"hammer0": "Living", "hammer1": "Living", "scarf0": "Tools"})
    top, _ = readers(
        adviser,
        hammer0=["Living then Food"],
        hammer1=["Tools", "Tools"],
        scarf0=["Living then Clothes"],
    )
    assert homes(top)["hammer0"] == ["Tools", "Food"]
    assert "hammer0" not in adviser.asked
    assert homes(top)["scarf0"] == ["Tools", "Clothes"]
    # Its reader opened nothing below "Living", so there is no list to put it in.
    assert homes(top)["hammer1"] == ["Tools"]


def test_the_filer_gives_second_homes_deeper_down_too_and_the_checker_can_refuse():
    adviser = Adviser({"scarf0": "Pets", "scarf1": "Food"}, wrong=["scarf1"])
    top, _ = readers(adviser, scarf0=["Living then Clothes"], scarf1=["Living then Clothes"])
    assert homes(top)["scarf0"] == ["Clothes", "Pets"]
    assert homes(top)["scarf1"] == ["Clothes"]
    assert not rule_breaks(top, TOP.distinct(), max_homes=2).total()


def test_a_thing_stands_in_every_list_where_that_pays():
    crowd = Opinion(hammer0={"Tools": 0.4, "Clothes": 0.3, "Food": 0.29, "Pets": 0.01})
    top, _ = readers(crowd=crowd)
    assert homes(top)["hammer0"] == ["Tools", "Clothes", "Food"]
    top, _ = readers(crowd=crowd, hammer0=["Tools", "Living then Pets"])
    assert homes(top)["hammer0"] == ["Tools", "Clothes", "Food", "Pets"]


def test_the_crowd_counts_for_half_so_it_must_be_twice_as_sure():
    # In a list of three, a home pays from about one person in fifty.
    assert homes(readers(crowd=Opinion(hammer0={"Food": 0.05}))[0])["hammer0"] == ["Tools", "Food"]
    assert homes(readers(crowd=Opinion(hammer0={"Food": 0.03}))[0])["hammer0"] == ["Tools"]


def test_a_longer_list_takes_more_people_to_pay():
    sizer = MenuSizer(EffortModel())
    assert sizer.pays(0.1, 10)
    assert not sizer.pays(0.1, 60)
    assert sizer.pays(0.5, 60)
    slow = MenuSizer(EffortModel(read_cost=10))
    assert not slow.pays(0.1, 40)


def asked_crowd(answer, top=TOP):
    prompts = []

    def complete(system, prompt, shape):
        prompts.append(prompt)
        things = prompt.split("Things:\n")[1].splitlines()
        return json.dumps(
            {"things": [{"thing": n + 1, "lists": answer} for n in range(len(things))]}
        )

    return Crowd(complete).shares(top), prompts


def test_the_crowd_sees_every_list_but_other_and_its_answers_become_shares():
    answer = [{"list": 1, "people": 6}, {"list": 3, "people": 2}, {"list": 9, "people": 5}]
    shares, prompts = asked_crowd(answer)
    assert shares["apple0"] == {f"{ROOT}1": 0.75, f"{ROOT}2.2": 0.25}
    assert "3. Living > Food" in prompts[0]
    assert "Other" not in prompts[0]
    assert re.search(r"apple0.* \[is in 3\]", prompts[0])
    assert "kite0" not in shares


def test_a_crowd_that_names_no_list_is_left_out_and_one_list_needs_no_crowd():
    assert asked_crowd([{"list": 0, "people": 10}, {"list": 2, "people": 0}])[0] == {}
    assert asked_crowd([], Category(ROOT, "Top", TOP.options[:1])) == ({}, [])


def kinds(size=120):
    return [tekmor.Item(str(n), f"kind{n % 6} thing{n}") for n in range(size)]


def test_second_homes_come_only_from_a_model():
    # Menus are cheap to open here, so there are many, and closeness would repeat things.
    menu = tekmor.fit(kinds(), embedder=embedder(), effort=EffortModel(open_cost=1))
    assert any(isinstance(option, Category) for option in menu.top.options)
    assert set(Counter(e.id for e in menu.top.entries()).values()) == {1}


class Model:
    """Describes things by the kind in their name. Every reader opens the first heading."""

    name = "made-up"

    def complete(self, system, prompt, schema=None):
        wanted = (schema or {}).get("properties", {})
        if system == Describer.GUIDE:
            level = {"name": "Kind", "question": "What?", "closed": False, "values": []}
            return json.dumps({"levels": [level]})
        if "headings" in wanted:
            return json.dumps({"headings": []})
        if system == MoreHomes.SYSTEM:
            count = len(prompt.split("People want:\n")[1].splitlines())
            return json.dumps({"people": [{"person": n + 1, "heading": 1} for n in range(count)]})
        if system in (Describer.PLAIN, Describer.APART):
            count = len(prompt.split("Things:\n")[1].splitlines())
            rows = [{"thing": n + 1, "text": f"Something {n}"} for n in range(count)]
            return json.dumps({"things": rows})
        if system != Describer.DESCRIBE:
            raise RefusalError("no")
        things = list(enumerate(prompt.split("Things:\n")[1].splitlines(), 1))
        rows = [{"thing": n, "levels": [line.split()[1]], "also": []} for n, line in things]
        return json.dumps({"things": rows})


def test_a_menu_made_without_a_model_gets_second_homes_when_one_retrains_it(tmp_path):
    path = tmp_path / "menu.json"
    tekmor.fit(kinds(), embedder=embedder()).save(path)
    assert json.loads(path.read_text())["multiple_homes"] is True
    menu = tekmor.Menu.load(path, embedder=embedder(), llm=Model())
    assert max(Counter(e.id for e in menu.retrain().top.entries()).values()) == 2
