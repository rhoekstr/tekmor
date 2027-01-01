/**
 * A menu that a coding agent wrote itself: `node examples/written-by-an-agent.js`. It calls no language model
 * and needs no key.
 *
 * It is for the website of a town library. The agent read the pages and wrote `library_pages.json`: for each
 * page what it is, the words that people would type for it, and the heading they would look under. This
 * program is the build step. The page in the browser only opens the file that it saves.
 */

import { readFile } from "node:fs/promises";
import { fit } from "tekmor";
import { load } from "tekmor/search";

// The agent's work is in this file, so the next build needs no agent.
const pages = JSON.parse(await readFile(new URL("../../examples/library_pages.json", import.meta.url), "utf8"));
const built = await fit(
  pages.map(({ id, name, about, words, heading, type }) => ({
    id,
    name,
    text: `${about}\n${words}`,
    fields: { heading, type },
  })),
  { headingField: "heading", typeField: "type" }, // the headings are the whole menu, and nothing is added
);

// Check the work. Write down what strangers would type, and the page that answers it.
const { unplaced, crowded } = await built.health();
console.log(`${unplaced.length} pages need another heading, ${crowded.length} lists are long`);
const cases = {
  eviction: "/legal",
  "somthing for my toddler": "/storytime",
  "laid off": "/jobs",
  "no internet at home": "/wifi",
  "i forgot my password": "/pin",
  "beginner laptop class": "/computers",
};
let found = 0;
for (const [typed, id] of Object.entries(cases)) {
  const { results } = await built.screen(typed);
  if (results.some((entry) => entry.id === id)) found += 1;
  else console.log(`"${typed}" does not show ${id}: add words to that page`);
}
console.log(`${found} of ${Object.keys(cases).length} searches show the right page`);

// In a build script, write this to a file that your site serves, such as public/menu.json.
const saved = built.save();

// In the browser: const menu = await load(await (await fetch("/menu.json")).text());
const menu = await load(saved);
for (const heading of (await menu.top()).options) console.log(`› ${heading.label} (${heading.size})`);
const { results, menus, guesses } = await menu.screen("toddl", { typing: true });
const close = results.filter((entry) => !guesses.includes(entry.id)); // the others share no word with it
for (const entry of close) console.log(`${entry.label} (${entry.type}): ${entry.text.split("\n")[0]}`);
console.log(`› ${menus.map((heading) => heading.label).join("  › ")}`);
