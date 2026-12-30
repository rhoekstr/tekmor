/** Loads the compiled core, and puts questions to it. `crates/js` is the other side. */

import { chosen } from "./checks.js";
import { TekmorError, errorOf } from "./errors.js";

let core;
let loading;

/**
 * Loads the core. Everything that needs it does so by itself, so call this only to load it early or
 * from a place of your own.
 */
export function ready(options) {
  const { wasm } = chosen(options, ["wasm"]);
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
    const letters = atob(inside);
    source = new Uint8Array(letters.length);
    for (let n = 0; n < letters.length; n += 1) source[n] = letters.charCodeAt(n);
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
  const question = written.encode(whole(JSON.stringify([name, ...given])));
  try {
    return answered(question, extra);
  } catch (error) {
    if (!(error instanceof WebAssembly.RuntimeError)) throw error;
    throw new TekmorError(
      "Tekmor's core has stopped, most likely for want of memory. Start the page or the program again.",
      { cause: error },
    );
  }
}

function answered(question, extra) {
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

const HALF = /\\ud[89a-f]/;
const ESCAPED = /\\(?:(ud[89a-f][0-9a-f]{2})|[^])/g;

/** This JSON without half characters, as of a cut emoji, which the core cannot read. */
function whole(json) {
  return HALF.test(json) ? json.replace(ESCAPED, (found, half) => (half ? "" : found)) : json;
}

function put(bytes) {
  const at = core.room(bytes.length) >>> 0;
  new Uint8Array(core.memory.buffer).set(bytes, at);
  return at;
}

const forgotten =
  typeof FinalizationRegistry === "undefined"
    ? undefined
    : new FinalizationRegistry((number) => {
        try {
          ask("drop", number);
        } catch {
          // The core has stopped. The next call says so, and nobody could catch it here.
        }
      });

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
