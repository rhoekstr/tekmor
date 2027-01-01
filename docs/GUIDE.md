# Guide

How to do each thing with Tekmor, in Python. JavaScript has the same calls, with names like `seenBy` for `seen_by`, and [its own page](../js/README.md) shows what differs. [HOW_IT_WORKS](HOW_IT_WORKS.md) explains what happens inside and lists every setting.

- **Build and open:** [Build a menu](#build-a-menu) · [Let a coding agent write the menu](#let-a-coding-agent-write-the-menu) · [Search with menus beside it](#search-with-menus-beside-it) · [Say what type of thing it is](#say-what-type-of-thing-it-is) · [While someone types](#while-someone-types) · [Before anyone types](#before-anyone-types) · [Open the menu for someone](#open-the-menu-for-someone) · [Browse and open](#browse-and-open) · [Choose how much to show](#choose-how-much-to-show)
- **Fit it to your app:** [Your own search](#your-own-search) · [A recommender's ranking](#a-recommenders-ranking) · [Only what someone may see](#only-what-someone-may-see) · [Use a language model](#use-a-language-model) · [Use another embedder](#use-another-embedder) · [Other languages](#other-languages) · [Tune it](#tune-it)
- **Keep it going:** [Save and load](#save-and-load) · [Add, update and remove](#add-update-and-remove) · [Learn from visits](#learn-from-visits) · [Retrain](#retrain) · [Errors](#errors)
- **Check it:** [Try it and score it](#try-it-and-score-it)

The code here follows on from block to block. It uses the 70 items of [`examples/quickstart.py`](../examples/quickstart.py), so start Python in the `examples` folder. Blocks that need a language model or a server say so.

## Build a menu

```python
import tekmor
from quickstart import items

menu = tekmor.fit(items)
```

An item is a dictionary or a `tekmor.Item`:

| Key | Needed? | What it is |
| --- | --- | --- |
| `id` | Yes | Text, and different for every item |
| `text` | Yes | What the thing is, in a sentence or more |
| `name` | No | The official name. It is never changed. Without one, the start of the text is shown. A name of your own is better, and costs less with a language model |
| `fields` | No | What people would look for things by, as text: `{"author": "Jane Austen"}`. Each may become [another way to look](#more-than-one-way-to-look). Write a value the same way each time, because "Acme" and "ACME" get a heading each |
| `variant_of` | No | The ID of the main item, when this is a version of it. They share one entry in the menu, with the ID of the main item. `entry.item_ids` lists all of them, so go by that to find one. It may not point to another variant |

Any other key is an error. Keep prices, stock and pictures in your own data, and look them up by `id`.

Two fields have a job of their own. `hint` is shown after the name. `category` is where you keep the thing, and settles names that could mean two things.

**From a CSV file of your own,** pick the columns that people would look for things by, and keep the rest beside the menu:

```python
import csv

with open("products.csv", newline="", encoding="utf-8") as file:
    rows = {row["sku"]: row for row in csv.DictReader(file)}

shop = tekmor.fit(
    {"id": sku, "name": row["name"], "text": row["description"], "fields": {"department": row["department"]}}
    for sku, row in rows.items()
)
for entry in shop.screen("hang a picture").results:
    print(entry.label, rows[entry.id]["price"])
```

**Without a language model,** things are grouped by how close their descriptions are, and headings are made of words from their names, such as "Hammer & Drill". Search still goes by meaning and by words, and your own `fields` give branches with your own headings, such as the departments of a shop. When people will browse the main menu, [write the headings yourself](#let-a-coding-agent-write-the-menu) or add a [language model](#use-a-language-model).

**Names.** Menu headings have one or two words. A `name` longer than four words or 36 letters gets a short name when there is a language model. `entry.label` is what to show, and `entry.name` stays the official one.

**Short lists stay flat.** A menu of categories needs about 50 things or more. The largest catalog tested has 4,687.

**With a language model, use `fit` once,** because it starts over. Every description is kept until its item changes. Later, use `add`, `update` and `retrain`, which pay only for what is new.

### Unclear names

An item called only "Meal" could be a dinner or cornmeal. Give such items a fuller `text`, or say where you keep them:

```python
meal = {"id": "7", "text": "Meal", "fields": {"category": "Baking Ingredients"}}
```

The model only sees the category when the name alone is unclear. `menu.health().unclear` lists the items that still need this, and [`update`](#add-update-and-remove) takes in the better version. It takes a language model to notice them.

### Several places for one thing

With a language model, an item also stands in other categories when simulated visitors, who see only the headings, look for it there first, or when the model thinks enough people would. There is no fixed limit. Each extra place has to save people more steps than it costs them.

`fit(items, multiple_homes=False)` starts everything with one home. So does a menu made without a language model. [Visits](#learn-from-visits) can add more either way.

### More than one way to look

One person wants a book about whales, another wants whatever Jane Austen wrote. Besides the main menu by kind of thing, `fit` adds a branch for each other way people would really start, such as "Authors" or "Uses". Nobody has to name them.

The model picks them from the items' `fields` and its own descriptions, and writes their headings. Without a model they come from `fields` alone, and each goes by the name of its field, such as "Occasion" in the example. A field is used only when it narrows things down: at least half of the items have a value, no value holds more than half of them, and at least three values are shared by three items or more.

## Let a coding agent write the menu

With a language model, Tekmor asks it to describe each thing, plan the categories, file everything and write the headings. A coding agent that is working on your project, or you, can write all of that down instead. Then `fit` needs no model and no key, costs nothing, and gives the same menu from the same file every time.

**What to write.** One row for each thing, in a file that stays in the project:

```json
{"id": "/legal", "name": "Ask a lawyer", "about": "Twenty free minutes about housing, family or debt.",
 "words": "eviction, landlord, divorce, legal aid, rent", "heading": "Get Help", "type": "Event"}
```

| Part | What to write | Where it goes |
| --- | --- | --- |
| `name` | What people would call it, in four words or fewer | `name` |
| `about` | One sentence that says what it is and when someone wants it. People see this | The first line of `text` |
| `words` | 5 to 15 words or short phrases that people would type and that the name and the sentence lack | The rest of `text` |
| `heading` | Where someone who wants it would look first | A field, named in `heading_field` |
| `type` | What it is, such as "Form" or "Event". Leave it out when everything is the same | A field, named in `type_field` |

```python
import json
from pathlib import Path

pages = json.loads(Path("library_pages.json").read_text(encoding="utf-8"))
library = tekmor.fit(
    (
        {"id": page["id"], "name": page["name"], "text": f"{page['about']}\n{page['words']}",
         "fields": {"heading": page["heading"], "type": page["type"]}}
        for page in pages
    ),
    heading_field="heading",
    type_field="type",
)
```

**Headings.** They are the whole main menu, in the order in which they first come up in your file, and Tekmor adds none of its own.

- Read the whole list before choosing any. Aim for 5 to 12, of one or two everyday words. A visitor must be able to choose between every two of them, so not both "Work" and "Jobs".
- File each thing by what it is for, not by words it shares with a heading. A cash register is shop equipment, not a drawer.
- Each heading needs three things or more. What stands under a smaller one goes one level up, and `health().unplaced` lists it.
- Never write "Other" or "Miscellaneous". Things without a heading stand at the end of the menu, and from three on Tekmor puts them under "Other" itself.
- `"Borrow | Kids & Teens"` puts a thing in two places. Do that when at least one in four people who want it would open the second one first.
- `"Games > Puzzles"` makes a heading inside another. [Few menus need that](#a-heading-inside-a-heading).

**Words.** Think of someone who needs the thing and does not know what it is called. What is wrong, what are they trying to do, what do other people call it? For a lawyer's hour that is "eviction", "landlord" and "rent". A few words for a need close by help people come across things they would not have asked for. Spell everything right. Tekmor [matches a misspelled search](#while-someone-types) to the words in your file, so "squeek" finds the brakes once "squeak" is there. A mix-up that is a word itself, such as "breaks" for brakes, is worth adding.

**Other fields** each become [another way to look](#more-than-one-way-to-look) beside the headings, when they narrow things down. Leave out those that nobody would browse by. The one named in `type_field` gets no branch here.

**A long list.** Settle the headings first, then write the rows 25 to 50 at a time with the headings in view. Let the build stop when a thing has no row or a row has no thing, so that a new page is never forgotten.

**Check the work,** because a menu that looks tidy can still miss what people type:

```python
health = library.health()
print(health.unplaced)      # things that need another heading
print(health.crowded)       # headings with so many things that two would be better

cases = {"evicted": "/legal", "laid off": "/jobs", "cheap day out": "/passes"}     # what strangers would type
for typed, page in cases.items():
    if page not in [entry.id for entry in library.screen(typed).results]:
        print(f"{typed!r} does not show {page}: add words to that page")
```

Write the searches before the words, or let another agent write them from the names alone. Words copied from the rows will always be found. To see what the words are worth, [score the same searches](#try-it-and-score-it) with and without them.

**When something changes,** change the file and build again. Without a model that takes well under a second, so a website can do it at every build. If your app [learns from visits](#learn-from-visits), use `update`, `add` and `retrain` instead, which keep them. `add` files a new thing under its heading, and a new heading shows after a `retrain`.

**With a language model as well,** `fit(items, llm=llm, heading_field="heading")` keeps your headings, and the model describes the things, so that searches find more.

From many hundreds of things on, or when a catalog changes every day with nobody looking, [let Tekmor ask a language model](#use-a-language-model).

## Search with menus beside it

```python
screen = menu.screen("put up a shelf")

for entry in screen.results:       # the 3 to 5 closest items
    print(entry.id, entry.label)
for heading in screen.menus:       # up to 3 headings with more of what fits
    print(heading.id, heading.label, len(heading.distinct()))
```

`screen.options` has all parts as one list. An option is an `Entry` to pick, or a `Category` to open.

Choose how long each part is with a `Layout`:

```python
menu.screen("put up a shelf", tekmor.Layout(results=5, fewest=3, menus=2))
```

`fewest` results always show, and the others only when they are close behind the first. `close` says how close. `above=2` also offers the headings one level further up, for deep menus.

`screen.guesses` has the IDs of results that are only there because a screen always has a few: they share no word with what was typed, and are far behind the first. Leave them out, or show them apart.

For a plain list without menus, use `search`:

```python
menu.search("put up a shelf", limit=10)
```

**Searching never asks a language model.** `search`, `screen`, `open`, `beside` and `place` use the small embedding model on your machine, which takes a few milliseconds. The one exception is [`place` with `seconds`](#open-the-menu-for-someone).

## Say what type of thing it is

Two things can share a name: Ohio, where someone lives, and Ohio, where they work. Name the field that holds the type, and every entry says what it is, wherever it shows:

```python
states = [
    {"id": f"{kind}-{name}", "name": name, "text": f"{name}, as your {kind.lower()}", "fields": {"kind": kind}}
    for kind in ("Home state", "Work state")
    for name in ("Ohio", "Texas", "Maine")
]
places = tekmor.fit(states, type_field="kind")

for entry in places.search("ohio", limit=2):
    print(entry.label, "·", entry.type)            # Ohio · Home state, then Ohio · Work state
places.search("work state ohio")[0].type           # people can also type it
```

**When name and type are both the same,** `entry.detail` has what sets a thing apart from its twins: a value of another field, or the heading it stands under. It is empty for everything else, so show it whenever it is there. This works without a `type_field` too. When nothing tells two things apart, `menu.health().same_name` lists them, and another name or field settles it.

**Long lists read better in groups.** With `group_from`, a screen with at least that many things to pick has them in `screen.groups` too, with one heading for each type. The best result still comes first:

```python
screen = places.screen("ohio", tekmor.Layout(results=8, close=0, group_from=4))
for group in screen.groups:
    print(group.title, [entry.label for entry in group.entries])
```

`tekmor.by_type(entries)` does the same for what `search` and `open` give.

A menu that was made without types can get them when you load it: `Menu.load(path, type_field="kind")`.

## While someone types

Turn `typing` on while someone is still typing, and off when they press Enter. The last word may then be half a word:

```python
places.screen("oh", typing=True).results[0].label      # Ohio
places.search("work state te", typing=True)[0].label   # Texas
```

Names that begin with what was typed come first, before things that have the word elsewhere. Half a word says nothing about meaning yet, so until it is whole, the words before it decide that.

Misspelled words need no setting, typing or not. A word that nothing in the menu has counts as the closest one that is there:

```python
places.search("Oregn")[0].label                        # Oregon
places.screen("Oregn").corrected                       # {"oregn": "oregon"}
```

Show `screen.corrected` to people, such as "Showing results for oregon". A word that is right but not in your menu can be taken for one that is, and then they see why.

## Before anyone types

Fill the empty search box with what you know, and replace it with their words when they start:

```python
screen = menu.screen({"page": "party checklist", "person": "has two children"})    # most important first
screen = menu.screen("bake a cake")                                               # they typed
```

A word or two is enough. The names of the layers are up to you.

**When nothing fits.** `screen.matched` is false when nothing here shares a word with what was typed, and no earlier visit helps. The results are then guesses by meaning alone, so put `screen.menus` first. One shared word is enough to make it true.

## Open the menu for someone

`place` makes a longer start screen, of 20 lines at most unless you [set another length](#tune-it). It mixes likely items with the best branches, and its last line opens the whole menu.

```python
start = menu.place(tekmor.context(now="baking for a birthday", person="has two children"))

for option in start.menu.options:
    print(option.label, start.paths[option.id])    # the headings above it in the whole menu

print(start.confidence, start.reason)
```

`context` takes any names, the most important first. A plain string works too.

**Things nobody asked for.** `start.related` holds up to five items that serve the same need but are not what was asked for. Show them under their own heading. It needs a language model at `fit`, and is empty without one.

**With a language model's guess.** `place(context, seconds=2)` helps with contexts that take some thought. It asks the model, waits that long, and then goes by meaning alone. `seconds=None` waits as long as needed. In tests this put the right thing on the first screen 8 to 10 points more often. It never fails because of a model. The context then goes to that model, and it can describe a person.

## Browse and open

```python
heading = menu.screen("bake a cake").menus[0]
opened = menu.open(heading.id, "bake a cake", limit=5)

opened.items       # the best 5
opened.rest        # the others, for a line such as "25 more"
opened.headings    # the categories inside it, always all of them and in the same order
```

Without words or likes, things keep the order of the menu. Without a limit, all of them show.

- `menu.top` is the whole menu. `menu.top.options` holds its first level.
- `menu.path(item_id)` gives the headings above an item.
- `menu.beside(item_id)` gives what to show next to one item, in groups: similar ones, others with the same author, maker or purpose, and one each by similar authors.

```python
for group in menu.beside("thing-1", limit=3):
    print(group.title, [entry.label for entry in group.options])
```

## Choose how much to show

The defaults suit a search box with a short list below it. These are good starting points for other places. Try a few searches of your own on each.

### How many results

| Where | Layout | Why |
| --- | --- | --- |
| A box that opens under the search field, or a phone | The defaults: 3 to 5 results and up to 3 headings | It fits without scrolling, and the headings show what people did not think of |
| A page of results | `Layout(results=10, menus=5, close=0, group_from=6)` | There is room, and groups make ten lines quick to read. Ten results with five headings did as well as twenty results in our tests |
| Products with pictures, which people compare | `Layout(results=12, close=0)`, or more | A picture takes a glance, and people want to weigh several |
| A box to jump to a setting or a page they know | `Layout(results=5, menus=1)` | They know what they want, so the first line is nearly always it |
| Next to a menu that is always on the page | `Layout(menus=0)` | The same headings twice only take room |

- **Fewer results with headings beat a longer list.** With three headings beside 3 to 5 results, people came across something better 10 to 20 points more often than with 8 results.
- **Two headings find a known thing as often as three.** Show three when you want people to discover things.
- **`close=0` always fills the list.** Otherwise results after the third show only when they are close behind the first.
- **When `screen.matched` is false,** put the headings first, or show all of `menu.top`. The results are guesses then.

### Pages or sections

Decide what one result opens: a whole page, or a place on it.

- **One item for each page** when a page is about one thing, or fits on a screen or two. Start here, and make one for each thing that someone would want to open.
- **Also one for each section** when a page answers several questions, such as a manual, a policy or a long project page. Use the address as the ID, such as `/gravel#install`, and give the sections the same heading as their page.
- **Keep the page's own item too.** It has the name and the everyday words for the whole page. A section has only its own, so a broad word finds the page and not every part of it.

Then ask for more results and show the sections under their page, two or three each:

```python
docs = tekmor.fit([
    {"id": "/print", "name": "Print and scan", "text": "Send a file from your phone."},
    {"id": "/print#cost", "name": "What it costs", "text": "Ten cents a page to print, and scans are free."},
    {"id": "/print#phone", "name": "From your phone", "text": "Email a file to the printer."},
    {"id": "/rooms", "name": "Meeting rooms", "text": "Free rooms for groups of up to twelve."},
])
screen = docs.screen("print from my phone", tekmor.Layout(results=20, close=0, menus=0))
name_of = {item.id: item.name for item in docs.items}
pages_found = {}
for entry in screen.results:
    if entry.id not in screen.guesses:
        page, _, section = entry.id.partition("#")
        pages_found.setdefault(page, []).extend([entry.label] if section else [])
for page, sections in list(pages_found.items())[:6]:
    print(name_of[page], sections[:3])            # Print and scan ['From your phone', ...]
```

### A list in place, or a page for each heading

- **Open a heading in place** when it holds up to about twenty things and people are in the middle of something. They keep what they typed.
- **Give it a page of its own** when people will link to it or come back to it, when a search engine should find it, or when it holds more. With a `heading_field`, the ID of a heading stays the same as long as its words do, so it can go in the address.
- **Either way, show the best few first** with [`open(id, limit=5)`](#browse-and-open), and the others behind a line such as "25 more".

### A heading inside a heading

**Keep one level until a heading holds more than about 75 things.** In our tests people found more books in lists of up to 80 that stayed whole than in the same lists divided, and they passed over headings that only led to more headings. `menu.health().crowded` names the ones to divide.

With more than about 20 headings at the top, do the reverse, and put some of them together.

### Headings over groups of results

These say what the results are, such as "Forms" and "Events", and come from `type_field` with `group_from`.

- **Use them** when a list has six or more results of two or more types, and the type decides what someone picks.
- **Leave them out** for five results or fewer, and when nearly everything is the same type. Show `entry.type` beside the name instead. A heading over one line takes as much room as the line.

The headings of the menu say where to look, and the types what a thing is. "Get Help" is a heading, "Form" is a type.

## Your own search

Give the menu any function that takes the words and how many results are wanted, and returns item IDs, best first. It can call Elasticsearch, a database or a web API. This one needs a server of yours:

```python
import requests

def our_search(text: str, count: int) -> list[str]:
    reply = requests.get("https://example.com/search", params={"q": text, "size": count}, timeout=1)
    return [hit["id"] for hit in reply.json()["hits"]]

menu = tekmor.fit(items, search=our_search)      # or Menu.load(path, search=our_search)
menu.screen("whale hunting").more                # what yours found that Tekmor's did not
```

- Things both found are shown once, and the headings follow what is on the screen from either.
- IDs the menu does not have are skipped.
- Give your search a time limit. If it fails, the failure is logged and the screen opens without it.
- `Layout(more=4)` sets how many lines it gets. Otherwise it is 2. `Layout(results=0, more=10)` shows yours alone, with our menus around it.
- With several [layers](#before-anyone-types), yours gets the first one.
- If you have already searched, pass the IDs instead:

```python
menu.screen("drill", also=["thing-30", "thing-31"]).more
```

## A recommender's ranking

Tekmor finds things, and a recommender knows what someone likes. Give `likes` what yours says: a score for each item ID on any scale, or only the IDs, best first.

```python
scores = {"thing-48": 0.9, "thing-46": 0.7, "thing-1": 0.1}

menu.screen("cake", likes=scores)       # reorders results, and picks which menus show
menu.screen(None, likes=scores)         # with nothing typed it decides alone
menu.search("cake", likes=scores)
menu.open(heading.id, "cake", limit=5, likes=scores)
menu.place("baking for a birthday", likes=["thing-48", "thing-46"])
```

Some recommenders need to know where someone is. Then pass a function instead. It gets a `Spot` and returns either form:

```python
def for_this_basket(spot: tekmor.Spot) -> dict[str, float]:
    aisle = spot.path[-1].title if spot.path else None      # the categories that lead here
    return {key: scores.get(key, 0.0) for key in spot.items}    # call your model here, with the aisle

menu.open(heading.id, limit=5, likes=for_this_basket)
```

`spot.texts` holds what was typed, and `spot.items` the item IDs to put in order. What you know yourself, such as who it is and what is in the basket, goes in through your function, so Tekmor never sees it.

- **The recommender is yours to get right.** A good one puts what people want nearer. A bad one makes the menu worse than having none: in our tests, random scores cost a few points. Compare yours with no `likes` before you ship it.
- **One that only repeats what someone bought before** finds the next purchase best, and new things less often.
- **Pass as many scores as you have,** so that it can put everything in order.
- **The IDs must be text,** as in your items.
- **If your function fails,** the failure is logged and the menu opens without it. Scores passed directly that cannot be right raise an error.

## Only what someone may see

Pass the IDs of the items this person has access to, or a function that answers for one ID:

```python
mine = menu.seen_by(["thing-1", "thing-2", "thing-3", "thing-46", "thing-47"])
mine.screen("drill")      # and mine.search, mine.top, mine.place, mine.open, mine.beside, mine.path
```

Hidden items show in no result, menu or count, and a menu with nothing left in it is gone. Keep `mine` while the permissions hold, and make a new one when they change. A function must answer `True` or `False`. Anything else is an error, never a yes.

**Your app must still check access when an item is opened.** Headings are [written from the whole catalog](HOW_IT_WORKS.md#showing-only-what-someone-may-see-seen_by), so `fit` a separate menu for what is secret.

## Use a language model

Tekmor works without one, with rougher headings or [your own](#let-a-coding-agent-write-the-menu). With one, it describes every item, plans the categories from those descriptions, files the items and writes the headings. The scores are for menus made with one. These blocks need a model:

```python
# Claude, with the [claude] extra. Sign in with `ant auth login`, or set ANTHROPIC_API_KEY.
# ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
llm = tekmor.CachedModel(tekmor.ClaudeModel(), "replies.sqlite")
planner = tekmor.CachedModel(tekmor.ClaudeModel(effort="medium", max_tokens=16_000), "replies.sqlite")
menu = tekmor.fit(items, llm=llm, planner=planner)
```

```python
# Or anything that speaks the OpenAI chat format, such as Ollama, LM Studio or llama.cpp.
llm = tekmor.ServerModel("http://localhost:11434/v1", "qwen3")
menu = tekmor.fit(items, llm=llm, workers=2)
```

`planner` is optional. It is a more thoughtful model for the few calls that plan and check. Any object with a `name` and `complete(system, user, schema)` works as a model.

**Privacy.** Item text goes to the model you pass. So do the contexts you give `place` with `seconds`. With no model, or a local one, nothing leaves your machine.

**What it costs.** Only `fit`, `add`, `update` and `retrain` ask the model, and `place` with `seconds`.

- A `fit` takes about 200 calls for 300 groceries, 480 for 754 Census tables and 770 for 1,205 books.
- A `retrain` keeps every description. It asks the model to file items and check headings again, which takes about 60% as many calls as the first `fit`.
- `CachedModel` keeps every reply on disk. An interrupted `fit` picks up where it stopped and pays for nothing twice.
- `workers` is how many questions the model gets at once. The default is 16. Use 1 or 2 for a model on your own computer. `add`, `update` and `retrain` take it too.

**When it goes wrong.** If the model declines some items, they are filed by meaning instead. If it will not even plan how to describe the catalog, `fit` stops with that error. If it cannot be reached, `fit` and `retrain` stop with `ModelError`. `add` and `update` go on without a description, and the next `retrain` writes it.

## Use another embedder

The embedder turns text into vectors, for every search. There are three built in:

| Embedder | Extra | Download |
| --- | --- | --- |
| `small_embedder()`, the default | None | 30 MB, once |
| `words_embedder()` | None | Nothing. It goes by shared words |
| `sentence_embedder(file="vectors.sqlite")` | `[sentence]` | 90 MB, once. Searches a little better, and slower. Without a `file`, a large menu takes a minute to open |

Any object with a `name` and `vectors(texts)` works too. It must return one row of numbers for each text, as lists or as an array of NumPy or the like. `OwnEmbedder` makes one from a function, and keeps the vectors on disk when you pass a `file`. Tekmor scales them and remembers them while it runs. This toy only counts letters:

```python
def encode(texts: list[str]) -> list[list[int]]:
    return [[text.lower().count(letter) for letter in "abcdefghijklmnopqrstuvwxyz"] for text in texts]

letters = tekmor.OwnEmbedder("letters", encode)
toy = tekmor.fit(items, embedder=letters)
```

A menu remembers the name of its embedder, because vectors from two models cannot be compared.

## Other languages

Nothing in the engine needs English. Three things do by default, and you can replace each: the embedder, the language model, and a `Language` with the words, limits and labels. The built-in embedders that know meaning were trained on English, so bring your own. The one from the last section stands in for it here:

```python
welsh = tekmor.Language(
    "Welsh",
    words=tekmor.plain_words,                # or your own function from a text to its words
    note="Write everything in Welsh.",       # the models are told this every time
    heading_words=3,
    similar="Tebyg",                         # what is close to the item that is open
)
menu_cy = tekmor.fit(items, embedder=letters, language=welsh)      # and llm=, for headings in Welsh
menu_cy.save("welsh.tekmor.json")
menu_cy = tekmor.Menu.load("welsh.tekmor.json", embedder=letters, language=welsh)
```

The `note` tells the model which language to write in. A language without spaces between words needs a `words` function of its own. [Every setting](HOW_IT_WORKS.md#tekmorlanguagename-) is listed with its default.

Menus have been built this way in Japanese and Spanish.

## Tune it

The defaults are strong, and most apps never touch them. When yours has a reason to differ, name only what should change:

```python
menu.tune(tekmor.Tuning(visits=12, longest=10))    # past visits count for more, and shorter start screens
menu.tuning                                        # what is set now
menu.tune(tekmor.Tuning())                         # back to the defaults
```

It works at once, without a rebuild or a model, and it is saved with the menu. `fit` and `Menu.load` take a `tuning` too.

| You want | Set |
| --- | --- |
| Past visits to count for more, less, or nothing | `visits`: 8 is the default, 0 turns them off |
| Popular things to share the top, or new things to keep their chance | `split`: toward 1 every popular answer moves up, toward 0 only a clear favorite does |
| A few visits to be enough, or many to be needed | `caution`: lower for people you trust, higher for noisy traffic |
| Last season's visits to stop counting sooner | `remembered` |
| Your recommender to have more say | `likes` |
| Exact words to win over meaning, as with part numbers | `words` up, or `meaning` down |
| Every word to be taken as it is spelled | `spelling`: 0.85 is the default, 0 corrects nothing |
| A shorter start screen, or one with more things or more headings | `longest`, `things` |
| More, fewer or no suggestions | `suggestions`, `related` |
| Visits to change the menu sooner at a retrain | `people`, `share`, `way` |

[HOW_IT_WORKS](HOW_IT_WORKS.md#tekmortuning) lists them all. After a change, [score it](#try-it-and-score-it) on searches of your own:

```python
from tekmor import lab

cases = [lab.Case("shelf", "thing-10"), lab.Case("camping", "thing-16")]
before = lab.score(menu, cases)
menu.tune(tekmor.Tuning(words=6))
print(lab.score(menu, cases).against(before))
menu.tune(tekmor.Tuning())
```

How many results and headings a screen has is set with a [`Layout`](#search-with-menus-beside-it), and how big menus get with an `EffortModel` at `fit`.

## Save and load

```python
menu.save("catalog.tekmor.json")
menu = tekmor.Menu.load("catalog.tekmor.json")
```

The file is readable JSON, and Python and JavaScript read each other's. It holds the items, the menu, the descriptions and the recorded visits, with the words people typed. It is written whole or not at all, so a crash cannot leave half a menu.

Models, your own search, your own embedder and a `Language` are not saved. Pass `llm=`, `planner=`, `search=`, `embedder=` and `language=` again. The built-in embedders come back by themselves.

`load` checks the whole file, and raises `SavedMenuError` when something in it is wrong.

One menu can be read and changed from several threads. Readers never wait for a change.

## Add, update and remove

None of these ever makes a category.

```python
for filed in menu.add([{"id": "new-1", "name": "Belt sander", "text": "Sands floors and doors"}]):
    print(filed.item_id, filed.path, filed.fit)

menu.update([{"id": "new-1", "name": "Belt sander", "text": "Sands wooden floors"}])
menu.remove(["new-1"])
```

- **`add`** files each item in the category that suits it best. A `weak` fit is still filed, so nobody loses it.
- **`update`** leaves items where they are, and returns the entries that changed. Only those are described again, so you can pass the whole catalog. To change `variant_of`, remove the item and add it again.
- **IDs stay with their things.** What people opened is remembered by ID, so give a new thing a new one.
- **`remove`** drops categories that are left empty, and leaves short ones for `health` to report.

**To follow a whole catalog,** compare the IDs, then pass everything. Run this every night, or whenever something changes:

```python
catalog = [{"id": item.id, "name": item.name, "text": item.text, "fields": dict(item.fields)} for item in menu.items]

here, now = {item.id for item in menu.items}, {row["id"] for row in catalog}
menu.remove(here - now)
menu.update(row for row in catalog if row["id"] in here)
menu.add(row for row in catalog if row["id"] not in here)
```

[`examples/changing_catalog.py`](../examples/changing_catalog.py) does it with a saved menu.

`health` says how the menu is holding up:

```python
health = menu.health()
health.items        # how many items are in it
health.categories   # how many categories, on health.levels levels
health.repeated     # how many entries stand in more than one category
health.retrain      # whether a retrain is worth looking at
health.weak         # entries that do not suit their place well
health.crowded      # categories that have grown too long
health.thin         # categories with fewer than three options left
health.moved        # entries whose closest lookalikes have changed
health.same_name    # entries that share a name and a type, with nothing to tell them apart
health.unplaced     # with a heading_field, entries that stand under none of their headings
```

## Learn from visits

Tell the menu what people typed and which item they opened:

```python
menu.record(tekmor.Visit(chosen=(), found="thing-10", context="hang a picture"))       # searched
menu.record(tekmor.Visit(chosen=(heading.id,), found="thing-46"))                      # browsed
```

**What people open moves up at once.** `search`, `screen` and `place` rank that item higher for words like those, also after a retrain. One visit moves it a little, and more visits move it more. When people open different things for the same words, all of those move up. [Tune it](#tune-it) to make visits count for more or less. Visits without a `context` do not change what a search finds.

**`context` is saved in the menu file,** so leave out anything about the person.

**Where people look changes the menu at the next retrain.** `chosen` holds the IDs of the categories they opened, in order. Unless you set other numbers, when at least 20 people browsed to an item and a tenth of them or more, beyond luck, first looked in the same other category, the next `retrain()` puts it there too, if that saves more reading than it costs.

**Visits also correct the other ways to look,** such as by author. That is counted on your machine. `retrain(show_searches=True)` also lets the model read up to 40 of the searches people typed, which helps with catalogs it knows little about. Searches can be personal, so that is off unless you ask.

## Retrain

A retrain builds the menu again from the items it holds now. Nothing changes until you accept it.

```python
draft = menu.retrain()
changes = draft.diff()
changes.added, changes.removed, changes.renamed      # categories
changes.moved                                        # entries that get another home
changes.learned                                      # homes that visits earned

draft.accept()
menu.undo()        # goes back, until the next change
```

- `draft.top` is the new menu, to look through first.
- A category that keeps at least half of its items keeps its ID, so links to it go on working.
- If the menu changes while you look at a draft, `accept` raises an error. Retrain again.

**Lookalikes.** With a language model, one sentence of each description says what sets the item apart from its five closest lookalikes. Those rarely change. `health().moved` lists the items where they did, and `retrain(refresh_lookalikes=True)` writes that sentence again for them.

## Errors

Every error Tekmor raises about your catalog, a saved file or a model is a `tekmor.TekmorError`:

| Error | What happened |
| --- | --- |
| `CatalogError` | The items cannot be used, such as two with one ID, or there is no item or category with this ID |
| `SavedMenuError` | The file is damaged, has another format, or was made with another embedder or language |
| `ModelError` | The model could not be reached or did not answer |
| `RefusalError`, `TooLongError`, `ContextFullError`, `GarbledReplyError` | The model gave nothing usable. All four are a `ModelError`. Tekmor asks about fewer things at a time first, so apps rarely see them. A model of your own should raise the first three |

```python
try:
    menu.add([{"id": "thing-1", "text": "There is one already"}])
except tekmor.CatalogError as error:
    print(error)
```

A value of the wrong kind, such as a number where text belongs, raises Python's own `TypeError` or `ValueError`.

A failing search or recommender of yours raises nothing. Look for it in the log, under `tekmor`.

## Try it and score it

`tekmor.lab` has the parts of our own benchmark that are useful to anyone.

**Look around.** This builds a menu and lets you search and open headings in the terminal:

```bash
python -m tekmor.lab groceries                          # a sample
python -m tekmor.lab my-things.csv --menu mine.json     # your own, and keep the menu
```

A file of items needs the columns `id` and `text`. `name` and `variant_of` are used too, and any other column becomes one of the item's `fields`. A JSONL file, with one JSON object on each line, works as well.

**The samples.** `lab.catalog(name)` downloads one from its owner the first time and keeps it in `~/.cache/tekmor/samples`, or in the folder that `TEKMOR_DATA` names. Each owner has their own terms of use.

| Name | Things | From |
| --- | --- | --- |
| `groceries` | 300 | Part of Google's product categories |
| `census` | 754 | Tables of the American Community Survey |
| `books` | 1,205 | Project Gutenberg |
| `movies` | 1,500 | The CMU Movie Summary Corpus |
| `store` | 4,687 | All of Google's product categories, without adult products |

`.items` is what to give to `fit`, and `.human_menu` is the menu its owner made, to compare with.

**Score a menu.** A case is what someone types, and the IDs of the things that would do:

```python
from tekmor import lab

cases = [
    lab.Case("shelf", "thing-10"),
    lab.Case(typed=["camping", "sleep outside"], answers=["thing-16", "thing-23"], need="a night in the woods"),
]
result = lab.score(menu, cases)
print(result)
```

It says how often the right thing is the first result, any result, and on the screen or one click away. No model is asked. `lab.read_cases("searches.csv")` reads cases from a file with the columns `typed`, `answers` and perhaps `need`, with `|` between several. `lab.searches("groceries")` has ours, for every sample except the movies. Those are the ones Tekmor was tuned on.

[`examples/check_a_menu.py`](../examples/check_a_menu.py) does this for a whole menu: is everything in it, is anything out of place, and do searches find what they should?

**Compare two setups** on the same cases. The range shows what luck in the cases could explain:

```python
fewer = lab.score(menu, cases, layout=tekmor.Layout(menus=1))
print(fewer.against(result))
```

A menu that is built again comes out a little different, and that can matter more than the change you are testing. Build each way two or three times before you trust a small difference.

**Send simulated people** by passing a language model. This one costs money when the model does:

```python
llm = tekmor.CachedModel(tekmor.ClaudeModel(), "people.sqlite")
print(lab.score(menu, cases, llm=llm, people=50))
```

Each person has one `need`, types one search and looks around the screen, then looks for the same thing in the menu without typing. They see what a person would see, and give up after two wrong things. You also get what was found and how much they had to read. They are best at comparing one menu with another.

How Tekmor itself is scored is in [BENCHMARK](BENCHMARK.md), and the results are in [VERSIONS](VERSIONS.md).
