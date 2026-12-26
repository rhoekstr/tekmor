# The Tekmor benchmark

**Question:** do people find and discover more with a Tekmor menu beside the results than with the same search alone? And is that menu better than one from an LLM that is simply asked for it?

The benchmark is how the algorithm gets better, not a gate. [VERSIONS](VERSIONS.md) has the scores.

**What it cannot say.** The people are simulated, by Claude Haiku, which also builds the menus. The checks that would settle this have not been done for 1.0.0: real people, a model from another company as the judge, and the held-out goals of Census, Books and Store.

## 1. Catalogs

| Catalog | Size | Why it is here | Human menu to compare |
| --- | --- | --- | --- |
| Groceries | 300, sampled | Small and familiar. A plain LLM should do well | Google's own category tree |
| Store | 4,687 | Large and familiar | Google's own category tree |
| Movies | 1,500 plots | No single right answer. Meant to test multiple homes. Not scored now | Genres |
| Books | 1,205 | A real library catalog, from Project Gutenberg. People want the same subject and the same author | Gutenberg's 67 categories, where a book can be in several |
| Census ACS | 1,199 tables, 754 entries once race groups are combined | The real job: "which ACS table do I need?" | Subject codes in the table numbers |
| Unfamiliar | 400 | Written from scratch, so no model has memorized it. Not scored yet | None |

**Where they come from**
- **Groceries and Store:** the end categories in Google's product taxonomy, using only the last part of each name. It holds 5,595 categories up to seven levels deep, and the tree above them is the human menu. Groceries is a sample of the food and household part. Store leaves out Google's 32 adult categories, because these tests are public.
- **Movies:** a sample of the CMU Movie Summary Corpus, 42,306 plots under a Creative Commons share-alike license.
- **Census ACS:** the 2024 five-year detailed table list, https://api.census.gov/data/2024/acs/acs5/groups.html. Set `variant_of` for tables repeated by race group. Tekmor organizes the tables. The variables inside each table already have the Census Bureau's own structure, so leave it alone. The data calls need a free Census key.
- **Unfamiliar:** measures for an invented agency with an invented mission, in `benchmark/unfamiliar.csv`. Claude drafted it, and Robert is to edit it by hand before it is used.

Instacart is not a catalog here, because its terms allow non-commercial use only. Only `score_likes` reads its baskets, from a copy that you download yourself. Download scripts go in the repository, and the data does not.

### The files

Everything written for the tests is in `benchmark/`, one file for each catalog and one JSON object on each line.

| Folder | Each line | Written by |
| --- | --- | --- |
| `goals/` | `goal`, `answers` with the item it was written for first, `split`, and `for_people` on the 40 meant for them | `write_goals` |
| `searches/` | `goal`, `answers`, `split`, the kind of `person`, and the words they `typed` | `write_searches` |
| `contexts/` | `kind`, `layers`, `wants` and `split` | `write_contexts` |
| `discovery/` | what someone `typed`, what they really `cares_about`, and what would serve them `better` | by hand, with Claude |

`split` is `tuning` or `held-out`. Haiku wrote every line that names no `author`. Claude Opus wrote the 200 that do.

## 2. Goals

A goal is what someone wants, in their words, without the item's own words. For the ACS table on commuting: "how long it takes people to get to their jobs".

- Scores come from Groceries, Census, Books and Store. While the method was changing, most runs with a model used only Groceries and Census, to save cost. Movies has no current menu, and Unfamiliar waits for Robert's edits.
- Store, Movies and Census each have 500 held-out goals and 215 for tuning. An item may have more than one goal, and the bootstrap then draws by item.
- Groceries and Unfamiliar: every item once, split 30% for tuning and 70% held out. For 19 of the 300 groceries no fair goal could be written, so there are 87 and 194.
- 40 per catalog for people.
- Haiku wrote one goal for each item drawn at random. A second pass saw the goal beside similar items, without being told the answer, and had to pick the right one. A third looked at each extra answer alone.
- Claude writes the tests, and Claude Haiku also builds the menus. A builder from another company has yet to confirm any win.
- Reject a goal that shares a distinctive word with the item name. A word found in at least 5% of the catalog's names is not distinctive, because it points to no one item **(default)**. Census goals may also use the ordinary names of racial and ethnic groups **(default)**.
- A person reads all of the 40, and a sample of 50 from the rest.
- A goal may have several right answers. List them.
- Work on tuning goals. Score held-out goals only for a numbered version, and log each look in [VERSIONS](VERSIONS.md).

