/** The core that does everything. */

import { Core } from "./core.js";

export const core = new Core(() => import("./wasm.js"));

/** Loads the core early, or from a place of your own. Everything that needs it does so by itself. */
export function ready(options) {
  return core.ready(options);
}
