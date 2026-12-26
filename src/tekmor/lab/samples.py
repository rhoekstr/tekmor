"""Public catalogs to try Tekmor on, with the menus that people made for them."""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import random
import re
import tarfile
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tekmor.errors import CatalogError, TekmorError
from tekmor.items import Entry, Item, group_variants
from tekmor.menu import Category, Option

SAMPLE_SEED = 20261224
SOURCES = {
    "google/taxonomy.en-US.txt": "https://www.google.com/basepages/producttype/taxonomy.en-US.txt",
    "census/groups-2024.json": "https://api.census.gov/data/2024/acs/acs5/groups.json",
    "gutenberg/pg_catalog.csv.gz": "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz",
    "movies/MovieSummaries.tar.gz": "https://www.cs.cmu.edu/~ark/personas/data/MovieSummaries.tar.gz",
}
"""Everything that is downloaded, and from where. Each has its owner's own terms of use."""
SEARCHES = "https://raw.githubusercontent.com/rhoekstr/tekmor/main/benchmark/searches/{name}.jsonl"

# The Census Bureau's subject codes, characters 2 and 3 of a table ID, in its own words:
# https://www.census.gov/programs-surveys/acs/data/data-tables/table-ids-explained.html
CENSUS_SUBJECTS = {
    "01": "Age; Sex",
    "02": "Race",
    "03": "Hispanic or Latino Origin",
    "04": "Ancestry",
    "05": "Citizenship Status; Year of Entry; Foreign Born Place of Birth",
    "06": "Place of Birth",
    "07": "Migration/Residence 1 Year Ago",
    "08": "Commuting (Journey to Work); Place of Work",
    "09": "Relationship to Householder",
    "10": "Grandparents and Grandchildren Characteristics",
    "11": "Household Type; Family Type; Subfamilies",
    "12": "Marital Status; Marital History",
    "13": "Fertility",
    "14": "School Enrollment",
    "15": "Educational Attainment; Undergraduate Field of Degree",
    "16": "Language Spoken at Home",
    "17": "Poverty Status",
    "18": "Disability Status",
    "19": "Income",
    "20": "Earnings",
    "21": "Veteran Status; Period of Military Service",
    "22": "Food Stamps/Supplemental Nutrition Assistance Program (SNAP)",
    "23": "Employment Status; Work Status Last Year",
    "24": "Industry, Occupation, and Class of Worker",
    "25": "Housing Characteristics",
    "26": "Group Quarters",
    "27": "Health Insurance Coverage",
    "28": "Computer and Internet Use",
    "29": "Citizen Voting-Age Population",
    "98": "Quality Measures",
    "99": "Allocation Table for Any Subject",
}


@dataclass(frozen=True)
class Catalog:
    name: str
    entries: tuple[Entry, ...]
    human_menu: Category | None
    fields: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    """For each field, such as author, its value for every entry."""
    topics: Mapping[str, frozenset[str]] = field(default_factory=dict)
    """Subject headings that librarians gave each entry. The text names them too, as in a real library."""

    @property
    def items(self) -> list[Item]:
        """What to give to ``tekmor.fit``."""
        made = []
        for entry in self.entries:
            fields = {name: values[entry.id] for name, values in self.fields.items()}
            if entry.hint:
                fields["hint"] = entry.hint
            if entry.category:
                fields["category"] = entry.category
            made.append(Item(entry.id, entry.text, entry.name, fields))
        return made


def home() -> Path:
    """Where downloads are kept: ``TEKMOR_DATA`` when that is set, or a folder of Tekmor's own."""
    if chosen := os.environ.get("TEKMOR_DATA"):
        return Path(chosen).expanduser()
    return Path(os.environ.get("XDG_CACHE_HOME") or "~/.cache").expanduser() / "tekmor" / "samples"


def fetch(name: str, folder: Path | None = None) -> Path:
    """The local copy of a source file, downloaded the first time."""
    path = (folder or home()) / name
    if not path.exists():
        address = SOURCES.get(name) or SEARCHES.format(name=path.stem)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(address, timeout=120) as reply:
                content = reply.read()
        except OSError as error:
            raise TekmorError(f"Could not download {address}: {error}") from error
        # Under a name of its own until it is whole, so that nobody reads half a file.
        partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
        partial.write_bytes(content)
        partial.replace(path)
    return path