## 3. What a menu is compared with

| Compared with | Built? |
| --- | --- |
| The same search alone, 5 results and 8 | Yes. This is the mark |
| The catalog's own menu, made by people | Yes |
| Tekmor without an LLM | Yes, through the library |
| **A plain LLM, best effort:** draft, criticize, revise, twice over | Yes, `plain_llm.py`. This is the real bar for the menu |
| Toponymy, an existing topic tree | No |

Tekmor and the plain LLM get the same limits (menu size, three or more in a category, every item placed), the same model, short names, descriptions and search. The plain LLM makes fewer calls than Tekmor, because more drafts were not tried. If its menu drops or repeats items, report that, then repair it in code so its score is not a cheap loss.

## 4. What a starting place is compared with

Everyone starts from **the same Tekmor menu** and gets 20 lines, so only the choice of lines differs: search alone, a plain LLM that sees the outline and the context, Tekmor, and Tekmor with an LLM reading the context. The short `screen`, filled with the same context, is scored beside them. Tekmor against the plain LLM matters most.

**Contexts.** 300 each for Groceries, Movies, Census and Store, in equal parts:

| Kind | Example, Census |
| --- | --- |
| Clear | "Needs the median rent by county" |
| Vague | "Working on a housing report" |
| Two meanings | "Something about work and disability" |
| Layered | Role, office, recent history and current screen, no request typed |
| Misleading history | Recent history points one way, the current task another |

Report each kind separately. An average would hide where the win comes from.

Each context was written by Haiku from a goal of the same split, so there is a known item to reach. "Two meanings" has two goals, and both are scored. A second pass that knew neither the goal nor the kind had to agree that the context behaves as its kind should.

## 5. Finders

A finder gets a goal and one menu at a time. It sees only what a person would see. It picks an option or steps back, and gives up after 15 moves.

| Finder | Role |
| --- | --- |
| Claude Haiku 5.5, without thinking | The simulated finder behind every score, unless a line says otherwise |
| Apple `pcc` | To be looked at again once a macOS update has it |
| A model from another company, not Anthropic | Not done yet |
| People | The check on all the others. Not done yet |

**The builder never judges, with one exception for now:** Haiku builds and also plays the people, because Apple's model was too slow. It was checked first, and did not favor its own menus more than Apple's did. An outside judge has not scored them.

Menus are built and searched with the same sentence embedding model. An app that uses the small default model does a little worse on most catalogs.

Shuffle the order of options for every goal, so position does not decide it.

**How a walk is counted (default)**
- Reading is charged once, when a menu is opened. A step back does not charge for reading again.
- Opening the wrong item shows it is wrong. That costs one step back, and uses two moves.
- An option that was tried is not offered again.
- People stop trying items on a screen after two wrong ones. This may favor menus, so the people test decides.
- A goal the model refuses to play is left out for every menu, and the number left out is printed.
- A goal nobody reaches costs 15 openings of a best-size menu, or what was really spent if that is more.
- Search is scored as one flat menu of 5 results, and of 8, as many lines as a whole screen. The same finder walks it. Typing is not charged.
- The finder reads at most 60 options at once. Longer menus are read in chunks, then the picks are compared. Every option is still charged.
- Movies show the start of the plot beside the title, in every menu, because a title alone does not say what a film is about.

## 6. What is measured

| Measure | Meaning |
| --- | --- |
| **Effort** | Section 4 of the PRD. The main number |
| Found | Share of goals reached |
| Direct | Share reached with no step back |
| First choice right | Quality of the top titles |
| Options seen | Reading load |

A goal that is not found scores the effort of 15 moves. Only an open cost of 18 is scored. Whether the winner is the same at 9 and 28 has not been checked.

