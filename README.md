# Tekmor

[Project page](https://awrylabs.com/tekmor.html) · [Guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) · [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) · by [awryLabs](https://awrylabs.com/)

Tekmor is a library for Python and JavaScript that turns a list of things into a menu people can find things in. It also decides which part of that menu to show: a few results and the best headings for what someone typed, or a start screen before they type.

Use it when you have some dozens to some thousands of things, such as products, books, reports or settings, and a search box alone leaves people guessing what else is there.

## Install

With Python 3.11 or later:

```bash
pip install 'tekmor @ git+https://github.com/rhoekstr/tekmor'
```

Until the first release is on PyPI, this builds the core, which needs [Rust](https://rustup.rs).

For Node, browsers and React:

```bash
npm install tekmor
```

Tekmor has no dependencies. [The JavaScript package](https://github.com/rhoekstr/tekmor/blob/main/js/README.md) has the same calls, opens menus that were built in Python, and with the same embedder gives the same menus. The `tekmor` on crates.io is somebody else's project.

## Quick start: a small shop

A menu, a search and related products, from your own table. It runs as it is. The first run downloads the embedding model, about 30 MB.

```python
import tekmor

# Prices and stock stay in your own table. Tekmor gives back ids to look them up with.
products = {
    "sku-101": ("Claw hammer", "Drives and pulls nails", "Hand tools", 18.00),
    "sku-102": ("Screwdriver set", "Turns screws of every common size", "Hand tools", 24.00),
    "sku-103": ("Spirit level", "Shows whether a shelf or picture is straight", "Hand tools", 15.00),
    "sku-104": ("Cordless drill", "Drills holes and drives screws in wood", "Power tools", 89.00),
    "sku-105": ("Orbital sander", "Sands wood smooth before painting", "Power tools", 59.00),
    "sku-106": ("Jigsaw", "Cuts curves in wood", "Power tools", 65.00),
    "sku-107": ("Wall paint, white", "Covers a room in two coats", "Painting", 32.00),
    "sku-108": ("Paint roller", "Spreads paint on walls and ceilings", "Painting", 9.00),
    "sku-109": ("Masking tape", "Keeps paint off window frames", "Painting", 4.00),
    "sku-110": ("Garden rake", "Gathers leaves and cut grass", "Garden", 22.00),
    "sku-111": ("Tulip bulbs", "Plant in autumn, flowers in spring", "Garden", 7.00),
    "sku-112": ("Watering can", "Waters seedlings gently", "Garden", 14.00),
}
menu = tekmor.fit(
    {"id": sku, "name": name, "text": text, "fields": {"department": department}}
    for sku, (name, text, department, price) in products.items()
)

# The menu: here one heading, "Department", with the four departments in it.
for heading in menu.top.options[-1].options:
    print(heading.label, [item.label for item in heading.options])

# A search: the closest products, then headings to open. "Spirit level" comes first.
screen = menu.screen("hang a picture")
print([(item.label, products[item.id][3]) for item in screen.results])
print([heading.label for heading in screen.menus])

# Related products, for the page of the white paint.
for group in menu.beside("sku-107", limit=3):
    print(group.title, [item.label for item in group.options])

menu.save("shop.tekmor.json")
menu = tekmor.Menu.load("shop.tekmor.json")
```

**What goes into an item.** An `id` and a `text`, and if you like a `name` and `fields`. Put in `fields` what people would look for things by, such as a brand or a department, as text. Anything else, such as a price, stays in your own table.

**When the catalog changes,** tell the menu what is different, and people still find things where they were:

```python
here = {item.id for item in menu.items}
catalog = [{"id": "sku-101", "name": "Claw hammer", "text": "Pulls nails, with a rubber grip"},
           {"id": "sku-113", "name": "Wood glue", "text": "Joins two boards for good"}]

menu.update(row for row in catalog if row["id"] in here)         # skips what is the same
menu.add(row for row in catalog if row["id"] not in here)        # files what is new
menu.remove(["sku-111"])                                         # sold out
```

**Where the headings come from.** Choose one:

| Who writes them | How | When |
| --- | --- | --- |
| **Your coding agent, or you** | A heading for each thing, and [`heading_field`](https://github.com/rhoekstr/tekmor#let-your-coding-agent-write-the-menu). No key and no cost | Up to some hundreds of things, such as a website |
| **A language model that Tekmor asks** | [`llm=`](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#use-a-language-model). It plans the categories, files each thing and writes the headings. The text of your items goes to that model, which can be one on your own machine | Hundreds to thousands of things, or a catalog that changes without anyone looking |
| **Tekmor alone** | Nothing to do. Your `fields` become headings, such as the departments here, and from about 50 things on it adds some from words in the names, such as "Hammer & Drill" | A first look, or when people mostly search |

| Extra | What you get |
| --- | --- |
| `tekmor[claude]` | Claude, for better headings and filing |
| `tekmor[sentence]` | A larger embedding model that searches a little better. Also pass `embedder=tekmor.sentence_embedder()` to `fit` |

**Complete programs** for the common jobs are in [`examples`](https://github.com/rhoekstr/tekmor/tree/main/examples):

| Program | What it shows |
| --- | --- |
| [`written_by_an_agent.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/written_by_an_agent.py) | A website's menu that a coding agent wrote, without a key |
| [`shop.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/shop.py) | A menu, a search and related products |
| [`changing_catalog.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/changing_catalog.py) | Keeping a saved menu in step with a catalog |
| [`check_a_menu.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/check_a_menu.py) | Checking a menu in numbers |
| [`search_and_recommender.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/search_and_recommender.py) | Adding your own search and a recommender |
| [`quickstart.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/quickstart.py) | A menu with headings, for 70 things |

## Let your coding agent write the menu

An AI agent that is working on your project can write the headings and the search words itself, with no API key and no language model connected. It reads your list, and writes a heading and a few everyday words for each thing. Nothing is billed, and the same file builds the same menu every time. It suits a website, an app's settings, a help center or a small shop, up to some hundreds of things.

To ask for it, say something like this:

> Give this site a search with menus, using Tekmor. Write the headings and the everyday words yourself, as its README says under "Let your coding agent write the menu". Don't connect a language model.

```python
import tekmor

# Written by the agent, and kept in a file of the project.
rows = [
    {"id": "/legal", "name": "Ask a lawyer", "heading": "Get Help",
     "about": "Twenty free minutes about housing, family or debt.", "words": "eviction, landlord, divorce, rent"},
    {"id": "/jobs", "name": "Help finding work", "heading": "Get Help",
     "about": "Someone looks over your resume with you.", "words": "unemployed, laid off, career, cover letter"},
    {"id": "/taxes", "name": "Free tax help", "heading": "Get Help",
     "about": "Trained volunteers fill in your return with you.", "words": "IRS, refund, income tax"},
    {"id": "/storytime", "name": "Storytime", "heading": "Kids & Teens",
     "about": "Songs and picture books, every Tuesday.", "words": "toddler, baby, preschool, singing"},
    {"id": "/homework", "name": "Homework club", "heading": "Kids & Teens",
     "about": "Volunteers help with any subject after school.", "words": "tutor, math, essay"},
    {"id": "/summer", "name": "Summer reading", "heading": "Kids & Teens",
     "about": "Read ten books and win a prize.", "words": "vacation, challenge, contest"},
]
menu = tekmor.fit(
    (
        {"id": row["id"], "name": row["name"], "text": f"{row['about']}\n{row['words']}",
         "fields": {"heading": row["heading"]}}
        for row in rows
    ),
    heading_field="heading",      # these headings are the menu, and nothing is made up beside them
)
print([heading.label for heading in menu.top.options])      # ['Get Help', 'Kids & Teens']
print(menu.screen("laid off").results[0].label)             # Help finding work
print(menu.health().unplaced)                               # (): everything stands under its heading
```

**For the agent:**

1. Read the whole list first, and choose 5 to 12 headings in a visitor's words. One or two words each, such as "Get Help", and never "Other". Each needs three things or more.
2. Give each thing the heading that someone who wants it would open first. `"Borrow | Kids & Teens"` puts it under both, and `"Games > Puzzles"` under a heading inside another.
3. In `text`, write one sentence that says what it is, and on the next line 5 to 15 words that people would type and the name lacks: what it is for, what is wrong when they need it, and what others call it. Spell them right, because Tekmor matches a misspelled search to the words that are here. A mix-up that is a word itself, such as "breaks" for brakes, is worth adding. Show people only the first line: the rest is for searching.
4. Keep what you wrote in a file of its own, where a person can read and correct it, and let the build stop when a thing has no row there. Build, fix what `menu.health().unplaced` lists, and try ten searches that a stranger would type, written before the words or by another agent. Add words where one misses.

[The guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#let-a-coding-agent-write-the-menu) has the details and [how much to show](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#choose-how-much-to-show). [`written_by_an_agent.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/written_by_an_agent.py) is a complete program, with [the file that the agent wrote](https://github.com/rhoekstr/tekmor/blob/main/examples/library_pages.json).

## What it looks like

This is what [`examples/quickstart.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/quickstart.py) prints for 70 things that a library lends out. Nobody sorted them. Each only has a name, a sentence and an `occasion`. No language model was used.

```
The whole menu                       Someone types "put up a shelf"
  › Guitar & Acoustic (7)              Spirit level
  › Bike & Jacket (12)                 Stepladder
  › Maker & Cake (11)                  Stud finder
  › Hammer & Drill (14)                › Hammer & Drill (14)
  › Folding & Sleeping (9)             › Occasion › Home repair (15)
  › Game & Card (6)                    › Bike & Jacket (12)
  › Garden & Hedge (11)
  › Occasion (70)
```

Your own `fields` give headings from a dozen things on. Tekmor adds categories of its own from about 50, and is tested on up to 4,687.

## How well it works

From our own benchmark on groceries, Census tables, books and a whole store, with menus built by Claude Haiku and the larger embedding model:

- **More gets discovered.** Someone types one thing, and another would serve them better. A few results with menus beside them bring that better thing up roughly 10 to 20 points more often than a longer list of results.
- **The right thing is close.** About nine times in ten it is on the first screen or one click away.
- **Menus take less reading.** Browsing finds about as much as in the menus the catalogs came with, for up to 40% less reading. Next to a menu that an LLM drafts, files and revises twice over, it takes up to a third less.
- **Searching is quick and private.** It runs on your machine and never waits for a language model.
- **It keeps up with a catalog that changes.** The core is written in Rust. Without a language model, it builds or retrains a menu of 4,687 things in about 0.15 seconds.
- **The menu stays put.** It changes only when you ask for a retrain and accept the result.

Every catalog is different, so [score your own](https://github.com/rhoekstr/tekmor#try-it-and-score-it). [BENCHMARK](https://github.com/rhoekstr/tekmor/blob/main/docs/BENCHMARK.md) explains how ours works, and [VERSIONS](https://github.com/rhoekstr/tekmor/blob/main/docs/VERSIONS.md) has the numbers.

## What it covers

| It covers | How |
| --- | --- |
| **Search** | By meaning and by words, on your machine, without asking a language model |
| **Your own search** | Plug in Elasticsearch, a database or a web API, and show what it finds beside the rest |
| **A recommender's ranking** | Pass its scores, and what this person likes comes first |
| **Grouping into menus** | Categories with headings of one or two words, and other ways to look, such as by author |
| **Telling things apart** | Each result says what type of thing it is, and two with the same name and type get a detail that sets them apart. Long lists can come in groups |
| **Search while someone types** | "oh" finds Ohio |
| **Misspelled words** | "satelite" finds satellite, from the words in your own list, and every screen says which word it used |
| **Small pages** | For JavaScript, [`tekmor/search`](https://github.com/rhoekstr/tekmor/blob/main/js/README.md#a-small-version-for-pages-that-only-search) opens and searches menus built elsewhere, in about half the download |
| **Headings of your own** | [Written by you or your coding agent](https://github.com/rhoekstr/tekmor#let-your-coding-agent-write-the-menu), and used as they are |
| **Swapping the models** | Claude, a local model or none, and any embedder |
| **A way to test it** | [Sample catalogs, scores for your own menu, and simulated people](https://github.com/rhoekstr/tekmor#try-it-and-score-it) |

## Every call

| Call | What it does | Changes categories? |
| --- | --- | --- |
| `fit(items)` | Builds a menu | Creates them |
| `screen(context, layout)` | Results with the menus around them, for what someone typed or for what you know about them | No |
| `search(text)` | The closest items, as a plain list | No |
| `place(context)` | A longer start screen for this person and moment | No |
| `open(category_id)` | What is in one category, the likeliest things first and as many as you ask for | No |
| `beside(item_id)` | What to show next to one item: similar ones, and others that share its author, maker or purpose | No |
| `path(item_id)` | The headings above an item | No |
| `seen_by(can_see)` | The same menu with only what one person may see | No |
| `add(items)` | Files new items, and says whether each fit is `strong` or `weak` | No |
| `update(items)` | Takes in new versions of items. Only what changed is described again | No |
| `remove(ids)` | Takes items out | Drops ones left empty |
| `record(visit)` | Remembers what someone typed and opened, so that others find it sooner | No |
| `tune(tuning)` | Changes how much meaning, words, visits and likes count, and more. The defaults are strong | No |
| `health()` | Shows what is straining, which names are unclear, and whether to look at a retrain | No |
| `retrain()` | Makes a draft. See `draft.diff()`, then `draft.accept()`. `undo()` goes back, until the next change | Only after `accept` |
| `save(path)`, `Menu.load(path)` | One readable file. Models are not saved, so pass them again | No |

`menu.top` is the whole menu, to walk through yourself.

## Try it and score it

**Check your own menu in numbers** before anyone sees it. [`check_a_menu.py`](https://github.com/rhoekstr/tekmor/blob/main/examples/check_a_menu.py) counts whether everything is in it, how many things stand in more than one place, and how often a search you wrote down shows the right thing.

Look around in a real catalog from the terminal. No key is needed:

```bash
python -m tekmor.lab groceries            # type a search, or a number to open a heading
python -m tekmor.lab groceries --score    # how often is the right thing on the screen?
```

Or from Python, with the samples or with your own things:

```python
import tekmor
from tekmor import lab

menu = tekmor.fit(lab.catalog("groceries").items)     # or store, movies, census, books
print(lab.score(menu, lab.searches("groceries")))

cases = [lab.Case(typed="wood glue", answers="a17", need="something to join two boards")]    # for your own menu
```

With `llm=`, simulated people also search and browse. Every score can be put against another. [The guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#try-it-and-score-it) has the details. The larger [benchmark](https://github.com/rhoekstr/tekmor/blob/main/docs/BENCHMARK.md#running-it) that Tekmor was developed with is only in the repository.

## Read more

| Document | What is in it |
| --- | --- |
| [GUIDE](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) | How to do each thing, with code |
| [JavaScript](https://github.com/rhoekstr/tekmor/blob/main/js/README.md) | The package for Node, browsers and React |
| [HOW_IT_WORKS](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) | The method, and every setting |
| [VERSIONS](https://github.com/rhoekstr/tekmor/blob/main/docs/VERSIONS.md) | The scores, and what was tried and dropped |
| [BENCHMARK](https://github.com/rhoekstr/tekmor/blob/main/docs/BENCHMARK.md) | How it is scored |
| [PRD](https://github.com/rhoekstr/tekmor/blob/main/docs/PRD.md) | What it must do, and what was decided |
| [CHANGELOG](https://github.com/rhoekstr/tekmor/blob/main/CHANGELOG.md) | What each release brought |
| [RELEASING](https://github.com/rhoekstr/tekmor/blob/main/docs/RELEASING.md) | How a new version is released |

## Development

```bash
git clone https://github.com/rhoekstr/tekmor && cd tekmor
uv venv --python 3.13 && uv pip install -e '.[bench,dev]'    # needs Rust, and again after a change in crates/
.venv/bin/pytest                                             # no model and no network needed
cargo test -p tekmor                                         # the core by itself
rustup target add wasm32-unknown-unknown
cd js && node build.js && node --test                        # the JavaScript package
```

[CONTRIBUTING](https://github.com/rhoekstr/tekmor/blob/main/CONTRIBUTING.md) says what fits, how changes are scored, and what a good pull request has.

## License

Apache 2.0. See [LICENSE](https://github.com/rhoekstr/tekmor/blob/main/LICENSE).