def _google_paths(folder: Path | None) -> list[tuple[str, ...]]:
    """End categories only. Adult products are left out: this repository and its tests are public."""
    lines = fetch("google/taxonomy.en-US.txt", folder).read_text(encoding="utf-8").splitlines()
    paths = [tuple(line.split(" > ")) for line in lines if line and not line.startswith("#")]
    parents = {path[:-1] for path in paths}
    return [path for path in paths if path not in parents and path[0] != "Mature"]


def _tree(paths: Iterable[tuple[str, ...]], entries: dict[tuple[str, ...], Entry]) -> Category:
    children: dict[tuple[str, ...], dict[tuple[str, ...], None]] = defaultdict(dict)
    for path in paths:
        for depth in range(len(path)):
            children[path[:depth]][path[: depth + 1]] = None

    def build(path: tuple[str, ...]) -> Option:
        if path in entries:
            return entries[path]
        options = tuple(build(child) for child in children[path])
        # Sampling can leave a category with one option. Opening it would only add effort.
        if len(options) == 1 and path:
            return options[0]
        return Category("/".join(path) or "top", path[-1] if path else "Top", options)

    top = build(())
    assert isinstance(top, Category)
    return top


def _google_catalog(name: str, paths: Sequence[tuple[str, ...]]) -> Catalog:
    entries = {
        path: Entry(
            " > ".join(path),
            path[-1],
            path[-1],
            (" > ".join(path),),
            category=" > ".join(path[-3:-1]),
        )
        for path in paths
    }
    return Catalog(name, tuple(entries.values()), _tree(paths, entries))


def load_store(folder: Path | None = None) -> Catalog:
    return _google_catalog("store", _google_paths(folder))


def load_groceries(folder: Path | None = None) -> Catalog:
    def wanted(path: tuple[str, ...]) -> bool:
        food = path[0] == "Food, Beverages & Tobacco" and path[1] != "Tobacco Products"
        return food or path[:2] == ("Home & Garden", "Household Supplies")

    paths = [path for path in _google_paths(folder) if wanted(path)]
    chosen = set(random.Random(SAMPLE_SEED).sample(paths, 300))
    return _google_catalog("groceries", [path for path in paths if path in chosen])


def load_census(folder: Path | None = None) -> Catalog:
    groups = json.loads(fetch("census/groups-2024.json", folder).read_text(encoding="utf-8"))[
        "groups"
    ]
    items = []
    for group in sorted(groups, key=lambda g: g["name"]):
        match = re.fullmatch(r"([BC]\d{5})[A-I]((?:PR)?)", group["name"])
        name = group["description"].strip()
        items.append(
            Item(group["name"], name, name, variant_of="".join(match.groups()) if match else None)
        )
    by_subject: dict[str, list[Entry]] = defaultdict(list)
    entries = group_variants(items)
    for entry in entries:
        by_subject[entry.id[1:3]].append(entry)
    subjects = tuple(
        Category(f"subject-{code}", CENSUS_SUBJECTS[code], tuple(by_subject[code]))
        for code in sorted(by_subject)
    )
    return Catalog("census", tuple(entries), Category("top", "Top", subjects))


def _hint(plot: str) -> str:
    """The start of the plot. A title alone rarely says what a film is about."""
    plot = re.sub(r"\s+", " ", plot).strip()
    return plot if len(plot) <= 110 else plot[:110].rsplit(" ", 1)[0] + "…"


