# Changelog

## 1.0.0 - unreleased

The first full version.

**What it does**

- **Builds menus.** `fit` turns a list of things into categories with headings of one or two words. Every item is in the menu, and no category has fewer than three. A thing can stand in several places, and other ways to look, such as by author or by use, get a branch of their own.
- **Searches.** `screen` shows a few results with the best headings beside them, for what someone typed or for what an app knows about them. `search` gives a plain list. Both work by meaning and by words, on your machine, without asking a language model.
- **Opens in the right place.** `place` makes a start screen for a person and a moment. `open` puts the best few of a category first, and `beside` finds what goes next to one item.
- **Takes your own search,** such as Elasticsearch, a database or a web API, and shows what it finds beside the rest.
- **Takes a recommender's ranking,** as scores, as a list or as a function.
- **Shows only what someone may see,** with `seen_by`.
- **Works with any model.** Claude, any server that speaks the OpenAI chat format, or none. The embedder and the language can be replaced too.
- **Keeps up with a catalog.** `add`, `update` and `remove` never make a category. `health` says when a retrain is worth a look, and `retrain` changes nothing until you accept it.
- **Learns from visits.** What people open moves up in search at once. Where they look changes the menu at the next retrain.
- **Can be tried and tested.** `tekmor.lab` has five public catalogs, scores any menu on your own searches, and can send simulated people through it. The full benchmark is in the repository, with its goals, searches and all the scores.

**Known limits**

- The scores come from simulated people, played by a model that also builds the menus. No real people have tested it, and no model from another company has checked it.
- A first search does not find more than with a plain LLM's menu, and finds a known item no more often than eight plain results.
- The best Census result rests on one set of descriptions. A rebuild to confirm it was stopped before it gave any result.
- It is set up for English. For other languages, pass your own embedder and a `Language`.
- Without a language model, headings are rough and every item starts with one place.
- Not built: locks on categories, retraining a single branch, titles for different audiences, and an estimate of the calls before a `fit`.
