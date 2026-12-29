/** Check a menu in numbers, before anyone sees it: `node examples/check-a-menu.js`. */

import { fit } from "tekmor";

const rooms = { Kitchen: "cooking", Garden: "growing", Garage: "repairs", Office: "work" };
const things = ["shelf", "lamp", "box", "table", "chair", "hook", "clock", "basket", "stool", "tray"];
const items = Object.entries(rooms).flatMap(([room, use]) =>
  things.map((thing) => ({
    id: `${room}-${thing}`.toLowerCase(),
    name: `${room} ${thing}`,
    text: `A ${thing} for ${use}`,
    fields: { room },
  })),
);
const menu = await fit(items);

// Is everything in it?
const { size } = await menu.top();
console.log(`${size} of ${items.length} items are in the menu`);

// How is it built, and is anything out of place?
const { categories, levels, repeated, weak, retrain } = await menu.health();
console.log(`${categories} categories on ${levels} levels, ${repeated} items in more than one`);
console.log(`${weak.length} new items fit badly, retrain: ${retrain}`);

// Do searches find what they should? Write down what people type, and the id that would do.
const cases = { "kitchen clock": "kitchen-clock", "garden chairs": "garden-chair", "lamp for work": "office-lamp" };
let found = 0;
for (const [typed, id] of Object.entries(cases)) {
  const { results } = await menu.screen(typed); // the 3 to 5 closest
  if (results.some((entry) => entry.id === id)) found += 1;
  else console.log(`"${typed}" does not show ${id}`);
}
console.log(`${found} of ${Object.keys(cases).length} searches show the right thing`);
