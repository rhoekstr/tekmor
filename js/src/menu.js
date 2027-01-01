/** What an app uses to build a menu and keep it going. */

import { checkedCount, checkedField, checkedItems, checkedNumbers, chosen, idList } from "./checks.js";
import { smallEmbedderIn, wordsEmbedder } from "./embedders.js";
import { core } from "./full.js";
import { OURS, SearchMenu, brought, opened } from "./readable.js";

/** Questions for a model at once, unless the app says otherwise. */
const WORKERS = 16;

/** A layered menu. Only `fit` and an accepted `retrain` create or change its categories. */
export class Menu extends SearchMenu {
  /** File new items into the categories that suit them best. Categories never change. */
  async add(items, options) {
    return this.#fed("menu.add", items, options);
  }

  /** Take in new versions of items that are here already, and say which of them changed. */
  async update(items, options) {
    return this.#fed("menu.update", items, options);
  }

  /** Take items out. A category may be left short, and `health` will say so. */
  async remove(ids) {
    const gone = idList(ids);
    await this._change(() => this._core.ask("menu.remove", this._number, gone));
  }

  /** What is straining since the last fit. Reading it changes nothing. */
  async health() {
    return this._host.run(this._core.ask("ask.health", this._number));
  }

  /** Build the menu again from the items it holds now. Nothing changes until `accept`. */
  async retrain(options) {
    const names = ["refreshLookalikes", "showSearches", "workers"];
    const { refreshLookalikes = false, showSearches = false, workers = WORKERS } = chosen(options, names);
    const atOnce = checkedCount(workers, "workers", 1);
    const job = this._core.ask("menu.retrain", this._number, refreshLookalikes, showSearches, atOnce);
    const number = await this._host.run(job);
    return new Draft(OURS, number, this._core, (draft) =>
      this._change(() => this._core.ask("draft.accept", draft(), this._number)),
    );
  }

  /** Go back to the menu as it was before the last accepted retrain. */
  async undo() {
    await this._change(() => this._core.ask("menu.undo", this._number));
  }

  /** The menu as text, with everything in it but the models. `load` reads it, and so does Python. */
  save() {
    return this._core.ask("menu.save", this._number);
  }

  #fed(name, items, options) {
    const { workers = WORKERS } = chosen(options, ["workers"]);
    const [rows, atOnce] = [checkedItems(items), checkedCount(workers, "workers", 1)];
    return this._change(() => this._host.run(this._core.ask(name, this._number, rows, atOnce)));
  }
}

/** A retrained copy. The menu stays as it is until `accept`. */
class Draft {
  #core;
  #number;
  #accept;

  constructor(ours, number, core, accept) {
    if (ours !== OURS) throw new TypeError("Use menu.retrain to make a draft.");
    this.#core = core;
    this.#number = core.held(this, number);
    this.#accept = accept;
  }

  top() {
    return this.#core.ask("draft.top", this.#number);
  }

  /** What accepting it would change. */
  diff() {
    return this.#core.ask("draft.diff", this.#number);
  }

  async accept() {
    await this.#accept(() => this.#number); // Kept in use until then, so that it is not let go.
  }
}

const BROUGHT = ["embedder", "llm", "planner", "search", "language", "warn", "tuning", "typeField"];

/**
 * Build a menu. Each item needs an `id` and a `text`, and may have a `name`.
 *
 * A coding agent can write the menu itself, without a language model or a key: it puts a heading in a field
 * of every item and names that field in `headingField`.
 */
export async function fit(items, given) {
  const options = chosen(given, [...BROUGHT, "effort", "headingField", "multipleHomes", "workers"]);
  const { effort, tuning, multipleHomes = true, workers = WORKERS } = options;
  const fields = [checkedField(options.typeField), checkedField(options.headingField, "headingField")];
  const rows = checkedItems(items);
  const atOnce = checkedCount(workers, "workers", 1);
  const [costs, settings] = [checkedNumbers(effort, "effort"), checkedNumbers(tuning, "the tuning")];
  await core.ready();
  const [host, tools] = brought(core, options, options.embedder ?? wordsEmbedder());
  const job = core.ask("menu.fit", rows, ...tools, atOnce, costs, settings, multipleHomes, ...fields);
  return new Menu(OURS, await host.run(job), host, core);
}

/** Read a saved menu. `tuning` and `typeField` take the place of what it was saved with. */
export async function load(text, given) {
  return opened(core, Menu, text, chosen(given, BROUGHT));
}

/** Small and fast, and knows what words mean. */
export function smallEmbedder(options) {
  return smallEmbedderIn(core, options);
}
