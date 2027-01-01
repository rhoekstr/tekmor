# How Tekmor works, and where to set it

The first half follows an item from your list to a screen. The second half lists every setting. For how to do something, with code, see the [guide](GUIDE.md). [PRD](PRD.md) says why things are this way, and [VERSIONS](VERSIONS.md) has the scores behind them.

## In short

- **A language model organizes the catalog once,** at `fit`. It is asked again only for new or changed items, and at a `retrain`.
- **Searching never asks a model.** A small embedding model and word matching run on your machine and take a few milliseconds.
- **Use improves it.** What people open moves up in search at once. Where people look changes the menu, but only at a `retrain` that you accept.

```
items ─► describe ─► build the menu ─► other ways to look ─► saved menu ─► search, screen, place
            LLM            LLM                 LLM                │               no LLM
                                                                  ▲
                                              visits ─► retrain ──┘
```

## Building the menu: `fit`

1. **Describe** (`describe.rs`). The model first decides which levels suit this catalog, from the broad area down to what the thing is. Then it describes every item on each level, says what sets it apart from its five closest lookalikes (`lookalikes.rs`), and writes searches by people who would be glad to find it. Names that do not say what a thing is are settled first (`unclear.rs`), and names that are too long get a short one (`names.rs`). Things are described 25 at a time, so a word that means something special in this catalog can fool the model: "Allocation of Age" counts guessed answers, not ages. So the model first sees the words that many names share, each with some of those names, and explains the ones that mislead (`glossary.rs`). Every later question about a thing explains the words in its name. Many catalogs need none.
2. **Choose what to split by** (`tree.rs`). Like a decision tree, each menu is split by the level that costs people the least effort. How many headings it gets also comes from that sum, not from a setting (`effort.rs`).
3. **File** (`filing.rs`). Things described alike stay together. The model plans categories only when a level has more values than fit in one menu.
4. **Write headings** (`titles.rs`), with all the neighbors in view. Items are then filed again from the headings alone. If more than 5% land elsewhere, the headings are written again and tested once more.
5. **Repair** (`misfits.rs`, `mend.rs`). Each heading is checked against what is under it. That and the test in step 4 show what is out of place. A repair is kept only when it leaves less of that.
6. **Leftovers** (`settle.rs`) are offered the closest categories anywhere in the menu. What still fits nowhere stands under its own name, or in "Other" when there are three or more.
7. **Main headings** (`editor.rs`) are read once more, all together. One that leaves out part of what it holds gets a wider one, such as "Income & Earnings".
8. **More homes** (`homes.rs`, `crowd.rs`). Simulated visitors go through the finished menu, two for each item. Each sees only the headings and one sentence about what they want, without its name, and opens the heading they would try first. An item is repeated in the list where a visitor ended up, if that is not its own. When both went astray, the first one counts. For items that no visitor went astray for, the model is asked whether at least one person in four would open another heading first. Then the model says how many people in ten would open each list first, and an item goes into every other list where that pays: the wrong turns it spares must cost more than one more line for everyone who opens the list. So there is no limit to the homes of an item, but a long list takes only what many people look for there.
9. **Other ways to look** (`wayfinder.rs`, `ways.rs`). See below.

Steps 2 to 5 repeat for each branch, from the top down. **Without a model,** items are grouped by meaning, headings are made from words the items share, leaving out little ones such as "you" (`Language.small`), and every item starts with one home.

### Headings that came with the catalog

With `fit(items, heading_field="heading")` steps 2 to 8 are left out, and the main menu is what that field says (`own.rs`). It is for headings that a coding agent or a person wrote.

