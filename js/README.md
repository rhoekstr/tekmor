# Tekmor for JavaScript

[Project page](https://awrylabs.com/tekmor.html) · [Guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) · [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) · by [awryLabs](https://awrylabs.com/)

Tekmor turns a list of things into a menu people can find things in. It also decides which part of that menu to show: a few results and the best headings for what someone typed, or a start screen before they type.

It runs in Node 20.16 or later and in browsers, with React or anything else. The work is done by a compiled core that comes inside the package. It has no dependencies, and people's searches stay on their own machine.

## Install

It will be on npm with the first release. Until then, build it from a checkout, which needs [Rust](https://rustup.rs):

```bash
git clone https://github.com/rhoekstr/tekmor && cd tekmor/js
rustup target add wasm32-unknown-unknown
node build.js && npm pack        # then npm install the file it makes
```

## Quick start

```js
import { fit } from "tekmor";

const menu = await fit([
  { id: "a1", name: "Claw hammer", text: "Drives and pulls nails" },
  { id: "a2", name: "Spirit level", text: "Shows whether a shelf or picture hangs straight" },
  { id: "a3", name: "Tulip bulbs", text: "Plant in autumn, flowers in spring" },
  { id: "a4", name: "Garden rake", text: "Gathers leaves and cut grass" },
  { id: "a5", name: "Cake pans", text: "Bakes round and square cakes" },
]);

const screen = await menu.screen("hang a picture");
for (const option of screen.options) console.log(option.label);
```

An option is an item to pick or a heading to open: `option.kind` is `"item"` or `"heading"`. Pass a heading's `id` to `menu.open`. Headings start at about 50 things, because below that they only slow people down.

## Build once, open anywhere

Build a menu where your catalog is, in Node or in Python, and save it. The page then only opens it:

```js
import { writeFile } from "node:fs/promises";
await writeFile("public/menu.json", menu.save());
```

```js
import { load } from "tekmor";
const menu = await load(await (await fetch("/menu.json")).text());
```

Both languages read each other's files, and give the same menus and the same screens.

## Search by words or by meaning

| Embedder | What it knows | Download |
| --- | --- | --- |
| `wordsEmbedder()`, the default | Which words two texts share | None |
| `await smallEmbedder()` | What words mean, so "somewhere to sleep outdoors" finds tents | 30 MB, once |
| Your own | Anything with a `name` and `vectors(texts)` | |

```js
import { fit, load, smallEmbedder } from "tekmor";

const embedder = await smallEmbedder();
const menu = await fit(items, { embedder });
const again = await load(menu.save(), { embedder });
```

A browser keeps the files after the first visit. To serve them from your own site, pass `{ source: "/model/" }`. A saved menu needs the embedder it was made with.

## In React

```jsx
import { useEffect, useState } from "react";
import { load } from "tekmor";

const loading = fetch("/menu.json").then((reply) => reply.text()).then((text) => load(text));

export function Finder({ onPick }) {
  const [typed, setTyped] = useState("");
  const [options, setOptions] = useState([]);

  useEffect(() => {
    let isCurrent = true;
    loading
      .then((menu) => menu.screen(typed))
      .then((screen) => isCurrent && setOptions(screen.options));
    return () => {
      isCurrent = false;
    };
  }, [typed]);

  const open = async (heading) => setOptions((await (await loading).open(heading.id)).options);
  return (
    <>
      <input value={typed} onChange={(event) => setTyped(event.target.value)} />
      {options.map((option) => (
        <button key={option.id} onClick={() => (option.kind === "item" ? onPick(option) : open(option))}>
          {option.label}
        </button>
      ))}
    </>
  );
}
```

## Better headings with a language model

A language model plans the categories, files the things and writes the headings. Use it where you build, not in the page, because a page would show your key to everyone.

```js
import Anthropic from "@anthropic-ai/sdk";
import { cached, ClaudeModel, fit, ServerModel } from "tekmor";

const llm = cached(new ClaudeModel(new Anthropic()), new Map());
// Or one on your own machine: new ServerModel("http://localhost:11434/v1", "qwen3")
const menu = await fit(items, { llm });
```

`cached` keeps every reply in what you pass, so a build that was interrupted goes on without paying twice. Anything with `get` and `set` will do. The text of your items goes to the model you pass, and nowhere else.

## Your own search and recommender

```js
const menu = await load(saved, {
  search: async (text, count) => (await mySearch(text, count)).map((hit) => hit.id),
});
await menu.screen("wood glue", { likes: { a17: 0.9, a4: 0.3 } });
await menu.open(heading.id, { likes: async (spot) => myRecommender(user, spot.items) });
```

What your search finds is shown beside the rest, in `screen.more`. If either one fails, the menu goes without it.

## Every call

| Call | What it does |
| --- | --- |
| `fit(items, options)` | Builds a menu |
| `load(text, options)`, `menu.save()` | Opens and saves one, as text |
| `menu.screen(context, { layout, also, likes })` | Results with the menus around them |
| `menu.search(text, { limit, likes })` | The closest items, as a plain list |
| `menu.place(context, { seconds, likes })` | A longer start screen for this person and moment |
| `menu.open(id, { context, limit, likes })` | What is in one category, the likeliest things first |
| `menu.beside(itemId, { limit })` | What to show next to one item |
| `menu.top()`, `menu.path(itemId)` | The whole menu, and the headings above an item |
| `menu.seenBy(canSee)` | The same menu with only what one person may see |
| `menu.add(items)`, `update(items)`, `remove(ids)` | Keep up with the catalog, without changing categories |
| `menu.record({ chosen, found, context })` | Remembers what someone typed and opened, so that others find it sooner |
| `menu.tune(settings)` | Changes how much meaning, words, visits and likes count |
| `menu.health()`, `menu.retrain()` | What is straining, and a draft to look at with `diff()` and take with `accept()` |
| `menu.undo()` | Goes back to the menu before the last retrain |
| `menu.close()` | Frees its memory now, not some time later |

A context is what someone typed, or an object with everything the app knows, the most important first: `{ typed: "gift", page: "Garden" }`. The [guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) explains each call. It shows Python, where the names have underscores: `seen_by` there is `seenBy` here. TypeScript types are included.

## Good to know

- The core is about 800 KB, compressed. It loads at the first `fit` or `load`. Call `ready()` to load it sooner, or `ready({ wasm: "/tekmor.wasm" })` to load `tekmor/tekmor.wasm` from your own site.
- A page with a content security policy needs `'wasm-unsafe-eval'` in its `script-src`.
- It is quick. On a Mac, a menu of 4,700 things is built in half a second without a language model, opens in under 50 ms, and answers a search in about 4 ms.

## License

Apache 2.0.