def load_movies(folder: Path | None = None) -> Catalog:
    with tarfile.open(fetch("movies/MovieSummaries.tar.gz", folder)) as archive:

        def read(name: str) -> str:
            member = archive.extractfile(f"MovieSummaries/{name}")
            assert member is not None
            return member.read().decode("utf-8")

        plots = dict(
            line.split("\t", 1) for line in read("plot_summaries.txt").splitlines() if line
        )
        table = csv.reader(
            io.StringIO(read("movie.metadata.tsv")), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        films = {
            row[0]: (row[2], row[3][:4], tuple(json.loads(row[8]).values()))
            for row in table
            if row[0] in plots and len(plots[row[0]]) >= 400 and "{{" not in plots[row[0]]
        }
    films = {key: film for key, film in films.items() if film[1] and film[2]}
    chosen = random.Random(SAMPLE_SEED).sample(sorted(films), 1500)
    entries, by_genre = [], defaultdict(list)
    for key in chosen:
        title, year, genres = films[key]
        entry = Entry(key, f"{title} ({year})", plots[key].strip(), (key,), _hint(plots[key]))
        entries.append(entry)
        for genre in genres:
            by_genre[genre].append(entry)
    kept = {genre: tuple(found) for genre, found in by_genre.items() if len(found) >= 3}
    placed = {entry.id for found in kept.values() for entry in found}
    if left := tuple(entry for entry in entries if entry.id not in placed):
        kept["Other"] = left
    genres_menu = tuple(Category(f"genre-{genre}", genre, kept[genre]) for genre in sorted(kept))
    return Catalog("movies", tuple(entries), Category("top", "Top", genres_menu))


PERSON = re.compile(r"[^;\[\]]+, [^;\[\]]+, \d{4}\??-\d{4}\??")
PART_OF_A_SET = re.compile(
    r"\b(vol(ume)?s?|part|no|book|chapter)\b\.?\s*[\dIVXLC]+|\bv\.\s*\d|complete|index of|\d{4}",
    re.I,
)


def _author(credit: str) -> str:
    """ "Austen, Jane, 1775-1817" becomes "Austen, Jane"."""
    last, first = credit.split(", ")[:2]
    return f"{last}, {re.sub(r'[(].*', '', first).strip()}"


def _gutenberg_works(folder: Path | None) -> dict[str, list[dict[str, str]]]:
    """The English books that stand on their own, by author, each with a short title."""
    with gzip.open(fetch("gutenberg/pg_catalog.csv.gz", folder), "rt", encoding="utf-8") as file:
        rows = [
            row
            for row in csv.DictReader(file)
            if row["Type"] == "Text"
            and row["Language"] == "en"
            and row["Subjects"]
            and "Category: " in row["Bookshelves"]
            and "Erotica" not in row["Bookshelves"]
            and PERSON.fullmatch(row["Authors"])
            and not PART_OF_A_SET.search(row["Title"])
        ]
    by_author: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    for row in rows:
        title = re.split(r"[\n;:]| — ", row["Title"])[0].strip()
        if len(title.split()) <= 6:
            works = by_author[_author(row["Authors"])]
            works.setdefault(re.sub(r"\W+", " ", title.lower()).strip(), {**row, "Title": title})
    return {author: list(works.values()) for author, works in by_author.items()}


def _sampled_works(folder: Path | None) -> list[tuple[str, dict[str, str]]]:
    """About 800 books by authors who have several here, and 400 by authors who have one."""
    by_author = _gutenberg_works(folder)
    shuffler = random.Random(SAMPLE_SEED)
    authors = sorted(by_author)
    shuffler.shuffle(authors)
    chosen: list[tuple[str, dict[str, str]]] = []
    for author in authors:
        written = by_author[author]
        if len(written) >= 4 and len(chosen) < 800:
            chosen += [(author, work) for work in shuffler.sample(written, min(6, len(written)))]
    singles = [(a, by_author[a][0]) for a in authors if len(by_author[a]) == 1]
    return sorted(chosen + singles[:400], key=lambda pair: int(pair[1]["Text#"]))


def load_books(folder: Path | None = None) -> Catalog:
    """Books from Project Gutenberg, most by authors who have several here.

    The human menu is Gutenberg's own list of categories, where a book can be in several. Topics are
    Library of Congress subject headings.
    """
    entries, writers, topics = [], {}, {}
    shelves: dict[str, list[Entry]] = defaultdict(list)
    for author, row in _sampled_works(folder):
        key, subjects = row["Text#"], [s.strip() for s in row["Subjects"].split(";")]
        text = f"By {author}. Subjects: {'; '.join(subjects)}"
        entry = Entry(key, row["Title"], text, (key,), author)
        entries.append(entry)
        writers[key] = author
        # "Whaling -- Fiction" and "Whaling -- History" are both about whaling.
        topics[key] = frozenset(s.split(" -- ")[0] for s in subjects)
        for shelf in row["Bookshelves"].split(";"):
            if shelf.strip().startswith("Category: "):
                shelves[shelf.split("Category: ")[1].strip()].append(entry)
    menu = tuple(Category(f"shelf-{name}", name, tuple(shelves[name])) for name in sorted(shelves))
    top = Category("top", "Top", menu)
    return Catalog("books", tuple(entries), top, {"author": writers}, topics)


LOADERS: dict[str, Callable[[Path | None], Catalog]] = {
    "groceries": load_groceries,
    "store": load_store,
    "movies": load_movies,
    "census": load_census,
    "books": load_books,
}


def catalog(name: str, folder: str | Path | None = None) -> Catalog:
    """One of the public catalogs: groceries, store, movies, census or books.

    The first call downloads it from its owner. ``folder`` is where to keep it.
    """
    if name not in LOADERS:
        raise CatalogError(f"There is no sample called {name!r}. Try one of {', '.join(LOADERS)}.")
    return LOADERS[name](None if folder is None else Path(folder))