- The headings stand as they are, in the order in which they first come up. Two that differ only in capitals are one.
- `>` leads to a heading inside another, and `|` to a second place for the same thing.
- A heading with fewer than three things gives way, and what it held goes one level up. At the top, what has no heading stands at the end, and from three things on under "Other".
- No other headings are made for the main menu. The other fields can still become ways to look, apart from the one in `type_field`.
- `add` files a thing under its heading when the menu has that. Otherwise it goes as near as there is, as a weak fit. `update` moves nothing. `retrain` reads the field again.
- `health().unplaced` lists the things that stand under none of their headings, and `health().crowded` every heading that would be better divided.
- The ID of a heading is made of its words, such as `menu:in:Games/Puzzles`, so it is the same at every `fit`.

### Effort

Everything is measured in lines read. Opening a menu costs 18, reading an option costs 1, and stepping back costs two openings. That makes menus of about 12 cheapest, and it is why a list of up to 74 things stays flat. A wrong heading costs more than one wasted opening, because people look around in there and often try another wrong one. At the top a menu is divided sooner, from 46 things on, because search shows headings beside its results. These numbers follow from the default costs, and change with `EffortModel`.

### Other ways to look

The main menu follows the kind of thing. Some people start elsewhere: from who made it, or what it is for. Each such way gets a branch, such as "Authors" or "Uses".

1. Candidates are your own `fields`, except `hint` and `category`, and the levels of the descriptions, except the first two, which the main menu is built from.
2. Code drops the ones that do not narrow things down. At least half of the items need a value, no heading may hold more than half of them, and there must be three headings of three.
3. The model is asked three times how many of 100 people would start each way. A way needs 10. Without a model, each field that is left counts as 25.
4. The model also writes the heading of the branch. Code refuses one that breaks the rules for headings or repeats one of the main menu, and then uses the name of the field or level. Without a model it is always that name. Tekmor adds no words of its own.
5. At a retrain, visits correct that number (`evidence.rs`). The model's answer counts as much as 50 visits.

Headings in these branches are values, not titles. Your own, such as an author's name, stand as they are. Those a model wrote have at most four words, and one that says nothing, such as "none", gets no heading.

The headings and the stretches of the alphabet are fixed when the menu is made. New items go under the ones that are there. An author with no heading stands in the alphabet as the books themselves until a retrain.

## Opening it: `search`, `screen` and `place`

**One ranking serves all three** (`place.rs`). An item's chance comes from closeness in meaning, shared words (`wordsearch.rs`), and what others opened after typing something similar (`memory.rs`). Something whose whole name was typed gets a lift of twice the weight of `words`, so that "Ohio" comes before "Ohio City". When there are several facts to go by, each counts for less than the one before it.

**A misspelled word counts as the one that was meant** (`spelling.rs`). When nothing in the menu has a word, the closest word that is there takes its place, for 0.85 of what it would count for, and the same goes for a misspelled name. The meaning moves about half of the way to that of the corrected text, so what was typed counts too. It must start with the same letter. One letter may be missing, extra, wrong or swapped with the next one, and two when the word has eight letters or more. Whole words are compared first, and then words without their endings, which may have one slip and need five letters. Words of fewer than four letters and numbers stay as they are. No list of words comes with Tekmor, so this works in any language with an alphabet. It also means that a word your list does not have can be taken for one it has, so `screen.corrected` says which words were replaced, and by what.

- **`search`** gives the best items as a list.
- **`screen`** (`layout.rs`) gives 3 to 5 results and up to 3 headings. The first three results always show, the others only when they are close behind the first. A heading is chosen for likely items that the results do not show, and counts for less the more there is under it. All ways of looking follow this one rule. When the words typed name an author, that author's heading gets more weight. Before anyone types, it takes what the app knows about them instead, such as their agency or the page they are on, so the screen is never blank. `screen.matched` is false when nothing shares a word with what was typed and no earlier visit helps.
- **While someone types** (`starts.rs`), `screen` and `search` also find the words and names that begin with what is there. A word that is only half there is left out of the meaning, because "oh" means nothing like Ohio. A word that is whole counts as in any search. Names that begin with everything typed get a lift of one to two times the weight of `words`, the more of the name is there, so they come before things that have the same word elsewhere. Without `typing`, nothing of this applies.
- **Guesses.** `screen.guesses` names the results that only fill the screen: no word in common, not even a misspelled one, no earlier visit, and less than `close` as likely as the first. When nothing fits, that is all of them.
- **`place`** opens a start screen for someone who may not have typed anything. It takes a description of the person and the moment, and mixes items and branches until another line would not save effort: at most 20 lines, the last being the whole menu. Only `place(context, seconds=…)` asks the model, to read contexts that take some thought (`reader.rs`).

