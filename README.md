# Tekmor

Tekmor takes a list of things with descriptions and builds a layered menu that people can find things in. Tell it who is looking and what they are doing, and it opens the menu at the best place for them: the likeliest items first, then the branches most likely to hold the rest.

**Status:** early. The package works, and details may still change. In tests with simulated people, its start screens found far more than the catalogs' own menus did, and brought people to more things they had not thought to ask for. For finding one known thing, a plain search box that uses Tekmor's descriptions is about as good on most catalogs. [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) explains the method and lists every setting. [The scores](https://github.com/rhoekstr/tekmor/blob/main/docs/VERSIONS.md) are there too.

## Install

With Python 3.11 or later. Tekmor is not on PyPI yet, so install it from GitHub:

```bash
pip install 'tekmor[embed] @ git+https://github.com/rhoekstr/tekmor'
```

The words in brackets choose what comes with it:

| Extras | What you get |
| --- | --- |
| `[embed]` | A small embedding model that runs on your machine |
| `[embed,claude]` | And Claude, for better titles and filing |
| `[sentence,claude]` | A larger model that searches a little better, 149 MB instead of 59. Also pass `embedder=tekmor.sentence_embedder()` to `fit` |

Tekmor itself needs only NumPy. With your own embedder and language model, leave the brackets out.

## Use

```python
import tekmor

menu = tekmor.fit([
    {"id": "a1", "name": "Claw hammer", "text": "Drives and pulls nails"},
    {"id": "a2", "name": "Tulip bulbs", "text": "Plant in autumn, flowers in spring"},
    # ... a menu of categories needs about 50 or more. The largest tested has 4,687
])

start = menu.place(tekmor.context(now="hanging a picture", person="new homeowner"))
for option in start.menu.options:       # an Entry to pick, or a Category to open
    print(option.label, start.paths[option.id])

menu.save("catalog.tekmor.json")
menu = tekmor.Menu.load("catalog.tekmor.json")      # models are not saved: pass llm= and planner= again
```

| Call | What it does | Changes categories? |
| --- | --- | --- |
| `fit(items)` | Builds a menu | Creates them |
| `place(context)` | Opens the menu where this person should start | No |
| `search(text)` | The closest items, as a plain list | No |
| `screen(context, layout)` | Results with the menus around them, for what someone typed or for what you know about them | No |
| `open(category_id)` | What is in one category, the likeliest things first and as many as you ask for | No |
| `seen_by(can_see)` | The same menu with only what one person may see | No |
| `beside(item_id)` | What to show next to one item: similar ones, and others that share its author, maker or purpose | No |
| `add(items)` | Files new items, and says whether each fit is `strong` or `weak` | No |
| `update(items)` | Takes in new versions of items. Only what changed is described again | No |
| `remove(ids)` | Takes items out | Drops ones left empty |
| `health()` | Shows what is straining, which names are unclear, and whether to look at a retrain | No |
| `retrain()` | Makes a draft. See `draft.diff()`, then `draft.accept()`. `undo()` goes back, until the next change | Only after `accept` |
| `record(visit)` | Remembers what someone typed and opened, so that others find it sooner | No |

An item needs an `id` and a `text`. Menu headings have one or two words. A `name` longer than four words or 36 letters is shown as a short name when there is a language model, and the official one stays on the entry. Items that share a `variant_of` appear as one entry, and that must be the ID of the main item, not of another variant.

**What is paid for once.** Every description is kept until its item changes. `add` and `update` describe only the items that are new or different, and `retrain` asks the model about the menu alone. Use those rather than a new `fit`, which starts over.

One sentence of each description says what sets the item apart from its five closest lookalikes. Those rarely change. `health().moved` lists the items where they did, and `retrain(refresh_lookalikes=True)` writes that sentence again for them.

**Learning from visits.** Tell the menu what people typed and which item they opened:

```python
menu.record(tekmor.Visit(chosen=(), found="a1", context="hang a picture"))        # searched
menu.record(tekmor.Visit(chosen=(tools.id, hand_tools.id), found="a1"))           # browsed
```

From then on `search`, `screen` and `place` bring that item up for words like those, also after a retrain. `context` is saved in the menu file, so leave out anything about the person. Visits without one do not change what a search finds.

When people browse, `chosen` holds the IDs of the categories they opened, in order. When at least 20 people browsed to an item and a tenth of them or more, beyond luck, first looked in the same other category, the next `retrain()` puts it there too. `retrain().diff().learned` shows these before you accept.

**Unclear names.** An item called only "Meal" could be a dinner or cornmeal. Give such items a fuller `text`, or say where you keep them: `{"id": "7", "text": "Meal", "fields": {"category": "Baking Ingredients"}}`. The category is only shown to the model when the name alone is unclear. `health().unclear` lists the items that still need this.

**Several places for one thing.** With a language model, an item also sits in other categories when simulated visitors, who see only the headings, look for it there first, or when the model thinks enough people would. There is no fixed limit: each extra place has to save people more steps than it costs them. `fit(items, multiple_homes=False)` starts everything with one home. Visits can add more either way.

**More than one way to look.** One person wants a book about whales, another wants whatever Jane Austen wrote. Besides the main menu by kind of thing, `fit` adds a branch for each other way people would really start, such as "Authors" or "Uses". Nobody has to name them. The model picks them from the items' own `fields` and its descriptions, and writes their headings. Without a model, a branch goes by the name of its field. Visits correct the choice at the next `retrain()`, counted on your machine. `retrain(show_searches=True)` also lets the model read up to 40 of the searches people typed, which helps with catalogs it knows little about. Searches can be personal, so that is off unless you ask.

**Results and menus together.** `screen` gives you parts to lay out your own way:

```python
screen = menu.screen("whale hunting", tekmor.Layout(results=5, fewest=3, menus=3))
screen.results    # the 3 to 5 closest items
screen.menus      # headings with more of what fits: a book's topic, and its author
```

`above=2` also offers the headings one level further up, for deep menus.

**Before anyone types.** Fill the empty search box with what you know, and replace it with their words when they start:

```python
screen = menu.screen({"page": "grant report", "agency": "Department of Labor"})    # most important first
screen = menu.screen("wage claims")                                                # they typed
```

A word or two is enough. When `screen.matched` is false nothing fits, so show `screen.menus` and leave the results out.

**Only what someone may see.** Pass the IDs of the items this person has access to, or a function that answers for one ID:

```python
mine = menu.seen_by(ids_this_person_may_open)
mine.screen("wage claims")      # and mine.search, mine.top, mine.place, mine.beside, mine.path
```

Hidden items show in no result, menu or count, and a menu with nothing left in it is gone. Keep `mine` while the permissions hold, and make a new one when they change. Your app must still check access when an item is opened. [What it cannot hide](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md#showing-only-what-someone-may-see-seen_by) matters if even a hint is too much.

**Put what this person likes first.** Give `likes` what your recommender says: a score for each item ID on any scale, or only the IDs, best first. It reorders results and picks which menus show. With nothing typed it decides alone:

```python
scores = {rec.item_id: rec.score for rec in engine.recommend_for_items(basket, n=500)}    # Kindling, for one
menu.screen("milk", likes=scores)
menu.screen(None, likes=scores)
menu.search("milk", likes=scores)
```

**The best few of a long category.** `open` puts things in order and stops at `limit`:

```python
dairy = menu.open(heading.id, "milk", limit=5, likes=scores)
dairy.items       # the best 5
dairy.rest        # the others, for a line such as "25 more"
dairy.headings    # the categories inside it, always all of them and in the same order
```

Some recommenders need to know where someone is. Then pass a function instead of scores. It gets a `Spot` and returns either form. What you know yourself, such as who it is and what is in the basket, goes in through your function, so Tekmor never sees it:

```python
def for_this_basket(spot: tekmor.Spot) -> dict[str, float]:
    aisle = spot.path[-1].title if spot.path else None       # the categories that lead here
    return model.score(user, basket, aisle, spot.items)      # the item IDs to put in order

menu.open(heading.id, limit=5, likes=for_this_basket)
```

**The recommender is yours to get right.** A good one puts what people want nearer. A bad one makes the menu worse than having none: in our tests, random scores cost a few points. One that only repeats what someone bought before finds the next purchase best, and new things less often. Compare yours with no `likes` before you ship it.

If your function fails, the failure is logged and the menu opens without it. Pass as many scores as you have: with only the 20 best, a search gained half as much. The IDs must be text, as in your items.

**Bring your own search.** Give the menu any function that takes the words and how many results are wanted, and returns item IDs, best first. It can call Elasticsearch, a database or a web API:

```python
def our_search(text: str, count: int) -> list[str]:
    reply = requests.get("https://example.com/search", params={"q": text, "size": count}, timeout=1)
    return [hit["id"] for hit in reply.json()["hits"]]

menu = tekmor.Menu.load("catalog.tekmor.json", search=our_search)     # or fit(items, search=our_search)
menu.screen("whale hunting").more     # what yours found that Tekmor's did not
```

- Things both found are shown once, and the headings follow what is on the screen from either.
- IDs the menu does not have are skipped. If your search fails, the failure is logged and the screen opens without it. Tekmor sets no time limit, so set one of your own.
- `Layout(more=4)` sets the lines it gets. Otherwise it is 2. `Layout(results=0, more=10)` shows yours alone, with our menus around it.
- If you have already searched, pass the IDs instead: `menu.screen(text, also=ids)`.

**Things nobody asked for.** `start.related` holds up to five items that serve the same need as the context but are not what was asked for. It needs a language model at `fit`.

## Other languages

Nothing in the engine needs English. Three things do by default, and you can replace each: the embedder, the language model, and a `Language` with the words, limits and labels:

```python
welsh = tekmor.Language(
    "Welsh",
    words=tekmor.plain_words,                # or your own function from a text to its words
    note="Write everything in Welsh.",       # the models are told this every time
    heading_words=3,
    similar="Tebyg",                         # what is close to the item that is open
)
menu = tekmor.fit(items, embedder=your_embedder, llm=llm, language=welsh)
menu = tekmor.Menu.load(path, embedder=your_embedder, language=welsh)
```

Both built-in embedders were trained on English. [Every setting](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md#tekmorlanguagename-) is listed with its default.

## Language models

Tekmor works without one, with rougher titles. With one, it describes every item, plans the categories from those descriptions, files the items and writes the titles.

```python
# Claude. Sign in with `ant auth login`, or set ANTHROPIC_API_KEY.
# ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
llm = tekmor.CachedModel(tekmor.ClaudeModel(), "replies.sqlite")
planner = tekmor.CachedModel(tekmor.ClaudeModel(effort="medium", max_tokens=16_000), "replies.sqlite")
menu = tekmor.fit(items, llm=llm, planner=planner)

# Or anything that speaks the OpenAI chat format, such as Ollama, LM Studio or llama.cpp.
llm = tekmor.ServerModel("http://localhost:11434/v1", "qwen3")
```

- **Item text goes to the model you pass.** So do the contexts you give `place` with `seconds`. With no model, or a local one, nothing leaves your machine.
- `CachedModel` keeps every reply on disk. An interrupted `fit` picks up where it stopped and pays for nothing twice.
- If the model declines some items, they are filed by meaning instead. If it cannot be reached, `fit` stops with `ModelError`.
- **Searching never asks a model.** `search`, `screen`, `beside` and `place` use the small embedding model on your machine, which takes a few milliseconds. The language model works at `fit`, `add`, `update` and `retrain` only.
- `place(context, seconds=2)` is the exception, for contexts that take some thought. It asks the model, waits that long, and then goes by meaning alone. `seconds=None` waits as long as needed. In tests this put the right thing on the first screen 8 to 10 points more often. It never fails because of a model.
- A `retrain` keeps every description. It asks the model to file items and check headings again, which takes about 60% as many calls as the first `fit`.
- Any object with a `name` and `complete(system, user, schema)` works as a model. Any object with a `name` and `vectors(texts)` works as an embedder. It must return one unit vector for each text.

## Not built yet

Locks on categories, retraining a single branch, titles for different audiences, and an estimate of the calls before a `fit`.

## Development

```bash
uv venv --python 3.13 && uv pip install -e '.[bench,dev]'
pytest                                          # no model and no network needed
python -m tekmor_bench.ready groceries               # builds the menus to score, with Claude Haiku
python -m tekmor_bench.plain_llm groceries           # builds the menu a plain LLM makes, to compare
python -m tekmor_bench.score groceries --luck-only   # counts what is on each screen
python -m tekmor_bench.score groceries               # sends simulated people, played by Claude Haiku
```

| Document | What is in it |
| --- | --- |
| [HOW_IT_WORKS](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) | The method, and every setting |
| [PRD](https://github.com/rhoekstr/tekmor/blob/main/docs/PRD.md) | What it must do, and what was decided |
| [BENCHMARK](https://github.com/rhoekstr/tekmor/blob/main/docs/BENCHMARK.md) | How it is scored |
| [VERSIONS](https://github.com/rhoekstr/tekmor/blob/main/docs/VERSIONS.md) | The scores, and what was tried and dropped |
| [RELEASING](https://github.com/rhoekstr/tekmor/blob/main/docs/RELEASING.md) | How a new version gets to PyPI |

The benchmark downloads its public catalogs into `data/`, about 50 MB.

## License

Apache 2.0. See `LICENSE`.
