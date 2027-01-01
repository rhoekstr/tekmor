/** Results say what type of thing they are, and what sets them apart when that is not enough. */

import assert from "node:assert/strict";
import { test } from "node:test";

import * as tekmor from "../src/index.js";

const STATES = ["Ohio", "Texas", "Maine", "Utah", "Iowa", "Idaho", "Nevada", "Oregon", "Kansas"];
const states = ["Home state", "Work state"].flatMap((kind) =>
  STATES.map((name) => ({ id: `${kind[0]}-${name}`, name, text: `${kind} ${name}`, fields: { kind } })),
);
const more = Object.entries({ "Ohio City": "Area", "Data center": "Job", "Data analyst": "Job" });
const items = [...states, ...more.map(([name, kind]) => ({ id: name, name, text: "x", fields: { kind } }))];

test("every answer says what type a thing is", async () => {
  const menu = await tekmor.fit(items, { typeField: "kind" });
  const { results } = await menu.screen("ohio");
  assert.deepEqual(new Set(results.slice(0, 2).map((one) => one.type)), new Set(["Home state", "Work state"]));
  const [first] = await menu.search("home state ohio", { limit: 1 });
  assert.deepEqual([first.kind, first.type, first.label, first.detail], ["item", "Home state", "Ohio", ""]);
});

test("another field tells two things apart, or health lists them", async () => {
  const menu = await tekmor.fit([...items, { id: "x1", text: "Twin" }, { id: "x2", text: "Twin" }]);
  const ohio = (await menu.search("ohio", { limit: 3 })).filter((one) => one.label === "Ohio");
  assert.deepEqual(ohio.map((one) => one.detail).sort(), ["Home state", "Work state"]);
  const { sameName } = await menu.health();
  assert.ok(sameName.every((id) => id.startsWith("x")));
});

test("half a word counts while someone is typing", async () => {
  const menu = await tekmor.fit(items, { typeField: "kind" });
  assert.equal((await menu.screen("oh")).matched, false);
  const typing = await menu.screen("oh", { typing: true });
  assert.ok(typing.matched);
  assert.deepEqual(typing.results.map((one) => one.label), ["Ohio", "Ohio", "Ohio City"]);
  assert.equal((await menu.search("data an", { typing: true }))[0].label, "Data analyst");
  await assert.rejects(menu.screen("oh", { typing: "yes" }), TypeError);
});

test("a screen marks its guesses, and groups a long list", async () => {
  const menu = await tekmor.fit(items, { typeField: "kind" });
  const { results, guesses, groups } = await menu.screen("data");
  assert.deepEqual([guesses, groups], [[results[2].id], []]);
  const layout = { results: 8, close: 0, groupFrom: 6 };
  const screen = await menu.screen("ohio", { layout });
  assert.equal(screen.groups[0].entries[0].id, screen.results[0].id);
  assert.equal(screen.groups.flatMap((group) => group.entries).length, screen.results.length);
  assert.deepEqual(tekmor.byType(screen.results), screen.groups);
  await assert.rejects(menu.screen("ohio", { layout: { groupFrom: 0 } }), RangeError);
});

test("types are saved, and can be given to an older menu", async () => {
  const old = (await tekmor.fit(items)).save();
  assert.ok(old.includes('"format": 1'));
  const menu = await tekmor.load(old, { typeField: "kind" });
  const again = await tekmor.load(menu.save());
  assert.equal((await again.search("home state ohio"))[0].type, "Home state");
  await assert.rejects(tekmor.load(old, { typeField: "sort" }), tekmor.CatalogError);
  await assert.rejects(tekmor.fit(items, { typeField: 3 }), TypeError);
});

test("a misspelled word finds what was meant", async () => {
  const menu = await tekmor.fit(items, { typeField: "kind" });
  const { results, corrected } = await menu.screen("analist");
  assert.deepEqual([results[0].label, corrected], ["Data analyst", { analist: "analyst" }]);
  assert.deepEqual((await menu.screen("analyst")).corrected, {});
  assert.equal((await menu.screen("anlys", { typing: true })).results[0].label, "Data analyst");
  await menu.tune({ spelling: 0 });
  assert.equal((await menu.screen("analist")).matched, false);
});
