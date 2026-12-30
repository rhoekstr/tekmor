# Tekmor: product requirements

**Status:** 1.0.0 is the first full version. Building menus, opening them and learning from visits all work. Section 11 says what is left.
**Owner:** Robert Hoekstra, awryLabs
**Read next:** [HOW_IT_WORKS](HOW_IT_WORKS.md) for the method and its settings, [BENCHMARK](BENCHMARK.md) for how it is scored, [VERSIONS](VERSIONS.md) for the scores.

This says what Tekmor must do and what was decided. It does not repeat how the code does it.

Items marked **(default)** were chosen while writing this, not by Robert. Follow them, and change them freely if he says so.

## 1. What it is

Tekmor takes a list of things with descriptions and builds a layered menu that people can find things in. Give it a sentence about who is looking and what they are doing, and it opens the menu at the best place for them.

It is a general library, not a feature of one app. The first users are two apps of our own, one for performance measures and one for habits. It has to work as well for a grocery list.

The name is Greek: a *tekmor* is a fixed sign or goal that you steer by.

**The claim to prove:** search results with a Tekmor menu beneath them find what search alone misses, without slowing down what search already finds. Search is part of Tekmor, not its rival (Robert, December 24, 2026). The menu must also beat the same LLM simply asked to organize the list. Section 10 says how far both are met.

**What matters most, in order**
1. People find things faster, measured against a plain LLM and not assumed.
2. The menu changes only when someone asks for a retrain.
3. It explains itself: why an item is here, why a person was started there.
4. It works with any LLM, with a small local one, or with none. Searching never needs one.
5. **People discover things.** Someone who types "poverty" should also come across the income inequality index, because their search only holds the words they already know. A menu that finds what was asked for and nothing else has done half the job.
6. It fits in a real app. Headings are one or two words. Names are four at most.

**Not in scope for version 1:** a finished menu component for apps, hosting, accounts, automatic retraining, support for any one language besides English (the engine takes the words, limits and labels of any), learning a separate menu for each person, a recommender (an app plugs in its own, and Tekmor orders by it), deciding who may see what (the app says so, and Tekmor shows only that).

## 2. Words used here

| Word | Meaning |
| --- | --- |
| Item | One thing in the catalog: an ID, a name, a description, optional fields |
| Menu | The list of options shown at one level |
| Category | An option that opens another menu |
| Goal | What a person is trying to find, in their words |
| Effort | The cost of finding it: options read, menus opened, steps back |
| Context | Free text describing the person and the moment |

## 3. How it is used

The README lists every call, and [GUIDE](GUIDE.md) shows how to use them. These rules hold for all of them:

- **Only `fit` and an accepted `retrain` create or change categories.** `add` never does. `remove` only drops ones left empty **(default)**.
- **Only `fit`, `add`, `update` and `retrain` use an LLM,** and all work without one. `place` asks one only when given `seconds`.
- **Apps bring their own search if they want one.** `fit` and `Menu.load` take any function, and `screen` shows what it finds beside ours. Tekmor buys into no search engine (Robert, December 25, 2026).
- **Nobody is offered what they may not see.** The app says which items a person may see, and `seen_by` gives the menu as if there were no others: no hidden results, and no menus that turn out to be empty (Robert, December 25, 2026).

**Items.** `id` and `text` are required. `name`, `fields` (type, owner, year) and `variant_of` are optional. A `category` field settles bare names that could be two things, and is ignored for clear ones. An official name is never rewritten. When it is longer than four words, the menu shows a short name written by the LLM, and the official one is kept beside it for the app to show on the item itself.

**Variants (default).** Items that share a `variant_of` value appear as one entry with a picker inside it. Without this, near-copies fill whole menus. The Census publishes "Sex by Age" and then the same table again for each race group, and an app for measures will have the same one for many agencies and years.

## 4. Building the menu

### Hard rules
- No category holds one or two items. The minimum is three. Between retrains, removals may leave fewer.
- No level exists unless it lowers effort. A short list stays a flat list.
- Every item is in the menu. None are lost, invented or renamed.
- Every item has a home that its heading honestly covers. The more similar items there are, the more exact the heading. Things that fit under no heading stand in the menu by their own name, or in "Other" when there are three or more. Only code may add "Other".
- A heading has one or two words and at most 24 characters. "&" does not count as a word. The LLM may not write "Other" and the like.
- In the branches for other ways of looking, headings are values. The owner's own, such as an author's name, stand as they are. Those the LLM wrote have at most four words.
- A shown name has at most four words and 36 characters. If the LLM cannot write a good one, the official name stays.
- These rules are enforced in code, never left to a prompt.

### Effort
For a goal, effort is the sum over the path of:

`cost to open a menu + options read + cost of each step back`

Starting values **(default)**: opening a menu costs as much as reading 18 options, and a step back costs twice an opening. They should be replaced by values fitted from real timings once people have used it.

**How many options per level** is an output of this, not a setting. The best size *n* solves `n × (ln n − 1) = open cost ÷ read cost`:

| Opening a menu costs as much as reading | Best menu size |
| --- | --- |
| 9 options | 8 |
| 18 options | 12 |
| 28 options | 16 |
| 40 options | 20 |

