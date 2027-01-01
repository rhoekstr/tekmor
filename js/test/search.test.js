/** The small version answers like the full one, and holds nothing that makes menus. */

import assert from "node:assert/strict";
import { readFileSync, statSync } from "node:fs";
import { test } from "node:test";

import * as full from "../src/index.js";
import * as small from "../src/search.js";

const { items } = JSON.parse(readFileSync(new URL("both.json", import.meta.url)));
const KINDS = ["tool", "book", "plant", "game"];
const typed = items.map((item, n) => ({ ...item, fields: { ...item.fields, kind: KINDS[n % 4] } }));
const more = Array.from({ length: 80 }, (_, n) => ({
  id: `m${n}`,
  text: `${["whale", "clock", "bread", "tent", "lamp"][n % 5]} number ${n}`,
  fields: { kind: KINDS[n % 4], maker: `Maker ${n % 7}` },
}));
const saved = (await full.fit([...typed, ...more], { typeField: "kind" })).save();

test("both versions give the same answers", async () => {
  const [one, other] = [await full.load(saved), await small.load(saved)];
  for (const menu of [one, other]) menu.record({ found: "m3", context: "sleep outside" });
  const mine = (menu) => menu.seenBy((id) => id.startsWith("m"));
  const heading = (await one.top()).options.find((option) => option.kind === "heading").id;
  const questions = [
    (menu) => menu.top(),
    (menu) => menu.screen("bread whale"),
    (menu) => menu.screen("sleep outside", { layout: { results: 9, close: 0, groupFrom: 4 } }),
    (menu) => menu.screen("wha", { typing: true, also: ["m7"], likes: { m5: 2, m10: 1 } }),
    (menu) => menu.search("clock", { limit: 7, likes: ({ items }) => items.slice(0, 3) }),
    (menu) => menu.place({ now: "a tent", person: "likes lamps" }),
    (menu) => menu.open(heading, { context: "bread", limit: 3 }),
    (menu) => menu.beside("m1"),
    (menu) => menu.path("m1"),
    (menu) => menu.visits,
    (menu) => menu.items,
    (menu) => menu.tuning,
  ];
  for (const ask of questions) assert.deepEqual(await ask(other), await ask(one));
  for (const ask of questions.slice(1, 6)) assert.deepEqual(await ask(mine(other)), await ask(mine(one)));
  await Promise.all([one.tune({ words: 9 }), other.tune({ words: 9 })]);
  assert.deepEqual(await other.screen("lamp bread"), await one.screen("lamp bread"));
});

test("the small version brings its own search, language and embedder", async () => {
  const embedder = { name: "own", vectors: (texts) => texts.map((text) => [1, text.length]) };
  const language = { name: "Plain", words: (text) => text.split(" ") };
  const made = (await full.fit(items, { embedder, language })).save();
  const menu = await small.load(made, { embedder, language, search: () => [items[2].id] });
  const { results, more } = await menu.screen(items[0].text);
  assert.ok([...results, ...more].some((one) => one.id === items[2].id));
  await assert.rejects(small.load(made), small.SavedMenuError);
  await assert.rejects(small.load(saved, { llm: {} }), /no option "llm"/);
});

test("the small version cannot make or change a menu", async () => {
  const menu = await small.load(saved);
  for (const name of ["add", "update", "remove", "retrain", "save"]) assert.equal(menu[name], undefined);
  assert.equal(small.fit, undefined);
});

test("the small version stays small", () => {
  const size = (path) => statSync(new URL(path, import.meta.url)).size;
  assert.ok(size("../tekmor-search.wasm") < 0.6 * size("../tekmor.wasm"));
  assert.ok(size("../src/search-wasm.js") < 480_000);
});
