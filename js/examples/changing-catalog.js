/**
 * Keep a saved menu in step with a catalog that changes: `node examples/changing-catalog.js`.
 *
 * Run this every night, or whenever the catalog changes. The menu keeps its headings, so people still
 * find things where they were.
 */

import { fit, load } from "tekmor";

/** Makes the menu hold exactly what the catalog holds. */
async function bringUpToDate(menu, catalog) {
  const here = new Set(menu.items.map((item) => item.id));
  const now = new Set(catalog.map((row) => row.id));
  const gone = [...here].filter((id) => !now.has(id));
  await menu.remove(gone);
  const changed = await menu.update(catalog.filter((row) => here.has(row.id))); // skips what is the same
  const filed = await menu.add(catalog.filter((row) => !here.has(row.id)));
  console.log(`${gone.length} gone, ${changed.length} changed, ${filed.length} new`);
}

const yesterday = [
  { id: "a1", name: "Claw hammer", text: "Drives and pulls nails" },
  { id: "a2", name: "Spirit level", text: "Shows whether a shelf or picture is straight" },
  { id: "a3", name: "Tulip bulbs", text: "Plant in autumn, flowers in spring" },
  { id: "a4", name: "Garden rake", text: "Gathers leaves and cut grass" },
];
const today = [
  { id: "a1", name: "Claw hammer", text: "Drives and pulls nails" },
  { id: "a2", name: "Laser level", text: "Draws a straight line of light across a wall" },
  { id: "a4", name: "Garden rake", text: "Gathers leaves and cut grass" },
  { id: "a5", name: "Cake pans", text: "Bakes round and square cakes" },
];

const saved = (await fit(yesterday)).save(); // text, to keep in a file or a database

const menu = await load(saved);
await bringUpToDate(menu, today);

const health = await menu.health();
if (health.retrain) {
  // Many new things, or a category that has grown too long.
  const draft = await menu.retrain();
  console.log("A retrain would add", draft.diff().added, "and remove", draft.diff().removed);
  await draft.accept(); // or look at draft.top() first, and decide yourself
}
console.log(`${menu.items.length} items, ${menu.save().length} letters to save`);
