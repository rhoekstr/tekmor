/** What an app uses: build a menu, open it in the right place, and keep it going. */

import {
  checkedCount,
  checkedItems,
  checkedLayout,
  checkedNumbers,
  checkedSight,
  chosen,
  idList,
  layersOf,
  scored,
  typed,
  whole,
} from "./checks.js";
import { ask, held, letGo, ready } from "./core.js";
import { embedderNamed, numberOf, wordsEmbedder } from "./embedders.js";
import { Host } from "./host.js";

/** Questions for a model at once, unless the app says otherwise. */
const WORKERS = 16;
/** Only code in this file can make a menu, a view or a draft. */
const OURS = Symbol("ours");

/** The questions, for the whole menu and for what one person may see. */
class Readable {
  /** The number of what answers, in the core. */
  _number;
  _host;

  /** The whole menu. Branches for the other ways people look, such as "Authors", come last. */
  top() {
    return this.#asked("top");
  }

  /** Search results with the menus around them, each part as long as `layout` says. */
  async screen(context, options) {
    const { layout, also, likes } = chosen(options, ["layout", "also", "likes"]);
    const lines = checkedLayout(layout);
    const found = also === undefined || also === null ? null : idList(also);
    const made = await this.#liked("screen", likes, null, layersOf(context), lines, found);
    return { ...made, options: [...made.results, ...made.more, ...made.menus] };
  }

  /** Where to open the menu for this person: likely items first, then the best branches. */
  async place(context, options) {
    const { seconds = 0, likes } = chosen(options, ["seconds", "likes"]);
    if (seconds !== null && !(seconds >= 0)) throw new RangeError("seconds must be 0 or more, or null.");
    return this.#liked("place", likes, seconds, layersOf(context), seconds === null || seconds > 0);
  }

  /** What is in one category, the likeliest things first and at most `limit` of them. */
  async open(id, options) {
    const { context, limit, likes } = chosen(options, ["context", "limit", "likes"]);
    const count = limit === undefined || limit === null ? null : checkedCount(limit, "limit");
    const made = await this.#liked("open", likes, null, id, layersOf(context), count);
    return { ...made, options: [...made.items, ...made.headings] };
  }

  /** What to show next to one item: similar ones, and its fellows in every way people look. */
  async beside(itemId, options) {
    const { limit = 5 } = chosen(options, ["limit"]);
    return this.#asked("beside", itemId, checkedCount(limit, "limit"));
  }

  /** The things closest to these words, in meaning and in wording. */
  async search(text, options) {
    const { limit = 20, likes } = chosen(options, ["limit", "likes"]);
    return this.#liked("search", likes, null, typed(text), checkedCount(limit, "limit"));
  }

  /** The titles above an item. */
  path(itemId) {
    return ask("ask.path", this._number, itemId);
  }

  async #asked(name, ...given) {
    return this._host.run(ask(`ask.${name}`, this._number, ...given));
  }

  /** The answer to a question that a recommender may have a say in. */
  async #liked(name, likes, seconds, ...given) {
    const asks = typeof likes === "function";
    const said = asks || (likes === undefined || likes === null ? false : scored(likes));
    const job = ask(`ask.${name}`, this._number, ...given, said);
    return this._host.run(job, { likes, seconds });
  }
}

/** A layered menu. Only `fit` and an accepted `retrain` create or change its categories. */
export class Menu extends Readable {
  /** The last change, which the next one waits for, so that both are kept. */
  #changing = Promise.resolve();

  constructor(ours, number, host) {
    if (ours !== OURS) throw new TypeError("Use fit or load to make a menu.");
    super();
    this._number = held(this, number);
    this._host = host;
  }

  get items() {
    return ask("ask.items", this._number);
  }

  /** The latest recorded visits, as many as the menu remembers. */
  get visits() {
    return ask("menu.visits", this._number);
  }

  /** How this menu ranks things, opens and learns. Change it with `tune`. */
  get tuning() {
    return ask("menu.tuning", this._number);
  }

