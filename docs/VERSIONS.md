# Scores

How well the method of 1.0.0 does, what shaped it, and what was tried and dropped. [BENCHMARK](BENCHMARK.md) says how the scores are made, and [CHANGELOG](../CHANGELOG.md) what each release brought.

Scores are on tuning items unless a line says "held out". Effort counts lines read, with an opening worth 18, and lower is better. Ranges in brackets are 95% intervals. The people are simulated. Every score depends on the catalog and moves a few points from build to build, so read them as a direction.

- **8 results, 5 results:** the same search without menus.
- **One home, repeats:** menus where each thing stands in one place, or also in others where people look.
- **Our menus** are Tekmor's.

The scores were made while Tekmor was written in Python. The core in Rust works the same way. From the same replies, the Books menus came out identical to the ones scored here. Without a model, Groceries, Census and Store came out the same too. Where many things are equally close, such as hundreds of near copies, a tie can fall the other way and give another heading. On the sample searches of all four catalogs, with no model, both versions score alike.

## Where it stands

**A few results with three menus beside them are much better for discovery than a longer list of results,** on all four catalogs, and find a known item just as often.

**Browsing takes less reading than in a menu that an LLM works out for itself:** 18% less on the Census and a third less on Books, where people also find more. On Groceries, and after a search, the two are level. That menu is a demanding rival, with a lot of handling of its own. See [Against an LLM's own menu](#against-an-llms-own-menu).

**Discovery.** Someone types one thing and another would serve them better. One screen, no retyping. Better thing found, against 8 results:

| | 8 results | 3 menus, one home | 3 menus, repeats |
| --- | --- | --- | --- |
| Census, 227 people | 58% | 75% (+17 [+11, +23]) | 78% (+20 [+13, +26]) |
| Groceries, 78 | 81% | 95% (+14 [+6, +24]) | 96% (+15 [+8, +24]) |
| Store, 178 | 67% | 77% (+10 [+3, +17]) | 79% (+12 [+6, +19]) |
| Books, 144 | 76% | 82% (+6 [+1, +11]) | 87% (+10 [+5, +16]) |

These menus were built before lists of up to 80 things stayed whole, and so were those in the tables below unless they say otherwise. They were not scored again for 1.0.0.

**Finding a known item.** 654 people on the four catalogs, each typing one short search. Haiku rewords so well that nearly everyone gets there in the end, so what tells is the first search:

| | Found with the first search | Within two | Effort |
| --- | --- | --- | --- |
| 5 results | 77% | 94% | 51 |
| 8 results | 81% (+5 [+3, +7]) | 96% | 47 |
| 3 to 5 results, 1 menu | 80% (+3 [+2, +5]) | 95% | 56 |
| 3 to 5 results, 2 menus | 82% (+5 [+3, +8]) | 95% | 60 |
| 3 to 5 results, 3 menus | 81% (+5 [+3, +7]) | 96% | 62 |

Against 8 results, three menus find as much (+0.2 [-2, +2]) for more effort (+15 [+10, +20]).

- **Which results.** Closeness in meaning plus shared words has the right item in the top 3 75% of the time and in the top 5 79%. Words alone get 74% and 79%, meaning alone 71% and 76%. Other weights change little. Results four and five are shown only when at least a tenth as likely as the first: 3.8 lines on average, for 0.8 points.
- **Which menus.** Each is picked for likely items that the results and the menus before it do not show. The right item is then on the screen or one click away 89% of the time, against 87% for headings around the results and 83% for 8 results.
- **Does Haiku favor its own menus?** It also builds them. On the same 341 needs, Apple's model put our menus 2.1 points behind the ones made by people, and Haiku 1.5 (a difference of +0.6 [-6, +7]). No sign of favor. Haiku is a better searcher than Apple's model, and probably than most people.
- **Without typing, Gutenberg's own menu and ours find about as much on Books, and its takes far more reading.** People found 93% in it and 91% in ours (-2.0 [-6.0, +2.0]), with an effort of 332 against 189 (-143 [-177, -110]). Within 150 lines it is 17% against 57%. It has 67 headings with up to 454 books under one, and a book stands under 2.5 of them on average. Those repeats are what it wins by: with each book in at most two of its places, people found 86% to 88%.
- **Without typing, Google's category tree finds as much on Groceries, for more reading.** 98% against 99% (+0.6 [-0.8, +2.1]), with an effort of 127 against 98 (-29 [-40, -19]). It opens on two headings, "Food, Beverages & Tobacco" and "Household Supplies", and goes up to five deep.
- **Beside search results,** before things could have more than two homes, our menus found a better thing more often than Google's tree (+7.3 [+0.9, +14.5]). Against Gutenberg's that was +3.5 [-1.4, +9.0], for less effort (-42 [-76, -17]). The first search did not clearly differ.

## Against an LLM's own menu

Claude Haiku is asked for the best menu it can make. It reads the whole catalog, drafts, files everything, sees how that came out, and revises twice (`plain_llm.py`). It works from the official names. The finished menu is then shown with our short names and the same search beside it, descriptions included, so only the headings and what is under them differ. That makes it a harder rival than an LLM on its own.

The same request gives a better or a worse menu by luck, so Census and Groceries were built three times each way, with the catalog in another order each time. The figures are averages, and the ranges allow for luck in both the people and the builds, except after a search, where they cover only the people. Books was built once each way.

**Browsing from the top,** without typing. Each person goes through every menu in two shuffled orders:

| | LLM found | Ours | Difference | LLM effort | Ours | Difference |
| --- | --- | --- | --- | --- | --- | --- |
| Census, repeats, 215 people | 90% | 93% | +2.2 [-1.9, +6.7] | 195 | 160 | **-36 [-56, -16]** |
| Census, one home | 86% | 85% | -0.2 [-5.5, +5.5] | 199 | 177 | **-22 [-40, -4]** |
| Groceries, repeats, 87 | 97% | 99% | +1.3 [-1.5, +4.2] | 105 | 100 | -4 [-20, +11] |
| Groceries, one home | 98% | 99% | +1.7 [-0.6, +5.4] | 103 | 99 | -3 [-19, +11] |
| Books, repeats, 150 | 85% | 91% | **+6.3 [+1.0, +11.7]** | 299 | 189 | **-111 [-146, -78]** |
| Books, one home | 77% | 86% | **+8.7 [+1.7, +15.7]** | 327 | 207 | **-120 [-161, -82]** |

**After typing one short search,** with the same results on both screens and three menus beside them. On Census 180 people search and 227 could discover something, on Groceries 87 and 78, on Books 150 and 144:

| | Found with the first search | Effort | Better thing found |
| --- | --- | --- | --- |
| Census, repeats | +0.2 [-4.3, +4.8] | 0 [-13, +13] | +3.4 [-0.3, +6.9] |
| Census, one home | -2.2 [-7.2, +2.6] | -1 [-12, +12] | +0.4 [-2.9, +4.0] |
| Groceries, repeats | +3.1 [-0.8, +7.7] | -1 [-12, +11] | +3.8 [-0.9, +9.4] |
| Groceries, one home | +1.5 [-1.9, +5.4] | +4 [-4, +12] | +3.4 [-0.4, +7.7] |
| Books, repeats | -2.0 [-6.7, +2.0] | -5 [-17, +7] | +2.8 [-2.8, +8.3] |
| Books, one home | +2.0 [-2.7, +6.7] | -10 [-28, +4] | -2.8 [-7.6, +1.4] |

- **After a search on the Census it used to win** by 5.2 points on those 180 people [-9.4, -1.3]. That is too few to tell small changes apart, so every one of the 1,008 searches these people might type was then tried once. Its menus find 75.9%, ours found 71.7% and now find 76.5% (+0.5 [-2.8, +3.9]), for 10 lines less on that first screen [-15, -5]. What changed is under [Building the menu](#building-the-menu).
- **What closed the gap in browsing** is under [Building the menu](#building-the-menu): second homes chosen by visitors, as many more homes as pay for themselves, and main headings that say all they hold.
- **Many of the Census walks that fail, fail in the right list.** Tables such as "Commute by Travel Time" and "Transportation by Travel Time" are near twins, and someone who takes two wrong ones gives up.
- **What was repaired in its favor.** At first the model passed over some things, 186 of 1,205 on Books. It is now asked about those again. After that, code had to place at most one thing in any menu.

## Held-out items

Each look is logged here. 1.0.0 was released without one. "Version 9" is a number from development, before the first release.

| When | What was read | What it said |
| --- | --- | --- |
| December 25, 2026, version 9 | Groceries only, with Apple's model as 83 people. Stopped partway, because that model was dropped | Our search found 99%, the start screen with repeats 98% (-1 [-4, 0]), with one home 96% |
| | Any one wording, nobody walking: right item in 20 results, and within one click of the start screen | Census 73% and 85%, Groceries 92% and 97%, Books 89% and 93% |

The walks of Census, Books and Store were not read, so those catalogs can still test a later version. The question was fixed in advance and is still open: does the screen with repeats find more on Census than our search alone?

## Building the menu

**Second homes come from visitors first, then from the model's opinion.** Visitors played by the model see only the headings and a sentence about what they want. Where they end up in another list than the thing's own, it is repeated there. On the Census that beat the old way, which only asked the model whether people might look elsewhere too: +4.2 points found by browsing [+0.9, +7.4] and 14 lines less effort [-27, -1], with half as many repeats. But fewer people came across something better: -4.0 [-8.8, +0.9] on the Census and -4.9 [-9.7, 0.0] on Books. So the model is still asked about the things no visitor went astray for. With both, and the headings below, discovery is where it was (Census -0.4 [-5.3, +4.4], Books +1.4 [-2.8, +5.6], Groceries -1.3 [-3.8, 0.0]), and the Census keeps its gain: +8.3 found [+2.8, +13.9]. Books and Groceries browse as before.

**Words that mislead are explained before anything is described.** The Census has 102 tables such as "Allocation of Marital Status", which count how often an answer was missing and had to be guessed. Things are described 25 at a time, and 37 of these were taken for tables of marital status, age and so on, and filed there. A plain LLM reads the whole catalog at once and put all 102 under one heading, which was most of its lead after a search. Now the model is first asked, from many names together, which shared words mislead, and every batch is told. Of the 100 whose IDs mark them as such tables, 91 to 100 now stand together in our menus, where it was 62 or 63. Against the same engine without this, over three builds:

| | First search | Found by browsing | Effort, browsing | Better thing found |
| --- | --- | --- | --- | --- |
| Census | **+4.8 [+1.4, +8.5]**, on 1,008 searches | +2.3 [-1.8, +6.2] | **-22 [-39, -4]** | +0.9 [-2.3, +4.1] |
| Groceries | +0.1 [-1.4, +1.5] | -0.4 [-1.9, +0.6] | +1 [-6, +7] | -0.9 [-3.4, +1.3] |
| Books | No word misleads, so nothing changed | | | |

The three builds shared one set of descriptions. A first try explained a word when two answers of three listed it, and found 72.8% where this one finds 76.5%. It also explained words that need it least, such as "cream" on Groceries, and there fewer people came across something better (-3.4 [-6.8, -0.9]). So now all three answers must list the word. "Allocation" was listed in 12 answers of 12.

**There is no limit to the homes of a thing. Each further one has to pay for itself.** The limit was two, and nobody had measured it. Now the model also says how many people in ten would open each list first. That counts for half, and the visitors for the other half. A thing goes into another list when the wrong turns it spares cost more than one more line for everyone who opens that list. In a list of 20 that takes about one person in nine, and in one of 75 about two in five. Against the same menus with two homes at most:

| | Homes each | In three or more | Found by browsing | Effort | First search | Better thing found |
| --- | --- | --- | --- | --- | --- | --- |
| Books | 1.66 | 10% | **+2.7 [+0.7, +5.3]** | **-10 [-20, -3]** | +0.7 [-1.3, +2.7] | 0.0 [-2.1, +2.1] |
| Census | 1.60 | 5% | +0.4 [-2.2, +3.0] | +2 [-8, +12] | +0.6 [-1.1, +2.2] | +1.0 [-0.9, +2.9] |
| Groceries | 1.62 | 8% | +0.4 [-1.1, +1.9] | +2 [-5, +7] | +0.8 [-0.8, +2.3] | +0.9 [-0.9, +2.6] |

In a trial on Books, the same rule with a limit of two took more effort (+10 [+2, +20]) and found -1.7 [-3.7, 0.0]. So the third and fourth homes help, and not only more second ones. The rule was picked from six on these same people, so the gain may be a little flattered.

**Main headings that say all they hold.** While a menu is built its headings are kept sharp, so births stood under "Marriage" and earnings under "Income". One last question now widens them, as in "Income & Earnings". On three Census builds, with the same things under each heading, people found 2.2 points more [+0.4, +4.1] for 8 lines less [-16, -1]. Groceries and Books did not change.

**Lists of up to 80 things now stay whole.** The old sizes took one wrong heading to cost one wasted opening, which kept only lists of up to 48. On 450 walks a wrong turn cost over three. With the new sizes people found 2.8 points more by browsing Books [+0.8, +5.2] for about the same effort (+5 [-5, +14]), and discovery on the Census rose by 5.3 points [+0.4, +10.1] with repeats and 4.0 [-1.8, +9.3] without. Browsing the Census did not change (0.0 [-5.0, +5.0] and -2.2 [-7.2, +2.8]). Lists are now divided from 75 things on, because the 80 kinds of produce are found sooner in groups: +1.0 found [+0.2, +2.1] for 12 lines less [-18, -7], over three Groceries builds. That rests on one heading of one catalog.

**Testing each set of headings once is enough.** After headings are written, every item is filed again from the headings alone. The repair step used to begin by asking the same thing a second time, and now goes by the first answer. Three menus were built each way, each from the items in another order, and the same people went through all of them. With one test, against two:

| | Groceries | Census |
| --- | --- | --- |
| Questions asked to build the menu | -5% | -21% |
| Text sent | -8% | -23% |
| Found by browsing | +0.4 [-0.8, +2.3] | +0.6 [-4.2, +5.4] |
| Found from a screen, with rewording | 0.0 [0.0, 0.0] | -0.2 [-3.1, +2.2] |
| On the screen or one click away | +0.7 [-0.2, +1.7] | -0.5 [-1.9, +0.7] |
| Discovery | +0.4 [0.0, +1.7] | -0.7 [-5.4, +3.7] |

**How much depends on luck.** The same items in another order give another menu, about as good: on Census the six menus found 81% to 85% by browsing. The other ways to look vary more, because the model's guesses at how many people start each way sit close to the 10% a way needs. Two Census menus from the same descriptions got two ways and three.

## Learning from visits

**A memory of what others opened.** Simulated: the visits are other wordings of the same need, and one in five opened the wrong thing. Half the items had three earlier visits and half had none. Right item first:

| | Groceries | Census | Books | Store |
| --- | --- | --- | --- | --- |
| Opened before | 81% to 90% | 39% to 49% | 71% to 78% | 72% to 81% |
| Never opened | 83% to 82% | 32% to 30% | 60% to 60% | 65% to 64% |

**When visits split across several good answers,** each used to get only a part of the push. Now `Tuning.split` decides how much, with 0.5 as the default. Tuning searches, simulated visits with one in five on the wrong thing:

| `split` | Groceries: 0, 0.5, 1 | Census: 0, 0.5, 1 | Books: 0, 0.5, 1 |
| --- | --- | --- | --- |
| Three equal answers with 10 visits each: share of them in the top 5 | 72%, 84%, 91% | 69%, 79%, 87% | 68%, 78%, 83% |
| Opened before, 30 visits each: right item first | 91%, 91%, 93% | 53%, 56%, 54% | 74%, 78%, 78% |
| Never opened, same traffic: right item first | 66%, 61%, 50% | 28%, 22%, 9% | 66%, 64%, 58% |
| Never opened, same traffic: right item in the top 5 | 86%, 86%, 86% | 61%, 60%, 52% | 82%, 82%, 79% |

At 1, things nobody has opened yet fall too far back. At 0.5 they lose some first places to things with visits and hardly any places in the top 5, which is what a screen shows. With one clear answer all three are the same. Counting only very similar searches, to protect new things in another way, cost more than it gave.

**Second homes: from the model, from visits, or both.** 240 items on four catalogs, 10 new people each. Learned homes come from 60 items per catalog, with traffic as uneven as real traffic. "Light" means at least a tenth looked there first, beyond luck, and "strong" at least a third. Points found and effort, against one home for everything:

| Visits to those 60 items | Learned only, strong | Learned only, light | Model only | Model and learned, strong | Model and learned, light |
| --- | --- | --- | --- | --- | --- |
| None | | | +1.5 [-1, +4], -5 [-15, +6] | | |
| 1,000 | +0.2, -2 | +1.4, -9 | same | +2.2, -8 | +4.4, -17 |
| 3,000 | +0.7, -6 | +2.5, -15 | same | +2.6, -10 | +4.9, -20 |
| 10,000 | +1.6, -11 [-17, -5] | +3.4, -20 [-27, -14] | same | +3.0, -12 [-23, -2] | +5.4, -23 [-36, -10] |

- **Both together, at the light bar, is best at every amount of traffic,** so that is how it works (Robert's choice). The model covers items nobody has visited yet, and visits correct it.
- **The model's guesses are often wrong.** Of 72 items it gave a second home, 23 had nobody look first in the less used of the two. Of 164 items it left with one, 27 had a quarter of people look in some other menu first.
- **The model's homes help discovery** on their own: +2.9 points [+0.3, +5.6] over 627 cases.
- **Replacing the less used of two homes** at a tenth, and not only at a third, finds +1.0 [-0.2, +3.0], so that gain is likely but not certain.
- Without a model there are no second homes at the start: choosing them by closeness alone helped nowhere.

## Other ways to look

A model judges which ways people start from, and one rule weighs every heading. Nothing in the code knows what an author is (Robert's idea).

| Catalog | What the model chose | Share of people it expects |
| --- | --- | --- |
| Books | Author | 33% |
| Groceries | Uses | 40% |
| Census | Who, such as "Age Group" or "Income Level" | 20% |

**The model writes the whole heading.** The code once put "By" in front of it, which was no business of the engine (Robert's idea). "By Purpose" is now "Uses", and "By Scope" is "Where & When". The branches hold the same things. Found, old headings against new, with one home and with repeats:

| | Better thing found | Known item, typed once | Known item, browsing |
| --- | --- | --- | --- |
| Groceries, 78 and 87 people | 0.0, 0.0 | 0.0, 0.0 | 0.0, 0.0 |
| Census, 227 and 180 | +0.4 [-2.2, +3.1], 0.0 [-1.8, +1.8] | +1.7 [-0.6, +4.4], +0.6 [-1.1, +2.2] | 0.0 [-2.8, +2.8], 0.0 [-2.8, +2.8] |

Effort did not change clearly either. A first wording of the question gave "Figure Type" and "Group Type", so the model is now asked for everyday words. The Store and Books menus still have the old headings until they are built again.

- **For people who think by topic it makes no difference,** with the same trees and the same people. Groceries: discovery 0.0 points [-3.8, +3.8], browsing 0.0 [-1.3, +1.3]. Census: discovery -0.9 [-3.5, +1.3], first search -0.5 [-1.4, 0.0], browsing -0.7 [-3.7, +2.7].
- **For people who look another way it does.** Typing the name of an author with three or more books brings up that author's heading 95% of the time, against never without it. All of an author's other books are one click away, against 34% without it and 77% in Gutenberg's own menu.
- **Searches teach it.** In crowds where 40% look another way, 100 searches are enough to earn that way a branch, even when the model saw no use for it. On Groceries and Census the share learned is too low, 14% to 28%, because words that also fit the name or kind are not counted. Where nobody looks that way it learns 0 to 2%. On Books it learns 40% to 54%, on top of the people who name an author anyway.
- **Showing the model 40 searches helps.** On Census it had missed "Scope", which 40% of that crowd used. After reading them it put Scope first.
- Not yet run on the Store, and not walked on Books, to save cost. No test yet has people with a need that starts from a purpose or a group, so the value of those two is not shown.

## Searching

**What a language model is asked.**
- `search`, `screen`, `beside` and `place` never ask one. A screen for the 4,687 Store items takes about 2 milliseconds.
- `place(context, seconds=…)` does. It puts the right thing on the first screen more often: 66% to 74% on Census [+2, +16], 71% to 79% on Groceries [+2, +14], 53% to 63% on the Store [+4, +18]. Within one click there is no clear gain.

**A search box filled with what the app knows** does about as well as `place` at the same length. Right item shown, and within one click, on 90 tuning contexts for each catalog. Nobody walked, and no model was asked:

| | Groceries, one home | Groceries, repeats | Census, one home | Census, repeats |
| --- | --- | --- | --- | --- |
| `screen`, 7 to 8 lines | 63% / 87% | 63% / 89% | 52% / 83% | 52% / 86% |
| `place`, its first 8 lines | 70% / 81% | 70% / 83% | 52% / 80% | 54% / 82% |
| `place`, all 12 to 17 lines | 71% / 93% | 71% / 94% | 55% / 100% | 56% / 100% |

- At the same length, one click away differs by +4 to +6 points, which could be luck. Groceries shows the item itself less often [-13, -3].
- The longer `place` reaches more on Census [-20, -7 with repeats], by showing twice as many lines.
- Order matters. With all facts joined into one text, old history that pointed the wrong way brought Census down from 100% within one click to 39% for that kind.

**A recommender's order helps, most of all inside a category.** 2,000 real Instacart baskets, on a menu of the 2,000 most bought products made without a language model. The recommender knows half of a basket and scores by what is bought together. The next product added is the one wanted. No setting was chosen on these people, and no model was asked. `python -m tekmor_bench.score_likes <folder> --held-out`:

| `likes` | One word typed: shown | Within one click | Empty box: shown | Within one click | Opens its category: in the first 5 | The same after typing |
| --- | --- | --- | --- | --- | --- | --- |
| none | 52% | 88% | 0% | 51% | 26% | 80% |
| most bought | 60% [+7, +10] | 89% [0, +1] | 6% [+5, +7] | 52% [+1, +2] | 59% [+30, +35] | 84% [+3, +5] |
| basket | 64% [+11, +14] | 90% [+1, +2] | 9% [+8, +10] | 56% [+3, +6] | 69% [+40, +45] | 86% [+5, +7] |
| random | 50% [-4, 0] | 87% [-2, 0] | 0% | 51% | 25% [-4, +1] | 78% [-4, -1] |

- Films agree. For 1,199 MovieLens people, likes from ratings put the next film they liked on an empty screen 10.7% of the time [+8.9, +12.4], against 5.1% for the most popular ones.
- A higher weight than 2 helps shoppers more and costs more when the recommender is wrong. On Census searches, random likes took 2 points off the first screen at 2, 6 at 3 and 12 at 4.
- Closeness in meaning to the basket did little: +1 to +2 points after typing. So Tekmor has no recommender of its own.

**Likes and discovery.** Of the same 2,000 people, 1,559 went on to buy something for the first time that the word they typed does not name. The share of those things they come across:

| `likes` | One word typed: within one click | Empty box: shown | Within one click | Opens its category: in the first 5 |
| --- | --- | --- | --- | --- |
| none | 5% | 0% | 49% | 27% |
| most bought | 5% [0, 0] | 3% [+2, +4] | 50% [0, +1] | 53% [+24, +29] |
| basket | 5% [-1, 0] | 3% [+3, +4] | 52% [+1, +4] | 59% [+30, +35] |
| bought before | 5% [-1, 0] | 0% | 49% | 51% [+22, +26] |
| basket, new things only | 5% [-1, 0] | 5% [+4, +5] | 52% [+2, +5] | 62% [+33, +37] |
| random | 5% [-1, 0] | 0% | 49% | 25% [-3, +1] |

- **After typing, likes change nothing here.** The screen stays with what was typed.
- **In an opened category they help people find new things too,** nearly as much as familiar ones. Without likes this menu is in order of the alphabet, so part of the gain is only popularity.
- **A recommender that knows only what someone bought before narrows them.** It is best for the next purchase (82% in the first 5) and worst of the real ones for new things: 8.4 points below the basket [-10.0, -6.8]. On an empty box it shows nothing new.
- **On the 305 discovery cases** for Groceries and Census, with Haiku walking, likes that ask for more of the same changed what was found by 0.0 [-3.8, +3.8] and 0.0 [-3.8, +3.8] on Groceries, one home and repeats, and by -2.2 [-6.2, +1.8] and -1.3 [-4.8, +2.2] on Census. Random likes: -5.1 [-10.3, -1.3], 0.0 [-3.8, +3.8], -1.3 [-5.7, +2.6] and -1.3 [-5.7, +3.1]. A loss of a few points on Census cannot be ruled out.
- These shoppers used a shop that had recommendations of its own, and buying something new is not proof that it was a good find.

**A catalog in another language** needs its settings. With 96 groceries in Japanese and Haiku, the things were grouped sensibly, but every heading of the main menu came out in English. With a `note` in `Language` all were Japanese, and in Spanish all were Spanish. Nobody has judged those two menus, and the embedder was a stand-in that only compares letters.

**The sentence about lookalikes** says what sets an item apart from the five closest to it. Without it, search finds the right item in the top 20 less often by 1.4 points [0.0, 3.2] on Groceries, 0.0 on Census, 0.7 [0.0, 1.3] on Books and 0.5 [-0.2, +1.2] on the Store. It only goes out of date when those five change. Share of old items with two or more new ones:

| The catalog grows by | 2% | 10% | 25% | 50% | a whole new area |
| --- | --- | --- | --- | --- | --- |
| | 0 to 1% | 6 to 7% | 23 to 28% | 52 to 56% | 1 to 2% |

So `retrain` keeps it, and only `retrain(refresh_lookalikes=True)` writes it again. Tried on Groceries, growing from 240 items to 300: adding took 15 calls, a retrain 93 for the menu and none for descriptions, and the refresh 4 more, for the 76 items that had moved.

**The two embedding models.** The small one against the sentence model that the scores here use, right item in the top 5: Groceries +1.4 [-1.2, +4.2], Census -2.2 [-4.7, +0.3], Books -4.3 [-7.1, -1.8], Store -2.4 [-4.2, -0.7]. The small one installs in 59 MB instead of 149.

**Elasticsearch did not earn a place.** Four lines from it beside ten of ours, against fourteen of ours, changed the share of searches with the right item listed by -1.0 to +1.2 points on the four catalogs. Given our descriptions it ranks as well as our search, so the gain comes from the descriptions. Given only the original texts it found 65% of items on Groceries where our search found 98%. Apps can plug in any search as `search=`.

## What shaped the code

- **Titles cannot fix filing.** Better titles alone did not help. Letting the model file the items did.
- **Descriptions at several levels** were the largest single gain, and help search even more than the menu. A sentence only helps if it comes first, because embedding models stop reading long texts partway.
- **Unclear names.** "Meal" was described as a ready-to-eat dinner, but it is cornmeal. The planner now flags bare names that could be two things, 11 of 300 in Groceries and 171 of 4,687 in the Store. Only those are shown with the item's `category`.
- **Weak matches.** When a search shares no word with any item, the right one is among the first 20 only 21% of the time, against 88% otherwise. Then the screen leans on the headings and suggests nothing.
- **Leftovers.** Menus are divided from the top down, so fish food filed under "Food & Drink" never saw "Pets". Offering each leftover the nearest categories anywhere cut the Store's items without a heading of their own from 75 to 19.
- **Still wrong on the Store:** "Tripods" is a main heading, and Bullion and Focusing Aids stand loose at the top.

## Tried and dropped

| Idea | Why it went |
| --- | --- |
| Several homes for everything, chosen by the math | Helped nowhere. Repeats now come from visitors and the filer, only where people would look |
| A contest: draft several menus, send readers through each and keep the best | Readers rate our menus above the LLM's when people do not. They judge a single item well, and a whole menu badly |
| Letting readers decide whether a long list gets headings | They found "Data Quality" easy in three parts, where people found 1.6 points less [-2.8, -0.6] |
| Dividing the largest headings where they stand, so the menu keeps one level | Nothing found for it on the Census or on Groceries, by browsing or after a search |
| Choosing all other homes by what pays, without the second homes chosen before | As good on Books, but fewer found on the Census (-1.2 [-3.2, +0.6]) and fewer better things found on Books (-3.5 [-7.6, +0.7]) |
| Sending visitors for things near what they want, to help discovery | More than half of everything got a second home. Discovery rose on the Census alone, and browsing got slower |
| Building menus from the bottom up | Matched known groups worse than top down |
| Opening a main heading whole after a search, closest things first, when it holds up to 250 | On the Census, with the first try at explaining words, 75.0% found against 72.8%, for 17 more lines. By our own sums that costs more than it saves |
| Offering the heading above as well, or in place of two of its parts | The right thing was within one click more often (90% against 87%), and no more people found it. They skipped headings that open on more headings |
| Weighing the size of a heading differently when choosing the three | Eight ways, all within half a point |
| Lists of up to 120 things | On the Census +1.8 found for 7 to 19 more lines. On Groceries 17 more lines [+2, +32] against the LLM's menu and nothing found for it. Up to 100 on Books: +0.5 [-0.3, +1.5] |
| Listing a category whole when our own reader gets a tenth of it wrong | On the Census +1 found for 15 more lines |
| Planning from the things and not from their descriptions, with up to 1,500 of them in view and up to three drafts | Better first choices on the Census (82% against 79%), and no more found in the end (85% to 86% against 84%) |
| Longer names for stretches of the alphabet, such as "Swan – Walmsley" | People chose the right stretch less often, 19% to 28% against 31% for "Swa–Wal" |
| The menu tucked behind one line under the results | Cost nothing and helped little: impatient people found 54% on Census, against 79% with the start screen |
| Links from each heading to things elsewhere | Held a better table 10% to 17% of the time, against 37% for the short searches written for each item |
| A topic guide: 441 topics that bring people to the Census, and the tables for each | Useful suggestions stayed at 30% on cases not used for choosing. It cost $0.72 for one catalog |
| A second search by words alone, beside ours | 0.0, -0.2 and +1.1 points against the same number of lines. Ours already joins words and meaning |
| Boosted trees to rank results | Over 15 general features, from up to 837 of an app's own visits or from the other three catalogs, they moved the right item into or out of the top 10 by -1.2 to +1.6 points. A weighted sum did as well |
| Learning which heading people pick | It works, 43% to 64% right against 39% to 56% for closeness of the title, and trees did no better than a weighted sum. Nothing uses it: see the next row |
| A retrain that puts things where we *predict* people would look | The items it moved gained 16 to 18 points, but they are 3% to 10% of a catalog, and everyone else read longer lists. The whole menu gained nothing |
| Searching the headings themselves, for two of five headings | +1.2 points of discovery by title [0.0, +2.6] and +0.7 by a description from Haiku [-0.5, +1.9]. It cost 5 points of the same subject's neighbors on Books, and nothing changed on the 60 harder Census cases. All five that way gained nothing (-1.4 [-3.2, +0.4]) |
| Screens of 10 to 20 results | 10 results with 5 headings did as well as 20 results or better on the three catalogs counted, but people do not scroll through that many |
