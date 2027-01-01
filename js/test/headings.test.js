/** Headings that came with the catalog, as a coding agent writes them, are the menu. */

import assert from "node:assert/strict";
import { test } from "node:test";

import * as tekmor from "../src/index.js";
import * as small from "../src/search.js";

const PLACES = {
  "Games > Board games": ["Chess", "Go", "Ludo"],
  "Games > Card games": ["Poker", "Rummy", "Snap"],
  "Draw and write | Games": ["Hangman"],
  "Draw and write": ["Crayons", "Paint", "Fountain pen"],
};
const rows = (places = PLACES) =>
  Object.entries(places).flatMap(([heading, names]) =>
    names.map((name) => ({ id: name.toLowerCase(), name, text: `${name} for a rainy day`, fields: { heading } })),
  );
const outline = (category) =>
  category.options.map((one) => (one.kind === "heading" ? [one.label, outline(one)] : one.label));

const WHOLE = [
  ["Games", [["Board games", ["Chess", "Go", "Ludo"]], ["Card games", ["Poker", "Rummy", "Snap"]], "Hangman"]],
  ["Draw and write", ["Hangman", "Crayons", "Paint", "Fountain pen"]],
];

test("the headings are the menu, also in the small version", async () => {
  const menu = await tekmor.fit(rows(), { headingField: "heading" });
  assert.deepEqual(outline(await menu.top()), WHOLE);
  assert.deepEqual((await menu.health()).unplaced, []);
  const opened = await small.load(menu.save());
  assert.deepEqual(outline(await opened.top()), WHOLE);
  const [cards] = (await opened.screen("poker")).menus;
  assert.equal(cards.id, "menu:in:Games/Card games");
});

test("what needs another heading is listed, and a retrain reads the headings again", async () => {
  const menu = await tekmor.fit(rows({ Games: ["Chess", "Go", "Ludo"], Alone: ["Kite"] }), { headingField: "heading" });
  assert.deepEqual((await menu.health()).unplaced, ["kite"]);
  await menu.update(rows({ Games: ["Kite"] }));
  await (await menu.retrain()).accept();
  assert.deepEqual(outline(await menu.top()), [["Games", ["Chess", "Go", "Ludo", "Kite"]]]);
});

test("a field that is no field is refused", async () => {
  await assert.rejects(tekmor.fit(rows(), { headingField: "topic" }), /topic.*which heading/);
  await assert.rejects(tekmor.fit(rows(), { headingField: 3 }), /headingField must be/);
});
