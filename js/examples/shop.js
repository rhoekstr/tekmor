/** A menu, a search and related products for a small shop: `node examples/shop.js`. */

import { fit } from "tekmor";

// Your own table. Prices, stock and pictures stay here. Tekmor gives back ids to look them up with.
const products = new Map([
  ["sku-101", { name: "Claw hammer", text: "Drives and pulls nails", department: "Hand tools", price: 18 }],
  ["sku-102", { name: "Screwdriver set", text: "Turns screws of every common size", department: "Hand tools", price: 24 }],
  ["sku-103", { name: "Spirit level", text: "Shows whether a shelf or picture is straight", department: "Hand tools", price: 15 }],
  ["sku-104", { name: "Cordless drill", text: "Drills holes and drives screws in wood", department: "Power tools", price: 89 }],
  ["sku-105", { name: "Orbital sander", text: "Sands wood smooth before painting", department: "Power tools", price: 59 }],
  ["sku-106", { name: "Jigsaw", text: "Cuts curves in wood", department: "Power tools", price: 65 }],
  ["sku-107", { name: "Wall paint, white", text: "Covers a room in two coats", department: "Painting", price: 32 }],
  ["sku-108", { name: "Paint roller", text: "Spreads paint on walls and ceilings", department: "Painting", price: 9 }],
  ["sku-109", { name: "Masking tape", text: "Keeps paint off window frames", department: "Painting", price: 4 }],
  ["sku-110", { name: "Garden rake", text: "Gathers leaves and cut grass", department: "Garden", price: 22 }],
  ["sku-111", { name: "Tulip bulbs", text: "Plant in autumn, flowers in spring", department: "Garden", price: 7 }],
  ["sku-112", { name: "Watering can", text: "Waters seedlings gently", department: "Garden", price: 14 }],
]);

const menu = await fit(
  Array.from(products, ([id, { name, text, department }]) => ({ id, name, text, fields: { department } })),
  { typeField: "department" }, // so that each result says which one it is from
);

const show = (option) =>
  option.kind === "heading"
    ? `› ${option.label} (${option.size})`
    : `${option.label} (${option.type}), $${products.get(option.id).price}`;

console.log("The departments");
const departments = (await menu.top()).options.at(-1);
for (const heading of departments.options) console.log("  ", show(heading));

console.log('\nSomeone types "hang a picture"');
const screen = await menu.screen("hang a picture");
for (const option of screen.options) console.log("  ", show(option)); // products to pick, then headings

console.log('\nSomeone is still typing "pai"');
for (const entry of (await menu.screen("pai", { typing: true })).results) console.log("  ", show(entry));

console.log("\nThey open a heading");
const opened = await menu.open(screen.menus[0].id, { context: "hang a picture" });
for (const option of opened.options) console.log("  ", show(option));

console.log("\nOn the page of the white paint");
for (const group of await menu.beside("sku-107", { limit: 3 })) {
  console.log("  ", `${group.title}:`, group.options.map((entry) => entry.label).join(", "));
}