**Statistics**
- Compare in pairs: the same goal on both menus. Bootstrap over goals for a 95% interval.
- One lucky build is not a result. So for the comparison with a plain LLM's menu, Census and Groceries were built three times each way, and the bootstrap draws across builds where VERSIONS says so. The other menus were built once.
- With 500 held-out goals the test can detect a difference of roughly 8 to 11%, so the 10% mark is near its limit. The measured gain itself must reach 10%, so a true gain of exactly 10% passes only about half the time. If the interval is wide, add goals. Do not move the mark.
- Report every catalog, including losses.

**Short searches.** Goals are sentences, but people type one to three words. The goals also ban the words in an item's name, which real people would often use. So searches have their own set of needs, with nothing banned. Haiku writes each from one of three kinds of people who have not seen the catalog: one knows what the thing is called, one knows what it is for, one has only a rough idea. Then short searches were written from the need alone, without seeing the item: three by Haiku and two by Apple's model.

`score` compares 5 and 8 search results, a few results with 1, 2 or 3 menus, our full menus and the catalog's own menu. It reports:

- *Wording luck:* the share of goals that work with some of the wordings and fail with others.
- *Rewording:* the simulated person types, reads, and may say none of these are right. This holds for search and for the screen with menus, which can be typed at again too. Then they must think of other words, up to three more times. Reading is charged as usual. Thinking of new words is counted on its own, because no one knows what it costs. The report gives the price, in lines read, at which the menu becomes less work.

**A recommender's order.** `score_likes` needs no judge. It uses real Instacart baskets: half of one is known, the next product is what the person looks for, and what they went on to buy for the first time is what they could come across.

**Discovery.** `score_discovery` has two tests:

- *Pairs:* 627 cases of what someone typed, what they really care about, and which items would serve them better. Haiku wrote 567, checked by a second pass that was not told which item was meant. Claude Opus wrote 60 harder ones for Census from the list of table names alone. Search gets 8 lines, and the screens with menus 7 on average.
- *Books:* how many of a book's fellows, by author and by Library of Congress subject, are in a list that also holds the book. This needs no judge.

**Repeat placements.** Every menu is built twice, with one home for each item and with as many as pay for themselves, and both are scored. The tables call them "one home" and "repeats". Menus from before December 25, 2026 had at most two.

## 7. The people test (planned)

A single web page, no server. It shows a goal and a menu, records clicks and times, and saves a file the tester sends back.

- About 30 people. Each does 10 goals on Tekmor's menu and 10 different goals on the plain LLM's, order mixed. Nobody is told which is which.
- Use two catalogs: Store and Census.
- By simulation, 30 people detect a gap of about 11 points in items found, four times in five. Twelve people would catch the same gap less than half the time, so a small round is a check on the page, not evidence.
- No names or contact details in the file.

## 8. The add-a-department test (planned)

1. Build the Store menu without pet supplies.
2. `add` all the pet products. Every one is filed, most are marked weak, and **no category appears**.
3. `health` points to the strain.
4. `retrain`. A pet category appears, and at least 90% of other items stay where they were **(default)**.
5. Do the same with the plain LLM, asked to update its own menu. Compare how much moves.

## Running it

The benchmark is in `src/tekmor_bench`, and only in the repository. It gets its catalogs and simulated people from `tekmor.lab`, which is part of the package and can score any menu: see [the guide](GUIDE.md#try-it-and-score-it). Set it up as the README says under Development, and run it from the top folder. It downloads its public catalogs into `data/`, about 50 MB.

```bash
python -m tekmor_bench.ready groceries               # builds the menus to score, with Claude Haiku
python -m tekmor_bench.plain_llm groceries           # builds the menu a plain LLM makes, to compare
python -m tekmor_bench.score groceries --luck-only   # counts what is on each screen, and asks no model
python -m tekmor_bench.score groceries               # sends simulated people, played by Claude Haiku
python -m tekmor_bench.score_discovery groceries     # the pairs, and the books test for books
python -m tekmor_bench.score_places groceries        # where a menu opens for a context
python -m tekmor_bench.score_likes <folder>          # a recommender's order, from your Instacart copy
```

`ready`, `plain_llm`, `score`, `score_discovery` and `score_places` ask Claude and cost money. `spend.py` counts it in `spend.sqlite`, and refuses any call that could pass the cap of $85. Replies are kept on disk, so running the same thing again is free.
