/** Compiles the core for the package: `npm run build`. Needs Rust with `wasm32-unknown-unknown`. */

import { execFileSync } from "node:child_process";
import { copyFileSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const target = "wasm32-unknown-unknown";

/** One version of the core, as a file and inside a script, packed so that it is no larger that way. */
function build(name, script, profile, ...more) {
  const asked = ["build", "--locked", "-p", "tekmor-js", "--target", target, "--profile", profile, ...more];
  execFileSync("cargo", asked, { cwd: here("../"), stdio: "inherit" });
  const made = here(`../target/${target}/${profile}/tekmor_js.wasm`);
  copyFileSync(made, here(name));
  const packed = gzipSync(readFileSync(made), { level: 9 });
  writeFileSync(here(`src/${script}`), `export default "${packed.toString("base64")}";\n`);
}

build("tekmor.wasm", "wasm.js", "small");
build("tekmor-search.wasm", "search-wasm.js", "smallest", "--no-default-features");
for (const name of ["LICENSE", "THIRD-PARTY-NOTICES"]) copyFileSync(here(`../${name}`), here(name));