When nothing in the catalog shares a word with what was typed, the results are doubtful, so the main branches get more weight.

`start.related` adds things that serve the same need but were not asked for (`discover.rs`). `beside(item)` gives what to show next to one item: similar ones, others that share its author, maker or purpose, under that author's name, and one each by similar authors, under the heading of that way. Similar means close in meaning. With an embedder that goes by words alone, it means sharing words, the rare ones counting most.

## Telling things apart: `type` and `detail`

An app can name the field that holds the type of each thing. Then `entry.type` has it on every screen, in every list and in the menu, and its words can be searched for.

Things that still share a name and a type get a `detail` (`apart.rs`), made in this order:

1. A value that other things have too, from `category` or another field, or the heading a thing stands under. People know those.
2. Two or three of them together, when one is not enough.
3. A value that only this thing has, such as a serial number.

What nothing tells apart is in `health().same_name`. All of this is worked out when a menu is opened, and again for each view, so a detail never speaks of something that is hidden. It changes no heading and no place in the menu.

## Putting what someone likes first: `likes` and `open`

Finding and liking are two questions. Tekmor answers the first, and a recommender of your own can answer the second (`likes.rs`). `screen`, `search`, `place` and `open` all take `likes`: a score for each item, a list of IDs, or a function that gives either.

