/** Compiles the core for the package: `npm run build`. Needs Rust with `wasm32-unknown-unknown`. */

import { execFileSync } from "node:child_process";
import { copyFileSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const target = "wasm32-unknown-unknown";

execFileSync("cargo", ["build", "--locked", "-p", "tekmor-js", "--target", target, "--profile", "small"], {
  cwd: here("../"),
  stdio: "inherit",
});
const made = here(`../target/${target}/small/tekmor_js.wasm`);
copyFileSync(made, here("tekmor.wasm"));
for (const name of ["LICENSE", "THIRD-PARTY-NOTICES"]) copyFileSync(here(`../${name}`), here(name));
writeFileSync(here("src/wasm.js"), `export default "${readFileSync(made).toString("base64")}";\n`);