A menu gets at most 20 categories. The research leans wider than 5 to 7. In Larson and Czerwinski's 1998 web study, more depth hurt, and a middle condition beat the broadest one [1].

### Multiple homes
Two homes are natural for some things, and three or four for a few. The LLM plays visitors who see only the headings, and an item is repeated where they look for it first. For the others it judges whether one person in four would look elsewhere. Visits by real people add what both missed. Both together did best, so both are on **(Robert, December 25, 2026)**. There is no limit: each further home has to spare more steps than it costs **(Robert, December 25, 2026)**. Without an LLM every item starts with one, because second homes chosen by closeness alone helped nowhere.

### Discovery
The LLM writes a few short searches for each item, by people who would be glad to find it but would not think to ask for it. `place` compares what was typed with those, and offers up to five more things.

### Ways of looking
People look for the same thing in several ways: by the kind of thing it is, by who made it, by what it is for. The main menu follows the kind. Every other way that people of this catalog really use gets a branch of its own, and its headings compete for the same places on a screen by the same rule. Nothing in the code knows what an author is (Robert, December 25, 2026).

- The LLM judges which ways those are, code drops the ones that do not narrow things down, and visits correct both.
- An app may let the LLM read some of the searches. It is off by default, because they can be personal.
- Headings, and the stretches of the alphabet, are fixed until a retrain.

## 5. Opening it

In a catalog of thousands, a person should see a few lines and not a list.

**A search screen** has 3 to 5 results and 1 to 3 menus, because people do not scroll (Robert, December 25, 2026).

**Before anyone types,** the same screen can be filled with a word or two about them, such as their agency or where they are in the app. What they type then replaces it (Robert, December 25, 2026).

**What someone likes comes first.** A recommender is about order: of search results, of the menus around them, and of the things in a category. An app plugs in its own. A long category can show its best few with the rest behind a line, and the recommender may be told which categories lead there (Robert, December 25, 2026). Headings inside a category keep their place **(default)**.

**A start screen,** from `place`, is longer and mixes items with branches. The app describes the person and the moment, in layers of plain text, most important first:

```python
context = tekmor.context(
    now="Editing a FY27 grant milestone about rural clinics",
    typed="something on wait times",
    person="Program analyst, regional office",
    history="Opened three access-to-care measures this week",
)
```

- Every layer is optional, and an app can invent its own names. A plain string works just as well.
- Tekmor knows nothing about roles, offices or history. It only reads the description.
- A clear context opens deep in one branch. A vague one stays near the top. A context with two meanings opens two branches.
- The last line always opens the whole menu.
- It says how sure it is, and why in one sentence.
- A menu never rearranges itself after it is shown.

**No LLM unless asked for (default).** A call for each search would cost money every time, and an outline of a large catalog is a long prompt. With `seconds`, the LLM guesses what the person wants, and that is blended with closeness in meaning. It may only name branches it was shown. Text inside a context or item is information to weigh, never an instruction.

**Privacy:** the context can describe a person, and it goes to whichever model the app chose. Tekmor stores no context unless `record` is told to. The guide says this plainly.

## 6. Living with a catalog

**Adding.** `add` files each item into the best existing category and reports `strong` or `weak` fit. A weak fit is still filed, so nobody loses it. Tekmor never holds items back and never starts a category by itself.

**Between retrains (default)** menus may grow past their ideal size, and removals may leave a category with two items. The menu stays as people know it, and `health` lists the strain.

**Retraining** is started by a person and works on a copy.
- It shows a diff: categories added, removed, renamed; items moved.
- A category that keeps at least half its items keeps its ID, so links survive **(default)**.
- Nothing changes until `accept`, and the last version can be restored until the next change.
- Descriptions are kept. `refresh_lookalikes=True` writes again what sets an item apart, but only for items with two or more new lookalikes out of five **(default)**. It is off unless asked for, because lookalikes rarely change (Robert, December 25, 2026).

## 7. Learning from people

`record` stores a visit: the menus someone opened, the item they ended at, and what they typed.

- **What others opened moves up** for words like those. It works from the first visit, but cautiously.
- **An item earns a home where people look for it.** At least 20 people must have browsed to it, at least a tenth of them must have looked first in that same other menu, and luck must not explain it. The bar was a third and is now a tenth, for adding a home and for replacing one (Robert, December 25, 2026). A few people looking in the wrong place change nothing.
- **The ways people look are counted** from the same visits.
- Menus change only at a retrain, and `diff().learned` lists the new homes before anything is accepted.

True for whatever learns next:
- It counts only if it predicts visits it has not seen better than the starting guess. Boosted trees did not.
- It is shared across everyone in an app, not per person **(default)**.
- Real use rarely says what the goal was. The item finally opened stands in for it.

## 8. Models

Any object with a `name` and `complete(system, user, schema)` works as an LLM, and any with a `name` and `vectors(texts)` as an embedder. Nothing Tekmor ships may depend on one provider.