- **Only the order of the scores counts.** Each item gets the share of the menu that scores lower, from 0 to 1. So any recommender fits, whatever its scale. Items without a score come last, and so do those scored minus infinity.
- **It is one more reason beside meaning, words and visits,** with a weight of 2 unless you [set another](#tekmortuning). That decides between things that fit about equally well, such as twenty kinds of milk. It does not bring up bread for someone who typed "milk".
- **With nothing typed it decides alone.** The results are what the person likes most, and the headings are the ones that save the most effort if they want something like it.
- **`open(category_id, context, limit, likes)`** puts the things in one category in order, by what was typed and by likes. Those past the limit are in `rest`, so nothing is lost. Without either, they keep the order of the menu.
- **Headings inside a category never move or drop out,** because people learn where they stand.
- **A function gets a `Spot`:** what was typed, the categories that lead here, and the IDs to put in order. It holds nothing about the person. For a view made with `seen_by`, it names only what that person may see.
- **A function that fails is left out,** and the failure is logged. Scores passed directly that cannot be right are an error.

**The menu is as good as the ranking it gets,** so check your recommender first. A bad one makes a menu worse than none.

**What a recommender knows decides whether it narrows people.** One that knows what goes together helps them find new things as well as familiar ones. One that only knows what they bought before is better for the next purchase, and worse for new things. For discovery, score familiar things lower.

Likes count for that one call and are never saved.

## Showing only what someone may see: `seen_by`

`menu.seen_by(can_see)` gives the same menu without the items a person may not see (`visible.rs`). Everything is worked out as if those items were not in the catalog, and nothing is filtered afterwards. So they show in no result, heading, count or suggestion, and do not affect the order of the others.

- A heading with nothing left under it is gone. One with a single thing left becomes that thing.
- The IDs of categories stay the same, so links work for everyone who can see something there.
- A group of variants that is named after a hidden item takes the name and the ID of the first one left.
- It fails closed. If the check fails, or answers anything but `True` or `False`, there is an error and nothing shows.
- A view follows the menu when that changes. When permissions change, make a new one.

**What a heading can hint at.** Headings and `entry.text` are written from the whole catalog, including items a person can't see. Show people `entry.label` or your own text, and `fit` a separate menu for what is secret. Your app must check permission when an item is opened.

Making a view and its first screen took about 1 millisecond on catalogs of 300 to 754 items, and about 11 on 4,687. After that, screens are as fast as ever.

## Learning from use: `record`

| What people do | What changes | When |
| --- | --- | --- |
| Type something and open an item | That item moves up for words like those | At once |
| Look for an item in another category first | The item gets a home there too. If it already had several, it gives up those where hardly anyone looks | At a retrain |
| Look by author, purpose or the like | That way gets a branch, or its headings count for more or less | At a retrain |

When people who type the same open different things, each of those things moves up. How much is set by [`split`](#tekmortuning), and how much visits count at all by `visits`.

A new home takes all of this (`habits.rs`):

- At least 20 people browsed to the item, or the number you set.
- At least a tenth of them looked first in that other category, and luck cannot explain it. That is 5 of 20 people, or 10 of 50.
- It saves more reading than one more line costs everyone who opens that category.

An item can earn several at once. It then gives up a home where fewer than a tenth looked. All of this is counted on the device. `draft.diff().learned` lists the new homes before you accept.

## Settings you can pass

They are shown as in Python. JavaScript has the same ones, written like `multipleHomes`. Only the default embedder differs: `wordsEmbedder()` there, so that a page downloads nothing.

### `tekmor.fit(items, ...)`

| Setting | Default | What it does |
| --- | --- | --- |
| `llm` | none | Describes and files the items, and reads contexts for `place` |
| `planner` | same as `llm` | A more thoughtful model for the few calls that plan levels and categories, write and check headings, place what is left over, and judge the ways people look. Without `llm` it is never asked |
| `embedder` | `small_embedder()` | Turns text into vectors. Used by every search too |
| `multiple_homes` | on | Gives items more homes where visitors played by the model look first, or where the model thinks enough people would. Saved with the menu: only a new `fit` changes it. Visits can add homes either way |
| `effort` | `EffortModel()` | What opening, reading and stepping back cost. Decides how big menus get |
| `search` | none | Your own search, shown beside ours |
| `heading_field` | none | The field with the heading each item goes under. These then are the main menu. Saved with the menu. See [Headings that came with the catalog](#headings-that-came-with-the-catalog) |
| `type_field` | none | The field that says what type of thing each item is. Saved with the menu, and `Menu.load` can set it too |
| `tuning` | `Tuning()` | How the menu ranks things, opens and learns. See below |
| `language` | English | The words, limits and labels of the catalog's language. Saved with the menu by name, so pass it again to `load` |
| `workers` | 16 | Questions the models get at once, together. Use 1 or 2 for a model on your own computer. 32 makes a large build about twice as fast, if your account allows that many |

`EffortModel(open_cost=18, read_cost=1, back_in_opens=2)` is saved with the menu.

### `tekmor.Tuning(...)`

The defaults did well on every catalog we tried, so most apps never need this. Name only what should differ. It can be passed to `fit` and `Menu.load`, and `menu.tune(...)` changes a menu that is running. It is saved with the menu, and only what differs from the default is written down (`tuning.rs`).

| Setting | Default | What it does |
| --- | --- | --- |
| **The order of things** | | |
| `meaning`, `words` | 15, 3 | Weight of closeness in meaning, and of words in common |
| `spelling` | 0.85 | What a word counts for that is close to one typed, when nothing has the one typed. 0 takes every word as it is |
| `visits` | 8 | Weight of what others opened. 0 leaves earlier visits out |
| `likes` | 2 | Weight of a recommender's ranking |
| `fade` | 0.4 | What each further layer of a context counts for, next to the one before it |
| `doubt` | 0.8 | How far to distrust meaning when no word matches |
| **What earlier visits say** | | |
| `split` | 0.5 | What several good answers to one search get. At 0 they divide the weight of `visits`. At 1 each one that is opened as often as the first gets all of it |
| `caution` | 2 | How many visits it takes before they count for much. It is a number of visits that opened nothing, added to every search |
| `alike` | 0.3 | How close in meaning two searches must be for one to say something about the other |
| `remembered` | 20,000 | The latest visits that count. Lower it when what people want changes quickly |
| **The start screen of `place`** | | |
| `shortest`, `longest` | 5, 20 | Its lines, with the last one, which opens the whole menu |
| `things` | 0.5 | Things against headings: 0 shows headings only, 1 things only. It counts for the headings of `screen` too |
| `trust` | 0.5 | Weight of the model's guess, when an app waits for it |
| `suggestions` | 5 | The most things in `start.related`. 0 turns them off |
| `related`, `copies` | 0.35, 0.85 | How close a suggestion must be to the need, and when two are so alike that only one shows |
| **What a retrain learns** | | |
| `people`, `share` | 20, 0.1 | How many must have browsed to an item, and the share of them who looked elsewhere first, before it gets a home there |
| `way` | 0.1 | The share of people another way to look needs to get a branch. Counts at `fit` too |
| `guess` | 50 | How many visits the model's guess at that share is worth |

`meaning`, `alike`, `related` and `copies` go by the scale of the embedder. Look at them first when you bring your own.

### `tekmor.Language(name, ...)`

Everything that depends on a language is here (`language.rs`), and in the embedder and the model you pass.

| Setting | Default | What it does |
| --- | --- | --- |
| `words` | `english_words` | Splits text into the words that a search compares. English ones lose their endings, and common ones are left out. `plain_words` only splits at spaces and signs. A language without spaces needs a function of your own |
| `note` | none | Added to everything the models are told. Without it, a model may write English headings for a catalog in another language |
| `heading_words`, `heading_letters` | 2, 24 | The most a heading may have. The models are told when it is not the default |
| `name_words`, `name_letters` | 4, 36 | The same for short names |
| `joining` | "and" | Words written as "&" |
| `vague`, `nothing`, `small` | English lists | Words that no heading may use, that mean there is no value, and that say nothing in a name |
| `similar`, `other`, `group`, `everything`, `closest` | "Similar", "Other", "Group {}", "Everything, by category", "Closest in meaning to: {}" | The few labels that Tekmor writes itself |

What the models are told is written in English, whatever the language.

### Each item

`id` and `text` are required. `name`, `fields` and `variant_of` are optional. `fields["category"]` settles a name that could mean two things, and `fields["hint"]` is shown after the name. Every other field may become a way to look. All of them are text.

### `menu.screen(context, tekmor.Layout(...))`

| Setting | Default | What it does |
| --- | --- | --- |
| `results` | 5 | The most results from Tekmor |
| `fewest` | 3 | Results that always show |
| `menus` | 3 | Headings |
| `above` | 1 | How far up to look for headings. 2 also offers the one above, for deep menus |
| `close` | 0.1 | When results past `fewest` show: at least this much as likely as the first |
| `more` | 2 with a search of your own | Lines for what yours found and ours did not |
| `group_from` | none | From this many things to pick on, they are in `screen.groups` too, by type |

### Other calls

| Call | Setting | Default | What it does |
| --- | --- | --- | --- |
| `Menu.load(path)` | `llm`, `planner`, `embedder`, `search`, `language` | none | Models and searches are not saved, so pass them again. In Python the built-in embedders come back by themselves |
| `place(context)` | `seconds` | 0 | How long to wait for the model. 0 does not ask it, `None` waits as long as it takes |
| `Menu.load(path)` | `tuning`, `type_field` | as saved | Take the place of what the menu was saved with |
| `screen`, `search` | `typing` | off | The last word may be half a word. Turn it on while someone types |
| `screen(context)` | `also` | none | IDs you already found, instead of calling your search |
| `screen`, `search`, `place`, `open` | `likes` | none | A recommender's scores, IDs in order, or a function that gives them for one `Spot` |
| `open(category_id)` | `context` | none | What was typed before it was opened |
| `open(category_id)` | `limit` | none | How many things to show first. The others are in `rest` |
| `seen_by(can_see)` | `can_see` | required | The IDs of the items someone may see, or a function that takes one ID and answers `True` or `False` |
| `search(text)` | `limit` | 20 | Number of results |
| `beside(item_id)` | `limit` | 5 | Items in each group |
| `retrain()` | `refresh_lookalikes` | off | Writes again what sets an item apart, for items whose lookalikes changed |
| `add()`, `update()`, `retrain()` | `workers` | 16 | As in `fit` |
| `retrain()` | `show_searches` | off | Lets the model read up to 40 searches people typed. They can be personal |

### Models

| Model | Settings and defaults |
| --- | --- |
| `ClaudeModel` | `model="claude-haiku-5-5"`, `effort="low"`, `max_tokens=12_000`, `client` |
| `ServerModel` | `url`, `model`, `key`, `seconds=120` for each try, `tries=3`, `max_tokens=12_000` |
| `CachedModel` | the model to wrap, and a file that keeps every reply |
| `small_embedder()` | `folder` for its two files |
| `words_embedder()` | none |
| `sentence_embedder()` | `cache` for the model's folder, `file` to keep vectors on disk |
| `OwnEmbedder` | `name`, `encode`, and `file` to keep vectors on disk |

## Settings in the code

These cannot be passed in. They are the hard rules, and values that belong to how the method works. They were chosen by testing. Each has a name in the file shown, with a note on why. The files are in `crates/tekmor/src`. After changing one, score it again.

| What it decides | Where | Now |
| --- | --- | --- |
| **Hard rules** | | |
| Fewest things in a category | `menu.rs` `MIN_CATEGORY_SIZE` | 3 |
| Most categories in one menu | `menu.rs` `LARGEST_MENU` | 20 |
| Lists that are never divided | `effort.rs` `SMALLEST_MENU` | 5 things or fewer |
| How often someone is taken to pick a wrong heading, when menu sizes are chosen | `effort.rs` `miss_rate` | 1/5 |
| Openings, each with a step back, that one wrong heading costs | `effort.rs` `lost` | 2.9 |
| Whether another home pays for itself | `effort.rs` `pays` | Wrong turns spared must cost more than the lines added |
| **Words that mislead** | | |
| Names that must share a word before it is asked about | `glossary.rs` `SHARE`, `FEWEST` | 1/50 of them, and at least 5 |
| Words asked about at most, and names shown with each | `glossary.rs` `WORDS`, `SHOWN` | 90, 8 |
| Times the model is asked. Every answer must list the word | `glossary.rs` `READINGS` | 3 |
| **Homes that visits earn** | | |
| How sure to be that it is not luck | `habits.rs` `CERTAINTY` | 1.96, which is 95% |
| **Ways to look** | | |
| Times the model is asked | `wayfinder.rs` `ASKED` | 3 |
| Share assumed for a field without a model | `wayfinder.rs` `UNASKED` | 1/4 |
| Searches a model may read, when the app allows it | `build.rs` `SEARCHES` | 40 |
| Lines in one stretch of the alphabet, about | `ways.rs` `COMFORTABLE` | 14 |
| **Search and screens** | | |
| Choices after which a person is taken to have given up | `place.rs` `MOVES` | 15 |
| Letters a word needs for one slip, for two, and for one while it is half typed or without its ending | `spelling.rs` `ONE`, `TWO`, `PART` | 4, 8, 5 |
| How far the meaning moves to that of the corrected text, times `spelling` | `place.rs` `RESPELLED` | 0.6 |
| Words of one search that may be misspelled | `place.rs` `MISSPELLED` | 10 |
| How sure visits must be to count as a match when no word matches | `place.rs` `SURE` | 0.5 |
| Questions that may wait on the model at once | `host.py` and `host.js` `WAITING` | 8 |
| Items that choose the headings | `layout.rs` `BEYOND` | 50 |
| Lines for an app's own search, unless told otherwise | `layout.rs` `EXTRA` | 2 |
| What a result still counts for in choosing headings | `layout.rs` `SEEN` | 1/10 |
| **Quality checks while building** | | |
| Items that may stray before headings are rewritten | `fit.rs` `STRAYS_ALLOWED` | 5% |
| Tries at a valid heading | `titles.rs` `TRIES` | 3 |
| Without a model: room for a lopsided category, pull of the headings, and rounds | `fit.rs` `SLACK`, `PULL`, `ROUNDS` | 1.6, 0.5, 3 |
| Extra headings a full menu may get | `mend.rs` `SPARE` | 2 |
| **Health** | | |
| Weak fits before a retrain is suggested | `health.rs` `WEAK_SHARE` | 5% |
| New lookalikes, out of five, before an item counts as moved | `lookalikes.rs` `MOVED` | 2 |

What the models are told is in `crates/tekmor/src/prompts`, and the shape of each reply is in the module that asks. Changing one asks the model again for everything that uses it, because replies are kept by the exact text of the question.

The benchmark has its own: `tekmor_bench/ready.py` picks its models, `score.py` the screens it compares, and `spend.py` holds the spending cap of $85 for the whole project.

## Where things are

The core is written in Rust, in `crates/tekmor`. It never calls anything itself: it says what it needs, such as a model's reply or your search's results, and goes on when that is there. The packages for Python and JavaScript answer it, so both give the same menus with the same embedder.

| Job | Files in `crates/tekmor/src` |
| --- | --- |
| What the packages call | `api.rs` and `engine.rs`, with `changes.rs` for adding, updating and removing, `retrain.rs`, `draft.rs` and `health.rs`. `desk.rs` is where the core asks for what it needs |
| Building a menu | `build.rs` puts the steps above together. `fit.rs` divides the entries, one menu at a time, with `tree.rs`, `split.rs`, `filing.rs` and `titles.rs`. `misfits.rs`, `mend.rs`, `settle.rs` and `editor.rs` repair it, and `homes.rs` and `crowd.rs` add homes |
| Changing one that exists | `branches.rs` reads and refills categories, and keeps their IDs at a retrain |
| Other ways to look | `wayfinder.rs` finds them, `ways.rs` builds their branches, `evidence.rs` counts what visits say |
| Opening it | `engine.rs` holds what is worked out from a menu: `place.rs`, `layout.rs`, `signposts.rs`, `discover.rs`, and `reader.rs` for contexts that a model reads. `wordsearch.rs` and `stem.rs` compare words, and `spelling.rs` corrects them. `likes.rs` uses what a recommender says. `visible.rs` makes one person's part of it |
| Learning from visits | `memory.rs` for what people open, `habits.rs` for where they look, `evidence.rs` for the ways they look |
| Asking models | `asking.rs` asks the questions and checks the replies. `prompts/` has what the models are told |
| Describing the items | `describe.rs`, with `glossary.rs`, `unclear.rs`, `lookalikes.rs` and `names.rs` |
| Turning text into vectors | `embed.rs`, with `pieces.rs` for the small model |
| What everything is made of | `language.rs`, `items.rs`, `menu.rs`, `described.rs`, `visits.rs`, `vectors.rs`, `effort.rs`, `tuning.rs`, `state.rs` |
| Files and input from outside | `saved.rs` checks a whole menu when it is loaded, and `catalog.rs` the items |

| Package | Files |
| --- | --- |
| Python, in `src/tekmor` | `api.py` and `view.py` are what an app calls. `host.py` answers the core, with the models in `models.py` and `embedders.py`. `lab/` has the public catalogs, the simulated people and the scores. `crates/python` ties it to the core |
| JavaScript, in `js/src` | `menu.js` is what an app calls. `host.js` answers the core, with `models.js` and `embedders.js`. `core.js` loads the compiled core and talks to it. `crates/js` is the other side |