  /** The menu as one person may see it, with everything in it that only reads. */
  seenBy(canSee) {
    return new View(OURS, this, checkedSight(canSee));
  }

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
    await this.#change(() => ask("menu.remove", this._number, gone));
  }

  /** Rank, open and learn by these settings from now on. Those left out stay as they are. */
  async tune(settings) {
    checkedNumbers(settings, "the tuning");
    await this.#change(() => ask("menu.tune", this._number, settings));
  }

  /** What is straining since the last fit. Reading it changes nothing. */
  async health() {
    return this._host.run(ask("ask.health", this._number));
  }

  /** Remember one person's path. It counts from the next search on. */
  record(visited) {
    const { chosen: opened, found, context } = chosen(visited, ["chosen", "found", "context"]);
    const visit = { chosen: idList(opened ?? []).map(whole), found: typed(found), context: typed(context) };
    ask("menu.record", this._number, { ...visit, found: visit.found || null, context: visit.context || null });
  }

  /** Build the menu again from the items it holds now. Nothing changes until `accept`. */
  async retrain(options) {
    const names = ["refreshLookalikes", "showSearches", "workers"];
    const { refreshLookalikes = false, showSearches = false, workers = WORKERS } = chosen(options, names);
    const atOnce = checkedCount(workers, "workers", 1);
    const job = ask("menu.retrain", this._number, refreshLookalikes, showSearches, atOnce);
    const number = await this._host.run(job);
    return new Draft(OURS, number, (draft) =>
      this.#change(() => ask("draft.accept", draft(), this._number)),
    );
  }

  /** Go back to the menu as it was before the last accepted retrain. */
  async undo() {
    await this.#change(() => ask("menu.undo", this._number));
  }

  /** The menu as text, with everything in it but the models. `load` reads it, and so does Python. */
  save() {
    return ask("menu.save", this._number);
  }

  /** Frees its memory now, or with the last of its views. Without this, that happens some time later. */
  close() {
    letGo(this, this._number);
  }

  #fed(name, items, options) {
    const { workers = WORKERS } = chosen(options, ["workers"]);
    const [rows, atOnce] = [checkedItems(items), checkedCount(workers, "workers", 1)];
    return this.#change(() => this._host.run(ask(name, this._number, rows, atOnce)));
  }

  #change(work) {
    const done = this.#changing.then(work);
    this.#changing = done.catch(() => undefined);
    return done;
  }
}

/** A menu as one person sees it. It follows the menu when that changes. */
class View extends Readable {
  #menu;
  #sees;
  #made;

  constructor(ours, menu, sees) {
    if (ours !== OURS) throw new TypeError("Use menu.seenBy to make a view.");
    super();
    this.#menu = menu;
    this.#sees = sees;
    this._host = menu._host;
    Object.defineProperty(this, "_number", { get: () => this.#now() });
    this.#now(); // So that what is wrong with canSee is said at once.
  }

  #now() {
    if (this.#made === undefined || !ask("menu.isFresh", this.#made)) {
      const seen = ask("menu.itemIds", this.#menu._number).filter((id) => this.#sees(id));
      const made = ask("menu.seenBy", this.#menu._number, seen);
      if (this.#made !== undefined) letGo(this, this.#made);
      this.#made = held(this, made);
    }
    return this.#made;
  }

  /** Frees its memory now. Without this, that happens some time after the last use. */
  close() {
    letGo(this, this.#made);
  }
}

/** A retrained copy. The menu stays as it is until `accept`. */
class Draft {
  #number;
  #accept;

  constructor(ours, number, accept) {
    if (ours !== OURS) throw new TypeError("Use menu.retrain to make a draft.");
    this.#number = held(this, number);
    this.#accept = accept;
  }

  top() {
    return ask("draft.top", this.#number);
  }

  /** What accepting it would change. */
  diff() {
    return ask("draft.diff", this.#number);
  }

  async accept() {
    await this.#accept(() => this.#number); // Kept in use until then, so that it is not let go.
  }
}

const BROUGHT = ["embedder", "llm", "planner", "search", "language", "warn", "tuning"];

/** Build a menu. Each item needs an `id` and a `text`, and may have a `name`. */
export async function fit(items, given) {
  const options = chosen(given, [...BROUGHT, "effort", "multipleHomes", "workers"]);
  const { effort, tuning, multipleHomes = true, workers = WORKERS } = options;
  const rows = checkedItems(items);
  const atOnce = checkedCount(workers, "workers", 1);
  const [costs, settings] = [checkedNumbers(effort, "effort"), checkedNumbers(tuning, "the tuning")];
  await ready();
  const [host, tools] = brought(options, options.embedder ?? wordsEmbedder());
  const job = ask("menu.fit", rows, ...tools, atOnce, costs, settings, multipleHomes);
  return new Menu(OURS, await host.run(job), host);
}

/** Read a saved menu. `tuning` takes the place of the settings it was saved with. */
export async function load(text, given) {
  const options = chosen(given, BROUGHT);
  if (typeof text !== "string") throw new TypeError("Pass the text of a saved menu.");
  const settings = checkedNumbers(options.tuning, "the tuning");
  await ready();
  const [saved, name] = ask("menu.read", text, "This file");
  try {
    const [host, tools] = brought(options, options.embedder ?? embedderNamed(name));
    return new Menu(OURS, ask("menu.open", saved, ...tools, settings), host);
  } finally {
    ask("drop", saved);
  }
}

/** What answers for the app, and what the core needs to know about that. */
function brought({ llm, planner, search, language, warn }, embedder) {
  const own = typeof language?.words === "function" ? language.words : undefined;
  const spoken = language ? { ...language, ...(own && { words: "own" }) } : null;
  const host = new Host({ embedder, llm, planner, search, words: own, warn });
  return [host, [numberOf(embedder), spoken, Boolean(llm), Boolean(search)]];
}
