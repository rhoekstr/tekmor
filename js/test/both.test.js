/** JavaScript must give the same menus as Python. `tests/test_both_languages.py` wrote what those are. */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as tekmor from "../src/index.js";
import * as small from "../src/search.js";

const { items, replies, found } = JSON.parse(readFileSync(new URL("both.json", import.meta.url)));

const model = {
  name: "pretend",
  async complete(system, user) {
    const key = createHash("sha256").update(`${system}\0${user}`).digest("hex").slice(0, 16);
    assert.ok(replies[key], `Python never asked this: ${user.slice(0, 200)}`);
    if (replies[key].error) throw new tekmor[replies[key].error]("no");
    return replies[key].reply;
  },
};

function outline(option) {
  return option.kind === "item" ? option.id : [option.id, option.label, option.options.map(outline)];
}

const ids = (options) => options.map((option) => option.id);

async function look(menu, step) {
  const texts = items.filter((_, n) => n % 7 === 0).map((item) => item.text.slice(0, 12));
  const besides = items.slice(1, 55).filter((_, n) => n % 9 === 0);
  const each = (list, ask) => Promise.all(list.map(ask));
  assert.deepEqual(outline(await menu.top()), found[step].top);
  const seen = {
    screens: await each(texts, async (text) => ids((await menu.screen(text)).options)),
    starts: await each(texts, async (text) => ids((await menu.place(text, { seconds: null })).menu.options)),
    searches: await each(texts, async (text) => ids(await menu.search(text, { limit: 8 }))),
    beside: await each(besides, async ({ id }) => (await menu.beside(id)).map((one) => one.label)),
    liked: ids(await menu.search("red", { limit: 5, likes: ["i9", "i3"] })),
  };
  for (const [part, came] of Object.entries(seen)) assert.deepEqual(came, found[step][part], part);
}

test("a menu goes the same way as in Python", async () => {
  const menu = await tekmor.fit(items.slice(0, 55), { llm: model });
  await look(menu, "fit");
  const heading = (function* walk(category) {
    yield category;
    for (const option of category.options) if (option.kind === "heading") yield* walk(option);
  })(await menu.top());
  const [, , third] = heading;
  for (let n = 0; n < 30; n += 1) {
    const { id, text } = items[1 + (n % 4)];
    menu.record({ chosen: [third.id], found: id, context: text });
  }
  await menu.add(items.slice(55));
  await menu.remove(["i0"]);
  await look(menu, "changed");
  await (await menu.retrain({ refreshLookalikes: true, showSearches: true })).accept();
  await look(menu, "retrained");
});

test("a menu that Python saved opens here", async () => {
  const saved = readFileSync(new URL("python.tekmor.json", import.meta.url), "utf8");
  const menu = await tekmor.load(saved, { llm: model });
  await look(menu, "fit");
  const typing = await small.load(saved, { typeField: "maker" });
  const layout = { results: 8, close: 0, groupFrom: 5 };
  for (const [text, ...expected] of found.typing) {
    const { groups, guesses, matched, corrected } = await typing.screen(text, { layout, typing: true });
    const rows = (await typing.search(text, { limit: 6, typing: true })).map((e) => [e.id, e.type, e.detail]);
    const named = groups.map(({ title, entries }) => [title, ids(entries)]);
    assert.deepEqual([rows, named, guesses, matched, corrected], expected, text);
  }
});
