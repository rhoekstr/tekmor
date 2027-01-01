import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { core } from "../src/full.js";
import * as tekmor from "../src/index.js";

const { items: ODDS } = JSON.parse(readFileSync(new URL("both.json", import.meta.url)));
const TOPICS = ["whale", "clock", "bread", "tent", "lamp"];
const ITEMS = Array.from({ length: 60 }, (_, n) => ({ id: `i${n}`, text: `${TOPICS[n % 5]} ${n}` }));
const ids = (options) => options.map((option) => option.id);
const quiet = { warn: () => undefined };

test("a menu shows, opens and finds things", async () => {
  const menu = await tekmor.fit(ITEMS);
  const top = await menu.top();
  assert.equal(top.size, 60);
  const screen = await menu.screen({ typed: "whale", page: null });
  assert.ok(screen.matched);
  assert.ok(screen.results.every((entry) => entry.text.startsWith("whale")));
  assert.deepEqual(screen.options, [...screen.results, ...screen.more, ...screen.menus]);
  const heading = top.options.find((option) => option.kind === "heading");
  const opened = await menu.open(heading.id, { limit: 2 });
  assert.equal(opened.heading.title, heading.title);
  assert.equal(opened.items.length, 2);
  assert.ok(menu.path("i0").length > 0);
});

test("a saved menu opens as it was", async () => {
  const menu = await tekmor.fit(ITEMS, { tuning: { things: 0.25 } });
  menu.record({ found: "i5", context: "sea animal" });
  const again = await tekmor.load(menu.save());
  assert.deepEqual(await again.top(), await menu.top());
  assert.deepEqual(again.items, menu.items);
  assert.deepEqual(again.visits, [{ chosen: [], found: "i5", context: "sea animal" }]);
  assert.equal(again.tuning.things, 0.25);
  await assert.rejects(tekmor.load("{}"), tekmor.SavedMenuError);
});

test("one setting can be changed alone", async () => {
  const menu = await tekmor.fit(ITEMS, { tuning: { things: 0.25 } });
  await menu.tune({ visits: 0 });
  assert.deepEqual([menu.tuning.things, menu.tuning.visits], [0.25, 0]);
  await assert.rejects(menu.tune({ nonsense: 1 }), TypeError);
  await assert.rejects(menu.tune({ visits: NaN }), TypeError);
});

test("changes come one after the other, and none is lost", async () => {
  const menu = await tekmor.fit(ITEMS);
  const more = Array.from({ length: 8 }, (_, n) => ({ id: `n${n}`, text: `bread roll ${n}` }));
  const filed = await Promise.all(more.map((item) => menu.add([item])));
  assert.equal(menu.items.length, 68);
  assert.equal(filed[0][0].itemId, "n0");
  assert.deepEqual(await menu.update([{ id: "n0", text: "a brass clock" }]), ["n0"]);
  await menu.remove(["n1"]);
  assert.equal(menu.items.length, 67);
  await assert.rejects(menu.add([{ id: "i0", text: "again" }]), tekmor.CatalogError);
  assert.equal((await menu.health()).items, 67);
});

test("a retrain changes nothing until it is accepted, and can be undone", async () => {
  const menu = await tekmor.fit(ITEMS);
  await menu.add(Array.from({ length: 20 }, (_, n) => ({ id: `k${n}`, text: `kite ${n}` })));
  const before = await menu.top();
  const draft = await menu.retrain();
  assert.deepEqual(await menu.top(), before);
  assert.ok(draft.diff().moved.length > 0);
  await draft.accept();
  assert.deepEqual(await menu.top(), draft.top());
  await menu.undo();
  assert.deepEqual(await menu.top(), before);
});

test("a view shows only what one person may see, and follows the menu", async () => {
  const menu = await tekmor.fit(ITEMS);
  const view = menu.seenBy((id) => id !== "i0");
  assert.ok(!ids(await view.search("whale", { limit: 60 })).includes("i0"));
  assert.throws(() => view.path("i0"));
  await menu.add([{ id: "new", text: "whale song" }]);
  assert.ok(ids(await view.search("whale song")).includes("new"));
  assert.throws(() => menu.seenBy(() => "yes"), TypeError);
  assert.throws(() => menu.seenBy("i0"), TypeError);
});

