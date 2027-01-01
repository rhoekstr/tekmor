# Tekmor for JavaScript

[Project page](https://awrylabs.com/tekmor.html) · [Guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) · [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) · by [awryLabs](https://awrylabs.com/)

Tekmor turns a list of things into a menu people can find things in. It also decides which part of that menu to show: a few results and the best headings for what someone typed, or a start screen before they type.

It runs in Node 20.16 or later and in browsers, with React or anything else. The work is done by a compiled core that comes inside the package. It has no dependencies, and people's searches stay on their own machine.

## Install

```bash
npm install tekmor
```

This page describes 1.2.0, which isn't on npm yet.

## Quick start: a small shop

A menu, a search and related products, from your own table:

```js
import { fit } from "tekmor";

// Prices and stock stay in your own table. Tekmor gives back ids to look them up with.
const products = [
  ["sku-101", "Claw hammer", "Drives and pulls nails", "Hand tools", 18],
  ["sku-102", "Screwdriver set", "Turns screws of every common size", "Hand tools", 24],
  ["sku-103", "Spirit level", "Shows whether a shelf or picture is straight", "Hand tools", 15],
  ["sku-104", "Cordless drill", "Drills holes and drives screws in wood", "Power tools", 89],
  ["sku-105", "Orbital sander", "Sands wood smooth before painting", "Power tools", 59],
  ["sku-106", "Jigsaw", "Cuts curves in wood", "Power tools", 65],
  ["sku-107", "Wall paint, white", "Covers a room in two coats", "Painting", 32],
  ["sku-108", "Paint roller", "Spreads paint on walls and ceilings", "Painting", 9],
  ["sku-109", "Masking tape", "Keeps paint off window frames", "Painting", 4],
  ["sku-110", "Garden rake", "Gathers leaves and cut grass", "Garden", 22],
  ["sku-111", "Tulip bulbs", "Plant in autumn, flowers in spring", "Garden", 7],
  ["sku-112", "Watering can", "Waters seedlings gently", "Garden", 14],
];
const priceOf = new Map(products.map(([id, , , , price]) => [id, price]));
const menu = await fit(
  products.map(([id, name, text, department]) => ({ id, name, text, fields: { department } })),
);

// The menu: here one heading, "Department", with the four departments in it.
const departments = (await menu.top()).options.at(-1);
for (const heading of departments.options) console.log(heading.label, heading.size);

// A search: the closest products, then headings to open. "Spirit level" comes first.
const screen = await menu.screen("hang a picture");
for (const item of screen.results) console.log(item.label, priceOf.get(item.id));
for (const heading of screen.menus) console.log(heading.label);

// Related products, for the page of the white paint.
for (const group of await menu.beside("sku-107", { limit: 3 })) {
  console.log(group.title, group.options.map((item) => item.label));
}
```

An item has an `id` and a `text`, and if you like a `name` and `fields`. Put in `fields` what people would look for things by, such as a brand or a department, as text. Anything else, such as a price, stays in your own table.

An option is an item to pick or a heading to open: `option.kind` is `"item"` or `"heading"`. Pass a heading's `id` to `menu.open`. Your own `fields` give headings from a dozen things on. Tekmor adds categories of its own from about 50.

## Build once, open anywhere

Build a menu where your catalog is, in Node or in Python, and save it. The page then only opens it:

```js
import { writeFile } from "node:fs/promises";
await writeFile("public/menu.json", menu.save());
```

```js
import { load } from "tekmor/search"; // the small version
const menu = await load(await (await fetch("/menu.json")).text());
```

A menu needs the embedder it was made with. Python makes its menus with the small model unless told otherwise, so open those like this:

```js
import { load, smallEmbedder } from "tekmor/search";
const menu = await load(saved, { embedder: await smallEmbedder() });
```

Or build with `embedder=tekmor.words_embedder()` in Python, and the page downloads nothing more. With the same embedder, both languages give the same menus and the same screens.

## When the catalog changes

Tell the menu what is different, and people still find things where they were:

```js
const here = new Set(menu.items.map((item) => item.id));
await menu.update(catalog.filter((row) => here.has(row.id))); // skips what is the same
await menu.add(catalog.filter((row) => !here.has(row.id))); // files what is new
await menu.remove(["sku-111"]); // sold out
```

Complete programs are in [`examples`](https://github.com/rhoekstr/tekmor/tree/main/js/examples): [a shop](https://github.com/rhoekstr/tekmor/blob/main/js/examples/shop.js), [a catalog that changes](https://github.com/rhoekstr/tekmor/blob/main/js/examples/changing-catalog.js), and [checking a menu in numbers](https://github.com/rhoekstr/tekmor/blob/main/js/examples/check-a-menu.js).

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

A browser keeps the files after the first visit. To serve them from your own site, pass `{ source: "/model/" }`.

## A small version for pages that only search

A page that opens a saved menu has no use for the code that builds one. Import from `tekmor/search` instead, and it downloads about half as much:

```js
import { load } from "tekmor/search";

const menu = await load(await (await fetch("/menu.json")).text());
await menu.screen("garden", { typing: true });
```

| | Downloads | What it does |
| --- | --- | --- |
| `tekmor/search` | About 350 KB | Opens a saved menu. Everything that searches, browses and ranks, with `seenBy`, `record` and `tune` |
| `tekmor` | About 650 KB | All of that, and builds, changes and saves menus |

Both give the same answers. Build the menu with `tekmor` in Node or Python, whenever your catalog changes.

## Say what type of thing each result is

Two things can share a name: Ohio, where someone lives, and Ohio, where they work. Name the field that holds the type, and every result has it:

```js
const menu = await fit(items, { typeField: "kind" }); // or load(saved, { typeField: "kind" })
const [first] = await menu.search("ohio");
console.log(first.label, first.type, first.detail); // "Ohio", "Home state", ""
```

`detail` is filled in only when name and type are both the same as another's, with what sets them apart. For long lists, `layout: { groupFrom: 6 }` also gives `screen.groups`, with a heading for each type, and `byType(items)` does that for any list.

## In React

```jsx
import { useEffect, useState } from "react";
import { load } from "tekmor/search";

const loading = fetch("/menu.json").then((reply) => reply.text()).then((text) => load(text));

export function Finder({ onPick }) {
  const [typed, setTyped] = useState("");
  const [found, setFound] = useState({ items: [], headings: [] });

  useEffect(() => {
    let isCurrent = true;
    loading
      .then((menu) => menu.screen(typed, { typing: true }))
      .then(({ results, menus }) => isCurrent && setFound({ items: results, headings: menus }));
    return () => {
      isCurrent = false;
    };
  }, [typed]);

  const open = async (heading) => setFound(await (await loading).open(heading.id));
  return (
    <>
      <input type="search" aria-label="Search" value={typed} onChange={(event) => setTyped(event.target.value)} />
      <ul aria-label="Results">
        {found.items.map((item) => (
          <li key={item.id}>
            <button onClick={() => onPick(item)}>
              {item.label} <small>{[item.type, item.detail].filter(Boolean).join(", ")}</small>
            </button>
          </li>
        ))}
      </ul>
      <ul aria-label="Categories">
        {found.headings.map((heading) => (
          <li key={heading.id}>
            <button onClick={() => open(heading)}>
              {heading.label} ({heading.size}) ›
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
```

Make a heading look different from a thing, as the arrow does here, so that people know which one opens a list. The two lists have names for people who use a screen reader.

## Better headings with a language model

Without a language model, your own `fields` make good headings, and Tekmor makes the others from words in the names. From about 50 things on, give it a language model. That plans the categories, files each thing and writes the headings. Use it where you build, on your own computer or server, so that your key stays private.

```js
import Anthropic from "@anthropic-ai/sdk";
import { cached, ClaudeModel, fit, ServerModel } from "tekmor";

const llm = cached(new ClaudeModel(new Anthropic()), new Map());
// Or one on your own machine: new ServerModel("http://localhost:11434/v1", "qwen3")
const menu = await fit(items, { llm });
```

`cached` keeps every reply in what you pass, so a build that was interrupted goes on without paying twice. Anything with `get` and `set` that gives back what it was given will do. The text of your items goes to the model you pass, and nowhere else.

## Your own search and recommender

```js
const menu = await load(saved, {
  search: async (text, count) => (await mySearch(text, count)).map((hit) => hit.id),
});
await menu.screen("wood glue", { likes: { a17: 0.9, a4: 0.3 } });
await menu.open(heading.id, { likes: async (spot) => myRecommender(user, spot.items) });
```

What your search finds is shown beside the rest, in `screen.more`. The menu still opens when either one fails.

## Every call

| Call | What it does |
| --- | --- |
| `fit(items, options)` | Builds a menu |
| `load(text, options)`, `menu.save()` | Opens and saves one, as text |
| `menu.screen(context, { layout, typing, also, likes })` | Results with the menus around them |
| `menu.search(text, { limit, typing, likes })` | The closest items, as a plain list |
| `menu.place(context, { seconds, likes })` | A longer start screen for this person and moment |
| `menu.open(id, { context, limit, likes })` | What is in one category, the likeliest things first |
| `menu.beside(itemId, { limit })` | What to show next to one item |
| `byType(items)` | A list in groups, one for each type |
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

- The core loads at the first `fit` or `load`. Call `ready()` to load it sooner, or `ready({ wasm: "/tekmor.wasm" })` to load `tekmor/tekmor.wasm` from your own site. The file for `tekmor/search` is `tekmor/tekmor-search.wasm`. To have it early, start the download yourself and pass it on: `ready({ wasm: fetch("/tekmor-search.wasm") })`.
- It runs in browsers from spring 2023 on. An older one needs the file, as above.
- In Vue, keep a menu in a `shallowRef`.
- A page with a content security policy needs `'wasm-unsafe-eval'` in its `script-src`.
- It is quick. On a Mac, a menu of 4,700 things is built in under a second without a language model, opens in under 50 ms, and answers a search in about 4 ms.

## License

Apache 2.0.
