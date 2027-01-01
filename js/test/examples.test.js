/** The programs in examples/ and in the README must run, and print what they promise. */

import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const cwd = fileURLToPath(new URL("..", import.meta.url));
const run = async (...given) => (await promisify(execFile)(process.execPath, given, { cwd })).stdout;

const PROMISED = {
  shop: /hang a picture"\n +Spirit level \(Hand tools\), \$15\n[^]*Painting: Paint roller, Masking tape/,
  "changing-catalog": /1 gone, 1 changed, 1 new\n[^]*4 items/,
  "check-a-menu": /40 of 40 items[^]*3 of 3 searches/,
};

for (const [name, promised] of Object.entries(PROMISED)) {
  test(`examples/${name}.js`, async () => assert.match(await run(`examples/${name}.js`), promised));
}

test("the first example in the README", async () => {
  const readme = readFileSync(new URL("../README.md", import.meta.url), "utf8");
  const code = /```js\n([^]*?)```/.exec(readme)[1];
  assert.match(await run("--input-type=module", "-e", code), /Spirit level/);
});
