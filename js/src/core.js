/** Loads the compiled core, and puts questions to it. `crates/js` is the other side. */

import { errorOf } from "./errors.js";

let core;
let loading;

/**
 * Loads the core. Everything that needs it does so by itself, so call this only to load it early or
 * from a place of your own.
 */
export function ready({ wasm } = {}) {
  loading ??= load(wasm).then(
    (made) => {
      core = made;
    },
    (error) => {
      loading = undefined; // So that it can be tried again.
      throw error;
    },
  );
  return loading;
}

async function load(given) {
  let source = await given;
  if (source === undefined) {
    const { default: inside } = await import("./wasm.js");
    source = Uint8Array.from(atob(inside), (letter) => letter.charCodeAt(0));
  } else if (typeof source === "string" || source instanceof URL) {
    source = await fetch(source);
  }
  if (typeof Response !== "undefined" && source instanceof Response) {
    if (!source.ok) throw new Error(`The core could not be loaded: ${source.status} from ${source.url}`);
    source = await source.arrayBuffer();
  }
  const made = await WebAssembly.instantiate(source, {});
  return (made.instance ?? made).exports;
}

const written = new TextEncoder();
const read = new TextDecoder();
const NOTHING = new Uint8Array();

/** The answer to one question. The core must be loaded. */
export function ask(name, ...given) {
  return askWith(NOTHING, name, ...given);
}

/** The same, with bytes that are too many for JSON. */
export function askWith(extra, name, ...given) {
  const question = written.encode(JSON.stringify([name, ...given]));
  const [asked, more] = [put(question), put(extra)];
  const at = core.call(asked, question.length, more, extra.length) >>> 0;
  core.clear(asked, question.length);
  core.clear(more, extra.length);
  const size = new DataView(core.memory.buffer).getUint32(at, true);
  const answer = read.decode(new Uint8Array(core.memory.buffer, at + 4, size));
  core.clear(at, size + 4);
  const { made, error } = JSON.parse(answer);
  if (error) throw errorOf(error);
  return made;
}

function put(bytes) {
  const at = core.room(bytes.length) >>> 0;
  new Uint8Array(core.memory.buffer).set(bytes, at);
  return at;
}

const forgotten =
  typeof FinalizationRegistry === "undefined"
    ? undefined
    : new FinalizationRegistry((number) => ask("drop", number));

/** Has the core let go of what has this number when nothing uses `owner` any more. */
export function held(owner, number) {
  forgotten?.register(owner, number, owner);
  return number;
}

/** Has the core let go of it now. */
export function letGo(owner, number) {
  forgotten?.unregister(owner);
  ask("drop", number);
}
