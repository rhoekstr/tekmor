# Tekmor for JavaScript

[Project page](https://awrylabs.com/tekmor.html) · [Guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) · [How it works](https://github.com/rhoekstr/tekmor/blob/main/docs/HOW_IT_WORKS.md) · by [awryLabs](https://awrylabs.com/)

Tekmor turns a list of things into a menu people can find things in. It also decides which part of that menu to show: a few results and the best headings for what someone typed, or a start screen before they type.

It runs in Node 20.16 or later and in browsers, with React or anything else. The work is done by a compiled core that comes inside the package. It has no dependencies, and people's searches stay on their own machine.

## Install

```bash
npm install tekmor
```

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

## Let your coding agent write the menu

An AI agent that is working on your project can write the headings and the search words itself, with no API key and no language model connected. It reads your list, and writes a heading and a few everyday words for each thing. Nothing is billed, and the same file builds the same menu every time. It suits a website, an app's settings, a help center or a small shop, up to some hundreds of things.

To ask for it, say something like this:

> Give this site a search with menus, using Tekmor. Write the headings and the everyday words yourself, as its README says under "Let your coding agent write the menu". Don't connect a language model.

```js
import { fit } from "tekmor";

// Written by the agent, and kept in a file of the project.
const rows = [
  { id: "/legal", name: "Ask a lawyer", heading: "Get Help",
    about: "Twenty free minutes about housing, family or debt.", words: "eviction, landlord, divorce, rent" },
  { id: "/jobs", name: "Help finding work", heading: "Get Help",
    about: "Someone looks over your resume with you.", words: "unemployed, laid off, career, cover letter" },
  { id: "/taxes", name: "Free tax help", heading: "Get Help",
    about: "Trained volunteers fill in your return with you.", words: "IRS, refund, income tax" },
  { id: "/storytime", name: "Storytime", heading: "Kids & Teens",
    about: "Songs and picture books, every Tuesday.", words: "toddler, baby, preschool, singing" },
  { id: "/homework", name: "Homework club", heading: "Kids & Teens",
    about: "Volunteers help with any subject after school.", words: "tutor, math, essay" },
  { id: "/summer", name: "Summer reading", heading: "Kids & Teens",
    about: "Read ten books and win a prize.", words: "vacation, challenge, contest" },
];
const menu = await fit(
  rows.map(({ id, name, about, words, heading }) => ({ id, name, text: `${about}\n${words}`, fields: { heading } })),
  { headingField: "heading" }, // these headings are the menu, and nothing is made up beside them
);

console.log((await menu.top()).options.map((heading) => heading.label)); // [ 'Get Help', 'Kids & Teens' ]
console.log((await menu.screen("laid off")).results[0].label); // Help finding work
console.log((await menu.health()).unplaced); // []: everything stands under its heading
```

**For the agent:**

1. Read the whole list first, and choose 5 to 12 headings in a visitor's words. One or two words each, such as "Get Help", and never "Other". Each needs three things or more.
2. Give each thing the heading that someone who wants it would open first. `"Borrow | Kids & Teens"` puts it under both, and `"Games > Puzzles"` under a heading inside another.
3. In `text`, write one sentence that says what it is, and on the next line 5 to 15 words that people would type and the name lacks: what it is for, what is wrong when they need it, and what others call it. Spell them right, because Tekmor matches a misspelled search to the words that are here. A mix-up that is a word itself, such as "breaks" for brakes, is worth adding. Show people only the first line: the rest is for searching.
4. Add a `type` field, such as "Form" or "Event", and `typeField: "type"`, when people should see what kind of thing each result is.
5. Keep what you wrote in a file of its own, where a person can read and correct it, and let the build stop when a thing has no row there. Build, fix what `(await menu.health()).unplaced` lists, and try ten searches that a stranger would type, written before the words or by another agent. Add words where one misses.
6. Save the menu in the build step, and let the page only open it. [Here is a complete page](#a-complete-search-page-without-a-bundler).

[How much to show](#how-much-to-show) helps to choose the number of results and headings. The guide has [more on writing a menu](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#let-a-coding-agent-write-the-menu). [`written-by-an-agent.js`](https://github.com/rhoekstr/tekmor/blob/main/js/examples/written-by-an-agent.js) is a complete program.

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

## A complete search page, without a bundler

Copy the folder `node_modules/tekmor/src` to `tekmor` beside your page, and save the menu there as `menu.json`. Only the files for searching are downloaded. Serve it over HTTP, such as with `python3 -m http.server`, because browsers don't load modules from a file. This page searches while someone types, says what it corrected, and opens the headings:

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width">
    <title>Find it</title>
  </head>
  <body>
    <input id="typed" type="search" aria-label="Search" autocomplete="off">
    <p id="note" role="status"></p>
    <ul id="results" aria-label="Results"></ul>
    <ul id="headings" aria-label="Categories"></ul>

    <script type="module">
      import { load } from "./tekmor/search.js"; // a copy of node_modules/tekmor/src

      const menu = await load(await (await fetch("./menu.json")).text());
      const top = (await menu.top()).options; // the main menu
      const at = (id) => document.getElementById(id);
      let latest = 0;

      function row(inside, ...beside) {
        const line = document.createElement("li");
        line.append(inside, ...beside);
        return line;
      }

      function link(entry) {
        const name = Object.assign(document.createElement("a"), { href: entry.id, textContent: entry.label });
        return row(name, ` ${entry.text.split("\n")[0]}`); // the other lines are words to search by
      }

      function button(heading) {
        const name = Object.assign(document.createElement("button"), { textContent: `${heading.label} (${heading.size})` });
        name.onclick = () => open(heading);
        return row(name);
      }

      function show(note, items, headings) {
        at("note").textContent = note;
        at("results").replaceChildren(...items.map(link));
        at("headings").replaceChildren(...headings.map(button));
      }

      async function open(heading) {
        const turn = ++latest;
        const { items, headings } = await menu.open(heading.id);
        if (turn === latest) show(heading.label, items, [...headings, ...top]);
      }

      async function search() {
        const turn = ++latest;
        const typed = at("typed").value.trim();
        if (!typed) return show("", [], top);
        const { results, menus, guesses, matched, corrected } = await menu.screen(typed, { typing: true });
        if (turn !== latest) return; // someone typed on in the meantime
        const close = results.filter((entry) => !guesses.includes(entry.id)); // the others only fill the list
        const meant = Object.values(corrected).join(", ");
        const note = meant ? `Showing results for ${meant}` : close.length ? "" : "Nothing has these words. Look in:";
        show(note, close, matched ? menus : top);
      }

      at("typed").oninput = search;
      search();
    </script>
  </body>
</html>
```

It is also in [`search-page.html`](https://github.com/rhoekstr/tekmor/blob/main/js/examples/search-page.html). `menus` are the headings where the other likely things are, the most useful first, so they can differ from those of the results.

## How much to show

`screen` takes a `layout`, and the defaults suit a box under a search field. Good starting points for other places:

| Where | Layout |
| --- | --- |
| A box under the search field, or a phone | The defaults: 3 to 5 results and up to 3 headings |
| A page of results | `{ results: 10, menus: 5, close: 0, groupFrom: 6 }` |
| Products with pictures, which people compare | `{ results: 12, close: 0 }`, or more |
| A box to jump to a page that people know | `{ results: 5, menus: 1 }` |
| Next to a menu that is always on the page | `{ menus: 0 }` |

- **Pages or sections?** Make one item for each page. Add one for each section, with an ID such as `/gravel#install`, when a page is long and answers several questions. Then ask for more results, and show the sections under their page.
- **Headings over groups of results?** With six or more results of two or more types, such as forms and events. For fewer, show `entry.type` beside the name.
- **A heading inside a heading?** Only when one holds more than about 75 things. `(await menu.health()).crowded` lists those.
- **Nothing matched?** When `screen.matched` is false, show the main menu, and leave out the results in `screen.guesses`.

[The guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md#choose-how-much-to-show) has the reasons.

## When the catalog changes

Tell the menu what is different, and people still find things where they were:

```js
const here = new Set(menu.items.map((item) => item.id));
await menu.update(catalog.filter((row) => here.has(row.id))); // skips what is the same
await menu.add(catalog.filter((row) => !here.has(row.id))); // files what is new
await menu.remove(["sku-111"]); // sold out
```

Complete programs are in [`examples`](https://github.com/rhoekstr/tekmor/tree/main/js/examples): [a menu written by an agent](https://github.com/rhoekstr/tekmor/blob/main/js/examples/written-by-an-agent.js), [a shop](https://github.com/rhoekstr/tekmor/blob/main/js/examples/shop.js), [a catalog that changes](https://github.com/rhoekstr/tekmor/blob/main/js/examples/changing-catalog.js), and [checking a menu in numbers](https://github.com/rhoekstr/tekmor/blob/main/js/examples/check-a-menu.js).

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
      .then(({ results, menus, guesses }) => {
        const items = results.filter((item) => !guesses.includes(item.id)); // the others only fill the list
        if (isCurrent) setFound({ items, headings: menus });
      });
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

When your coding agent doesn't write the headings, your own `fields` make good ones, and Tekmor makes the others from words in the names. From about 50 things on, give it a language model. That plans the categories, files each thing and writes the headings. Use it where you build, on your own computer or server, so that your key stays private.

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
| `menu.health()`, `menu.retrain()` | What is straining or under no heading, and a draft to look at with `diff()` and take with `accept()` |
| `menu.undo()` | Goes back to the menu before the last retrain |
| `menu.close()` | Frees its memory now, not some time later |

A context is what someone typed, or an object with everything the app knows, the most important first: `{ typed: "gift", page: "Garden" }`. The [guide](https://github.com/rhoekstr/tekmor/blob/main/docs/GUIDE.md) explains each call. It shows Python, where the names have underscores: `seen_by` there is `seenBy` here. TypeScript types are included.

## Good to know

- The core is packed in the scripts and loads at the first `fit` or `load`, so there is nothing to set up. Call `ready()` to load it sooner, or `ready({ wasm: "/tekmor.wasm" })` to load `tekmor/tekmor.wasm` from your own site. The file for `tekmor/search` is `tekmor/tekmor-search.wasm`. To have it early, start the download yourself and pass it on: `ready({ wasm: fetch("/tekmor-search.wasm") })`.
- It runs in browsers from spring 2023 on. An older one needs the file, as above.
- In Vue, keep a menu in a `shallowRef`.
- A page with a content security policy needs `'wasm-unsafe-eval'` in its `script-src`.
- It is quick. On a Mac, a menu of 4,700 things is built in under a second without a language model, opens in under 50 ms, and answers a search in about 4 ms.

## License

Apache 2.0.