- **Development** uses Claude Haiku 5.5 to build and to play the people, under a spending cap.
- **A check by another company's model** has not been done, and no model is chosen. 1.0.0 is released without it.
- **Every reply is kept on disk,** so a rerun costs nothing and a stopped `fit` picks up where it was.
- **A `fit` takes** about 200 calls for 300 groceries, 480 for 754 Census tables and 770 for 1,205 books. A retrain asks only the ones that build the menu, about 60% of that.
- **Embeddings** come from a small static model that the core reads by itself, `potion-base-8M` **(default)** [4].

**Apple's models are out for now.** Version 27.0.1 of macOS has no `pcc`, the larger one, and the small one was too slow to play the people. Look again after an update. Others report [2][3] that `pcc` answers only if `fm serve` was started from Terminal.app and gives an error 503 otherwise, that its window is 32,768 tokens, that `max_tokens` is ignored, and that a refusal can arrive as an error 500.

## 9. Languages

The whole library is one core in Rust, for Python and JavaScript alike (Robert, December 29, 2026). A catalog that changes all the time needs quick retraining, and apps in other languages should get the same menus.

- **The core never calls anything itself.** It asks the package around it for a model's reply, vectors, an app's own search or a recommender's scores. So each of these can be written in the app's own language.
- **Same input, same menu,** in every language. A test compares them.
- **People install it ready made,** without Rust: for Mac, Windows and Linux in Python, and as one package for Node and browsers in JavaScript.
- **A browser downloads nothing extra by default.** Search by words works at once, and an app may add the 30 MB model for search by meaning.

## 10. Proof

`docs/BENCHMARK.md` has the method. **The benchmark is how the algorithm gets better, not a test of whether to build it** (Robert, December 24, 2026).

| Part | Mark to beat | Target | So far |
| --- | --- | --- | --- |
| Search with a menu | The same search alone, with the same descriptors | More items found, with the 95% interval above zero, and no more than 5% extra effort on goals that search alone finds **(default)** | Better for discovery on all four catalogs. No better than 8 results for a known item, for more effort |
| Menu | The plain-LLM menu, on each catalog | 10% less effort, with the 95% interval above zero, and no fewer items found (within 2 points) | Met for browsing on the Census and Books, with 18% and a third less effort. Level on Groceries and after a search, against a rival with a lot of handling of its own |
| Placement | The same LLM asked "where should this person start?", on the same menu | The same | Tried on tuning contexts only, and VERSIONS has no result |
| People | The plain-LLM menu | The same direction as the simulated finders | Not started |

- Work on tuning goals. Held-out goals are scored only for a numbered version, and each look is logged, so a gain is real and not fitted to our own test.
- Report every version against the marks, including the ones that lose.

## 11. What is left

Robert ended testing for this release on December 26, 2026. These stay open:

- **Held-out goals.** 1.0.0 was not scored on them. The Census, Books and Store walks have not been looked at, so they can still test a later version.
- **The first two tables in VERSIONS,** on discovery and on finding a known item, scored again with the code as it is now. The Store also has to be built again, and compared with a plain LLM's menu.
- **People.** A browser page and about 30 testers, to check the simulated ones.
- **Not built:** locks on categories, retraining one branch, titles for different audiences, the number of calls before a `fit`, and the add-a-department test.
- **Release (default):** public repository, then PyPI and npm as `tekmor`, then our own apps. The license is Apache 2.0, chosen by Robert to match Kindling and Gravel. `reference/` comes from another, private repository, so it is gitignored and never enters the history.

## 12. Quality bar

| What | Target |
| --- | --- |
| Hard rules | 0 violations across every benchmark run |
| Same input, same cached replies | Same menu, byte for byte |
| `place` without an LLM, 5,000 items | Under 20 ms on the Mac mini |
| `seen_by` with a first screen, 5,000 items | Under 100 ms, once for each person |
| `add` one item | Under 20 ms, embedding included |
| Largest catalog for version 1 | 10,000 items |
| Offline | Everything runs with the network off when no hosted model is set |
| Tests | Run without a model or a network |

Speed targets are **(default)**.

## 13. Risks

| Risk | What we do |
| --- | --- |
| A simulated finder is not a person | The people test checks them |
| The LLM grades its own work | Haiku builds and judges for now. A check found no sign that it favors its own menus |
| The LLM has memorized the catalog | One test catalog is written from scratch, so no model has seen it. It has not been scored yet |
| Titles drift from official meaning | Official names are never rewritten |

## 14. Open questions for Robert

1. Which paid API for the outside check? Not Anthropic, because Claude writes the test goals.
2. Who could be the 30 testers, and can any be federal analysts for the Census catalog?
3. In an app that many agencies share, who may accept a retrain: one administrator or each agency for its own branch?

## Sources

1. Larson and Czerwinski, 1998, Microsoft Research: https://www.microsoft.com/en-us/research/publication/web-page-design-implications-memory-structure-scent-information-retrieval/
2. PCC through `fm serve`, measured: https://github.com/microsoft/FreeHand/issues/206
3. Local models on macOS 27: https://flaviocopes.com/macos-local-ai/
4. `model2vec-rs`: https://docs.rs/crate/model2vec-rs
