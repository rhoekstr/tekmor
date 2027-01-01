# Changelog

## 1.3.0 - January 1, 2027

- **Your coding agent can write the menu.** It gives each thing a heading and a few everyday words, and `fit(items, heading_field="heading")` uses those headings as they are: in your order, with none made up beside them, and without a language model or a key. `"Games > Puzzles"` is a heading inside another, and `"Games | Gifts"` puts a thing under both. `health().unplaced` lists what still needs a heading. In JavaScript it is `headingField`. The README shows how, for people and for agents.
- **Better headings without a language model.** Those that Tekmor makes from your words leave out little ones such as "you" and "out", so there is no more "Get & Touch".
- **A complete search page** for a website without a bundler is in the JavaScript README, ready to copy.
- **The guide says [how much to show](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#choose-how-much-to-show):** how many results, pages or sections, a list in place or a page of its own, and when to use headings.
- **Misspelled searches find more.** The meaning of the corrected word counts now, not only the word itself, and a misspelled name still brings its thing to the top. With one slip in every search of our four catalogs, going by meaning too, the right thing was on the screen 63% of the time instead of 58%. That is as often as with everything spelled right.
- **Fewer words are taken for another.** A word your list does not have, such as "swimming", no longer turns into a short one that looks a little like it, such as "sim".

Saved menus open as they are, and searches without a correction rank as in 1.2.0. Versions before 1.3.0 can't open a menu that was made with `heading_field`.

## 1.2.0 - January 1, 2027

- **Misspelled words find what was meant.** "satelite" finds satellite, also while someone is still typing. A word that nothing in the menu has counts as the closest one that is there. With one slip in every search of our four catalogs, going by words alone, the right thing was on the screen 60% of the time instead of 41%. `screen.corrected` has each such word with the one it stood for, so that an app can say "Showing results for satellite". `Tuning(spelling=0)` turns it off.
- **Names come first while someone types.** "kind" brings up Kindling before a story with the word "kind" in it.

Saved menus open as they are. Searches whose words are all in the menu rank as in 1.1.0, apart from a little more weight for a whole name.

## 1.1.0 - December 31, 2026

- **Results say what type of thing they are.** Name a field with `type_field`, and every entry has a `type`, which people can also search for. Two things with the same name and type get a `detail` that tells them apart, and `health` lists those that nothing does.
- **Long lists come in groups.** With `Layout(group_from=…)` a screen has its results under a heading for each type. `by_type` does that for any list.
- **Search while someone types.** With `typing=True`, half a word is enough: "oh" finds Ohio. In our four catalogs, half-typed searches put the right thing on the screen more often, in one from 40% to 65%.
- **A small version for websites.** `tekmor/search` opens and searches menus that were built elsewhere. A page downloads about 350 KB, where 1.0.0 took about 850.
- **The whole JavaScript package is smaller too,** about 650 KB to download.
- **A screen names its guesses,** the results that share nothing with what was typed.
- **A whole name comes first.** Type "Ohio", and Ohio comes before Ohio City, also when a search goes by words alone.

Other searches rank as in 1.0.0, and saved menus of 1.0.0 open as they are.

## 1.0.0 - December 31, 2026, on npm

The first full version.

**What it does**

- **Works in Python and JavaScript.** One core, written in Rust, with a package for each: Python on Mac, Windows and Linux, and JavaScript for Node, browsers and React. Both read each other's saved files, and give the same menus with the same embedder. Neither has any dependencies.
- **Is fast.** Without a language model, a menu of 4,687 things is built or retrained in about 0.15 seconds.
- **Builds menus.** `fit` turns a list of things into categories with headings of one or two words. Every item is in the menu, and no category has fewer than three. A thing can stand in several places, and other ways to look, such as by author or by use, get a branch of their own.
- **Searches.** `screen` shows a few results with the best headings beside them, for what someone typed or for what an app knows about them. `search` gives a plain list. Both work by words and, with an embedding model, by meaning, on your machine, without asking a language model.
- **Opens in the right place.** `place` makes a start screen for a person and a moment. `open` puts the best few of a category first, and `beside` finds what goes next to one item.
- **Takes your own search,** such as Elasticsearch, a database or a web API, and shows what it finds beside the rest.
- **Takes a recommender's ranking,** as scores, as a list or as a function.
- **Shows only what someone may see,** with `seen_by`.
- **Works with any model.** Claude, any server that speaks the OpenAI chat format, or none. The embedder and the language can be replaced too.
- **Keeps up with a catalog.** `add`, `update` and `remove` never make a category. `health` says when a retrain is worth a look, and `retrain` changes nothing until you accept it.
- **Learns from visits.** What people open moves up in search at once, also when they open several different things for the same words. Where they look changes the menu at the next retrain.
- **Works in other languages,** with your own embedder and a `Language`.
- **Can be tuned.** `Tuning` sets how much meaning, words, visits and a recommender count, how long and how mixed a start screen is, and how soon visits change the menu. Every setting has a tested default, and `menu.tune` changes them on a running menu.
- **Can be checked in numbers.** `health` counts the items, the categories and what stands in more than one place, and [`examples`](https://github.com/rhoekstr/tekmor/tree/main/examples) has complete programs for the common jobs.
- **Can be tried and tested.** `tekmor.lab` has five public catalogs, scores any menu on your own searches, and can send simulated people through it. The full benchmark is in the repository, with its goals, searches and all the scores.