test("a recommender hears where someone is, and puts things in order", async () => {
  const menu = await tekmor.fit(ODDS);
  const top = await menu.top();
  const heading = top.options.find((option) => option.kind === "heading");
  let spot;
  const likes = async (asked) => {
    spot = asked;
    return [asked.items.at(-1)];
  };
  const opened = await menu.open(heading.id, { likes });
  assert.equal(spot.path.at(-1).id, heading.id);
  assert.equal(opened.items[0].id, spot.items.at(-1));
  assert.deepEqual(
    ids((await menu.open(heading.id, { likes: new Map([[spot.items.at(-1), 3]]) })).items),
    ids(opened.items),
  );
  const [first, second] = spot.items;
  const strong = { [first]: -Infinity, [second]: Infinity };
  assert.equal((await menu.open(heading.id, { likes: strong })).items[0].id, second);
  await assert.rejects(menu.search("red", { likes: { i1: NaN } }), TypeError);
});

test("the menu goes without a search or recommender that fails", async () => {
  const heard = [];
  const search = async () => {
    throw new Error("down");
  };
  const menu = await tekmor.fit(ITEMS, { search, warn: (message) => heard.push(message) });
  const likes = () => {
    throw new Error("down too");
  };
  assert.ok((await menu.screen("whale", { likes })).results.length > 0);
  assert.equal(heard.length, 2);
});

test("an app's own search and embedder are used", async () => {
  const letters = "abcdefghijklmnopqrstuvwxyz";
  const embedder = {
    name: "letters",
    vectors: async (texts) => texts.map((text) => Array.from(letters, (one) => text.split(one).length)),
  };
  const menu = await tekmor.fit(ITEMS, { embedder, search: () => ["i7"] });
  assert.deepEqual(ids((await menu.screen("whale")).more), ["i7"]);
  await assert.rejects(tekmor.load(menu.save()), /made with letters/);
  assert.equal((await tekmor.load(menu.save(), { embedder })).items.length, 60);
  const bad = { name: "bad", vectors: (texts) => texts.slice(1).map(() => [1]) };
  await assert.rejects(tekmor.fit(ITEMS, { embedder: bad }), /one row of numbers/);
});

test("another language brings its own words and labels", async () => {
  const language = { name: "Shouting", words: (text) => text.toUpperCase().split(" "), similar: "Gleich" };
  const menu = await tekmor.fit(ITEMS, { language });
  assert.ok((await menu.beside("i0")).some((one) => one.title === "Gleich"));
  await assert.rejects(tekmor.load(menu.save()), tekmor.SavedMenuError);
  await assert.rejects(tekmor.fit(ITEMS, { language: { colour: "red" } }), TypeError);
});

test("a model's own error reaches the app", async () => {
  const error = new tekmor.ModelError("no credit");
  const llm = { name: "poor", complete: () => Promise.reject(error) };
  await assert.rejects(tekmor.fit(ITEMS, { llm }), (raised) => raised === error);
  const broken = { name: "broken", complete: () => Promise.reject(new TypeError("a bug")) };
  await assert.rejects(tekmor.fit(ITEMS, { llm: broken }), /a bug/);
});

test("a person does not wait for a slow model", async () => {
  const saved = (await tekmor.fit(ITEMS)).save();
  const llm = { name: "slow", complete: () => new Promise((done) => setTimeout(done, 300, "{}")) };
  const menu = await tekmor.load(saved, { llm, ...quiet });
  const since = performance.now();
  const start = await menu.place("whale", { seconds: 0.02 });
  assert.ok(performance.now() - since < 250);
  assert.equal(start.source, "embeddings");
});

