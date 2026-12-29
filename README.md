# Tekmor

[Project page](https://awrylabs.com/tekmor.html) · [Guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) · [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) · by [awryLabs](https://awrylabs.com/)

Tekmor is a library for Python and JavaScript that turns a list of things into a menu people can find things in. It also decides which part of that menu to show: a few results and the best headings for what someone typed, or a start screen before they type.

Use it when you have some dozens to some thousands of things, such as products, books, reports or settings, and a search box alone leaves people guessing what else is there.

| It covers | How |
| --- | --- |
| **Search** | By meaning and by words, on your machine, without asking a language model |
| **Your own search** | Plug in Elasticsearch, a database or a web API, and show what it finds beside the rest |
| **A recommender's ranking** | Pass its scores, and what this person likes comes first |
| **Grouping into menus** | Categories with headings of one or two words, and other ways to look, such as by author |
| **Swapping the models** | Claude, a local model or none, and any embedder |
| **A way to test it** | [Sample catalogs, scores for your own menu, and simulated people](#try-it-and-score-it) |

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

Without a language model, headings are made of words from the names, so they are rough. With one, it plans the categories, files the things and writes the headings.

## How well it works

From our own benchmark, on groceries, Census tables, books and a whole store:

- **More gets discovered.** Someone types one thing, and another would serve them better. A few results with menus beside them bring that better thing up roughly 10 to 20 points more often than a longer list of results.
- **The right thing is close.** About nine times in ten it is on the first screen or one click away.
- **Menus take less reading.** Browsing finds about as much as in the menus the catalogs came with, for up to 40% less reading. Next to a menu that an LLM drafts, files and revises twice over, it takes up to a third less.
- **Searching is quick and private.** It runs on your machine and never waits for a language model.
- **It keeps up with a catalog that changes.** The core is written in Rust. Without a language model, it builds or retrains a menu of 4,687 things in about 0.15 seconds.
- **The menu stays put.** It changes only when you ask for a retrain and accept the result.

Every catalog is different, so [score your own](#try-it-and-score-it). [BENCHMARK](https://github.com/rhoekstr/tekmor/blob/main/docs/BENCHMARK.md) explains how ours works, and [VERSIONS](https://github.com/rhoekstr/tekmor/blob/main/docs/VERSIONS.md) has the numbers.

## Install

With Python 3.11 or later:

```bash
pip install 'tekmor @ git+https://github.com/rhoekstr/tekmor'
```

It has no dependencies, and comes with search by meaning. Until the first release is on PyPI, installing it builds the core, which needs [Rust](https://rustup.rs). Two extras add models:

| Extra | What you get |
| --- | --- |
| `tekmor[claude]` | Claude, for better headings and filing |
| `tekmor[sentence]` | A larger embedding model that searches a little better. Also pass `embedder=tekmor.sentence_embedder()` to `fit` |

**For JavaScript,** in Node, browsers and React, see [its own page](https://github.com/rhoekstr/tekmor/blob/main/js/README.md). It has the same calls, gives the same menus, and opens menus that were built in Python.

## Quick start

This runs as it is. The first run downloads the embedding model, about 30 MB.

```python
import tekmor

menu = tekmor.fit([
    {"id": "a1", "name": "Claw hammer", "text": "Drives and pulls nails"},
    {"id": "a2", "name": "Spirit level", "text": "Shows whether a shelf or picture hangs straight"},
    {"id": "a3", "name": "Tulip bulbs", "text": "Plant in autumn, flowers in spring"},
    {"id": "a4", "name": "Garden rake", "text": "Gathers leaves and cut grass"},
    {"id": "a5", "name": "Cake pans", "text": "Bakes round and square cakes"},
])

for option in menu.screen("hang a picture").options:    # an Entry to pick, or a Category to open
    print(option.label)

menu.save("catalog.tekmor.json")
menu = tekmor.Menu.load("catalog.tekmor.json")
```

It prints "Spirit level" first. Five things stay one flat list, because headings would only slow people down. Categories start at about 50 things, and the largest catalog tested has 4,687. To see a menu with headings, run the example:

```bash
curl -O https://raw.githubusercontent.com/rhoekstr/tekmor/main/examples/quickstart.py
python quickstart.py
```

For better headings, give `fit` a [language model](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#use-a-language-model). The text of your items goes to the model you pass. With a local model or none, nothing leaves your machine.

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

Look around in a real catalog from the terminal. No key is needed:

```bash
python -m tekmor.lab groceries            # type a search, or a number to open a heading
python -m tekmor.lab groceries --score    # how often is the right thing on the screen?
```

Or from Python, with the samples or with your own things:

```python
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

## License

Apache 2.0. See [LICENSE](https://github.com/rhoekstr/tekmor/blob/main/LICENSE).