test("what is no item is named", async () => {
  const wrong = [
    [[{ id: 1, text: "x" }], /Item 0: id/],
    [[{ id: "a" }], /Item 0 has no text/],
    [[{ id: "a", text: "x", price: 3 }], /has "price".*"fields"/],
    [[{ id: "a", text: "x", fields: { price: 3 } }], /the field "price" must be text, not 3/],
    [[{ id: "a", text: "\ud83d" }], /half a character/],
    [[{ id: "a", text: "x" }, { id: "a", text: "y" }], /a/],
  ];
  for (const [items, message] of wrong) {
    await assert.rejects(tekmor.fit(items), (error) => {
      assert.ok(error instanceof tekmor.CatalogError);
      assert.match(error.message, message);
      return true;
    });
  }
  await assert.rejects(tekmor.fit("abc"), TypeError);
});

test("the package and its core have one version", async () => {
  const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url)));
  await tekmor.ready();
  assert.equal(core.ask("about").version, version);
});

test("an option with a wrong name is refused, and so is a forgotten await", async () => {
  await assert.rejects(tekmor.fit(ITEMS, { embeder: null }), /no option "embeder"/);
  const menu = await tekmor.fit(ITEMS);
  await assert.rejects(menu.search("whale", 5), TypeError);
  await assert.rejects(menu.screen("whale", { results: 1 }), /layout/);
  await assert.rejects(menu.screen(Promise.resolve("whale")), /Await it/);
  await assert.rejects(menu.screen("whale", { likes: Promise.resolve([]) }), /Await it/);
  await assert.rejects(menu.screen("whale", { layout: { results: -1 } }), RangeError);
  assert.throws(() => menu.record({ find: "i1" }), TypeError);
  assert.deepEqual(await menu.screen(new Map([["typed", "whale"]])), await menu.screen("whale"));
  assert.equal((await menu.search("whale", { limit: Number.MAX_SAFE_INTEGER })).length, 60);
});

test("half an emoji does no harm wherever it comes from", async () => {
  const words = (text) => text.split("");
  const menu = await tekmor.fit(ITEMS, { language: { name: "letters", words } });
  assert.ok((await menu.search("whale 🐋")).length > 0);
  const heard = [];
  const other = await tekmor.fit(ITEMS, { warn: (message) => heard.push(message) });
  const likes = () => {
    throw new Error("cut \ud83d here");
  };
  assert.equal((await other.screen("whale", { likes })).results[0].text.startsWith("whale"), true);
  assert.equal(heard.length, 1);
  assert.throws(() => menu.path('\\ud83d"\ud83d'), /\\\\ud83d/);
});

test("a closed menu says so", async () => {
  const menu = await tekmor.fit(ITEMS);
  menu.close();
  await assert.rejects(menu.search("whale"), /closed/);
});

test("a menu opened by words alone still belongs to its embedder", async () => {
  const embedder = { name: "own", vectors: (texts) => texts.map((text) => [text.length, 1]) };
  const saved = (await tekmor.fit(ITEMS, { embedder })).save();
  const borrowed = await tekmor.load(saved, { embedder: tekmor.wordsEmbedder() });
  assert.equal(JSON.parse(borrowed.save()).embedder, "own");
  await tekmor.load(borrowed.save(), { embedder });
});

test("an error of an app's own kind counts as what it is, and workers limit an update", async () => {
  class Policy extends tekmor.RefusalError {}
  let [now, most] = [0, 0];
  const model = {
    name: "careful",
    async complete() {
      most = Math.max(most, (now += 1));
      await new Promise((done) => setTimeout(done, 1));
      now -= 1;
      throw new Policy("not that one");
    },
  };
  // Python built this one with a model, so new things are described by one too.
  const saved = readFileSync(new URL("python.tekmor.json", import.meta.url), "utf8");
  const menu = await tekmor.load(saved, { llm: model });
  const more = Array.from({ length: 40 }, (_, n) => ({ id: `n${n}`, text: `new thing ${n}` }));
  assert.equal((await menu.add(more, { workers: 2 })).length, 40);
  assert.equal(most, 2);
  await assert.rejects(menu.update([], { workers: 0 }), RangeError);
});
