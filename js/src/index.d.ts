/** Builds menus people can find things in, and opens them at the right place. */

/** One thing in the catalog. `name` is official and is always shown exactly as given. */
export interface Item {
  id: string;
  text: string;
  name?: string;
  fields?: Record<string, string>;
  /** The ID of the item this is a variant of. Variants share one line in a menu. */
  variantOf?: string | null;
}

/** A line in a menu that is a thing, with the IDs of its variants. */
export interface Entry {
  kind: "item";
  id: string;
  /** What to show. */
  label: string;
  name: string;
  text: string;
  itemIds: string[];
  /** What type of thing it is, when the menu was given a `typeField`. If not, it is empty. */
  type: string;
  /**
   * What sets it apart from others in the menu with its name and type: another of its fields, or the
   * heading it stands under. Empty when no other has both. Show it beside the name.
   */
  detail: string;
}

/** A line in a menu that opens. Give its `id` to `menu.open`. */
export interface Heading {
  kind: "heading";
  id: string;
  /** What to show, which says more than the title where the title alone would not do. */
  label: string;
  title: string;
  under: string;
  /** How many things are in it. */
  size: number;
}

/** A heading with what is right under it. */
export interface Category extends Heading {
  options: (Entry | Heading)[];
}

/** A heading with everything below it. */
export interface Tree extends Heading {
  options: (Entry | Tree)[];
}

/** What to show, in parts, so that an app can lay them out its own way. */
export interface Screen {
  results: Entry[];
  /** What the app's own search found that Tekmor's did not. */
  more: Entry[];
  /** Headings that hold what the results do not show. */
  menus: Heading[];
  /**
   * False when nothing here shares a word with what was typed and no earlier visit helps, so the results
   * are only guesses. True promises no more than one shared word: "dog food" finds a food processor.
   */
  matched: boolean;
  /**
   * The IDs of results that are there only because a screen always has a few: they share no word with
   * what was typed, and are far behind the first. Leave them out, or show them apart.
   */
  guesses: string[];
  /**
   * Each word typed that nothing here has, with the one that was searched for in its place, such as
   * `{ satelite: "satellite" }`. Both are in lower case. Show it, so that people can see why they get
   * these results.
   */
  corrected: Record<string, string>;
  /** The results and `more` under a heading for each type, when the layout asks for that. */
  groups: Group[];
  /** All parts as one list. */
  options: (Entry | Heading)[];
}

/** Things of one type, to show under a heading of their own. */
export interface Group {
  /** The type. Empty for things that have none. */
  title: string;
  entries: Entry[];
}

/** One category as it opens: the best few things, the headings below it, and all the others. */
export interface Opened {
  heading: Heading;
  /** What to show first, best first. */
  items: Entry[];
  /** The headings inside this one, always all of them and in their own order. */
  headings: Heading[];
  /** The things past the limit, for a line such as "25 more". */
  rest: Entry[];
  /** What to show, as one list. */
  options: (Entry | Heading)[];
}

/** Where to open the menu, and why. */
export interface Start {
  menu: Category;
  /** For each option shown, the titles above it in the full menu. */
  paths: Record<string, string[]>;
  confidence: "high" | "medium" | "low";
  reason: string;
  source: "llm" | "embeddings";
  /** Things that were not asked for but may serve the same need. Show them under their own heading. */
  related: Entry[];
}

/** How many lines each part of a screen gets. Zero leaves a part out. */
export interface Layout {
  /** At most this many from Tekmor's own search. Usually 5. */
  results?: number;
  /** This many are always shown, and the rest only when they are close behind. Usually 3. */
  fewest?: number;
  /** Lines for what the app's own search adds. Usually 2 when there is such a search. */
  more?: number;
  /** Usually 3. */
  menus?: number;
  /** How far up to look from each place a result stands in. Usually 1. */
  above?: number;
  /** What "close behind" means: at least this much as likely as the first. Usually 0.1. */
  close?: number;
  /**
   * From this many things to pick on, a screen has them in `groups` too, one for each type. A short
   * list reads best with the type beside each name, and a long one with a heading above each type.
   * Without this there are no groups, and 1 always makes them.
   */
  groupFrom?: number;
}

/** What someone typed, or everything the app knows by name, the most important first. */
export type Context =
  | string
  | null
  | undefined
  | Record<string, string | null | undefined>
  | ReadonlyMap<string, string | null | undefined>;

/** A score for each item ID, on any scale, or only the IDs, best first. Items may be left out. */
export type Scored = Record<string, number> | ReadonlyMap<string, number> | Iterable<string>;

/** Where someone is in the menu when a recommender is asked. It holds nothing about who. */
export interface Spot {
  /** What they typed, or what the app said it knows, the most important first. */
  texts: string[];
  /** The headings that lead here, the outermost first. Empty on a screen or in a search. */
  path: Heading[];
  /** The IDs to put in order. For a view, only what that person may see. */
  items: string[];
}

/** The scores of a recommender, or a function that gives them for one spot in the menu. */
export type Likes = Scored | null | ((spot: Spot) => Scored | null | Promise<Scored | null>);

/** One person's path: what they chose, in order, and the item they ended up opening, if any. */
export interface Visit {
  /** The IDs of the headings they opened. Empty for someone who only searched. */
  chosen?: Iterable<string>;
  found?: string | null;
  /** What they typed. Kept only when the app passes it, because it can describe a person. */
  context?: string | null;
}

export interface LanguageModel {
  readonly name: string;
  /**
   * The reply's text. With a shape, a JSON schema, the text is JSON of that shape. Throw a
   * `RefusalError` when the model declines, a `TooLongError` when it is cut off, and a `ModelError`
   * when it cannot be reached.
   */
  complete(system: string, user: string, shape?: object | null): Promise<string> | string;
}

export interface Embedder {
  /** Saved with a menu, because vectors from two models cannot be compared. */
  readonly name: string;
  /** One vector for each text, all equally long. Tekmor remembers them. */
  vectors(texts: string[]): Rows | Promise<Rows>;
}
/** An embedder that comes with Tekmor. The work is done in its core. */
export interface BuiltInEmbedder {
  readonly name: string;
}
export type Rows = ArrayLike<ArrayLike<number>>;

/** The app's own search: the IDs of at most `count` items for this text, best first. */
export type Search = (text: string, count: number) => Iterable<string> | Promise<Iterable<string>>;

/** The words, limits and labels of one language. What is not given is as in English. */
export interface Language {
  /** Saved with a menu, because words split in two ways cannot be compared. */
  name?: string;
  /** Splits a text into the words that count in a search. "plain" fits most languages. */
  words?: "english" | "plain" | ((text: string) => Iterable<string>);
  /** Added to everything the models are told, such as "Write everything in Welsh". */
  note?: string;
  headingWords?: number;
  headingLetters?: number;
  nameWords?: number;
  nameLetters?: number;
  /** Written as "&" in a heading. */
  joining?: string[];
  /** No heading may use these. */
  vague?: string[];
  /** What a model writes when it has nothing to say. */
  nothing?: string[];
  /** Words in names that say nothing about a thing. */
  small?: string[];
  similar?: string;
  other?: string;
  /** With `{}` where its number goes. */
  group?: string;
  everything?: string;
  /** With `{}` where a name goes. */
  closest?: string;
}

/** What it costs a person to use a menu. A build makes that as little as it can. */
export interface Effort {
  openCost?: number;
  readCost?: number;
  backInOpens?: number;
}

/** How a menu ranks things, opens and learns. The guide says what each one does. */
export interface Tuning {
  meaning: number;
  words: number;
  spelling: number;
  visits: number;
  likes: number;
  fade: number;
  doubt: number;
  split: number;
  caution: number;
  alike: number;
  remembered: number;
  shortest: number;
  longest: number;
  things: number;
  trust: number;
  suggestions: number;
  related: number;
  copies: number;
  people: number;
  share: number;
  way: number;
  guess: number;
}

/** What an app brings along for its menu. */
export interface Brought {
  /** Usually `wordsEmbedder()`. A saved menu needs the one it was made with. */
  embedder?: Embedder | BuiltInEmbedder;
  /** Writes the headings and descriptions, and can read a context for `place`. */
  llm?: LanguageModel;
  /** A stronger model for the few questions that decide the shape of the menu. */
  planner?: LanguageModel;
  search?: Search;
  language?: Language;
  /** Hears when a model, search or recommender failed and the menu went without. */
  warn?: (message: string, error: unknown) => void;
}

export interface FitOptions extends Brought {
  effort?: Effort;
  tuning?: Partial<Tuning>;
  /** Whether a thing may stand in more than one place. Usually true. */
  multipleHomes?: boolean;
  /** The field that says what type of thing each item is. Every entry then has that as its `type`. */
  typeField?: string;
  /**
   * The field with the heading each item goes under, such as "Games", or "Games > Puzzles" for a heading
   * inside one. These then are the main menu, in the order they first come up, and nothing is invented
   * beside them. Use it when you can sort the items yourself, as a coding agent can: that needs no language
   * model and no key. " | " puts an item in two places: "Games | Gifts". A heading needs three items or more.
   * `health().unplaced` lists the items that stand under none of their headings.
   *
   *     await fit([{ id: "1", text: "Chess", fields: { topic: "Games" } }, …], { headingField: "topic" });
   */
  headingField?: string;
  /** How many questions a model may get at once. Usually 16. */
  workers?: number;
}

export interface LoadOptions extends Brought {
  /** Takes the place of the settings the menu was saved with. */
  tuning?: Partial<Tuning>;
  /** Takes the place of the field it was saved with, so a menu made without types can get them here. */
  typeField?: string;
}

/** Where `add` put an item. A weak fit is still filed, so that nobody loses it. */
export interface Filed {
  itemId: string;
  path: string[];
  fit: "strong" | "weak";
}

/** What is straining since the last fit. */
export interface Health {
  items: number;
  categories: number;
  levels: number;
  added: number;
  /** How many entries stand in more than one category. */
  repeated: number;
  /** Entries that were filed without a good fit. A retrain finds them a better place, or another heading does. */
  weak: string[];
  /**
   * Categories so long that dividing them would save effort: grown ones, which a retrain divides, and with a
   * `headingField` any. Divide those with a heading inside the heading, such as "Games > Puzzles".
   */
  crowded: string[];
  /** Categories that removals have left with fewer than three options. A retrain puts what is left elsewhere. */
  thin: string[];
  /** Entries whose name could mean two things, with nothing to settle it. */
  unclear: string[];
  /** Entries whose closest lookalikes have changed a good deal since they were described. */
  moved: string[];
  /**
   * Entries that share a name and a type with another, with nothing to tell people which is which. Give
   * them another name, or a field that differs, with `update`.
   */
  sameName: string[];
  /**
   * Entries that stand under none of the headings in their `headingField`, because it was missing, had fewer
   * than three things, or has changed since the menu was built. Retrain after changing headings.
   */
  unplaced: string[];
  /** Whether a retrain is worth looking at. */
  retrain: boolean;
}

/** What a retrain would change. */
export interface Diff {
  added: string[];
  removed: string[];
  renamed: { from: string; to: string }[];
  moved: { itemId: string; from: string[]; to: string[] }[];
  /** Entries whose description would change. */
  described: string[];
  /** Homes that are new because many people looked there first. */
  learned: { itemId: string; path: string[] }[];
}

/** The questions, for the whole menu and for what one person may see. */
export interface Readable {
  /** The whole menu. Branches for the other ways people look, such as "Authors", come last. */
  top(): Promise<Tree>;
  /**
   * Search results with the menus around them, each part as long as `layout` says. Turn `typing` on
   * while someone is still typing, and off when they are done. The last word may then be half a word,
   * so "oh" finds Ohio.
   */
  screen(
    context: Context,
    options?: { layout?: Layout; typing?: boolean; also?: Iterable<string> | null; likes?: Likes },
  ): Promise<Screen>;
  /**
   * Where to open the menu for this person. `seconds` is how long they can wait for the language
   * model: usually 0, which goes without, and null for as long as it takes.
   */
  place(context: Context, options?: { seconds?: number | null; likes?: Likes }): Promise<Start>;
  /** What is in one category, the likeliest things first and at most `limit` of them. Without a limit, all. */
  open(
    id: string,
    options?: { context?: Context; limit?: number | null; likes?: Likes },
  ): Promise<Opened>;
  /** What to show next to one item: similar ones, and its fellows in every way people look. */
  beside(itemId: string, options?: { limit?: number }): Promise<Category[]>;
  /** The things closest to these words, in meaning and in wording. `typing` works as in `screen`. */
  search(
    text: string,
    options?: { limit?: number; typing?: boolean; likes?: Likes },
  ): Promise<Entry[]>;
  /** The titles above an item. */
  path(itemId: string): string[];
  /** Frees its memory now, or with the last of its views. Without this, that happens some time later. */
  close(): void;
}

/** A menu to search and open. Its categories stay as they are. */
export interface SearchMenu extends Readable {
  readonly items: Item[];
  /** The latest recorded visits, as many as the menu remembers. */
  readonly visits: Visit[];
  readonly tuning: Tuning;
  /** The menu as one person may see it: the IDs of what they may see, or a question for each ID. */
  seenBy(canSee: Iterable<string> | ((itemId: string) => boolean)): Readable;
  /** Rank, open and learn by these settings from now on. Those left out stay as they are. */
  tune(settings: Partial<Tuning>): Promise<void>;
  /** Remember one person's path. It counts from the next search on. */
  record(visit: Visit): void;
}

/** A layered menu. Only `fit` and an accepted `retrain` create or change its categories. */
export interface Menu extends SearchMenu {
  /** File new items into the categories that suit them best. Categories never change. */
  add(items: Iterable<Item>, options?: { workers?: number }): Promise<Filed[]>;
  /** Take in new versions of items that are here already, and say which of them changed. */
  update(items: Iterable<Item>, options?: { workers?: number }): Promise<string[]>;
  /** Take items out. A category may be left short, and `health` will say so. */
  remove(itemIds: Iterable<string>): Promise<void>;
  /** What is straining since the last fit. Reading it changes nothing. */
  health(): Promise<Health>;
  /** Build the menu again from the items it holds now. Nothing changes until `accept`. */
  retrain(options?: {
    refreshLookalikes?: boolean;
    showSearches?: boolean;
    workers?: number;
  }): Promise<Draft>;
  /** Go back to the menu as it was before the last accepted retrain. */
  undo(): Promise<void>;
  /** The menu as text, with everything in it but the models. `load` reads it, and so does Python. */
  save(): string;
}

/** A retrained copy. The menu stays as it is until `accept`. */
export interface Draft {
  top(): Tree;
  /** What accepting it would change. */
  diff(): Diff;
  accept(): Promise<void>;
}

/**
 * These items in groups of one type, each where its first item stood. So the best result is still the
 * first. Use it for what `search` and `open` give. `screen` does it when its layout says so.
 */
export function byType(entries: Iterable<Entry>): Group[];

/** Build a menu. */
export function fit(items: Iterable<Item>, options?: FitOptions): Promise<Menu>;
/** Read a saved menu, from here or from Python. */
export function load(saved: string, options?: LoadOptions): Promise<Menu>;
/**
 * Loads the core. Everything that needs it does so by itself, so call this only to load it early, or
 * with `wasm` to load `tekmor/tekmor.wasm` from a place of your own. That may also be its bytes or a
 * compiled `WebAssembly.Module`. Only the first call counts.
 */
export function ready(options?: {
  wasm?: string | URL | object;
}): Promise<void>;

/** Goes by shared words alone. Needs no model, and nothing is downloaded. */
export function wordsEmbedder(): BuiltInEmbedder;
/**
 * Small and fast, and knows what words mean. Its two files are 30 MB, and are kept after the first
 * time. `source` is the address of the folder they are in, for an app that serves them itself.
 */
export function smallEmbedder(options?: { source?: string | URL }): Promise<BuiltInEmbedder>;

/** Any server that speaks the OpenAI chat format: Ollama, LM Studio, llama.cpp or one of your own. */
export class ServerModel implements LanguageModel {
  constructor(
    url: string | URL,
    model: string,
    options?: { key?: string; seconds?: number; tries?: number; maxTokens?: number },
  );
  readonly name: string;
  complete(system: string, user: string, shape?: object | null): Promise<string>;
}

/** Claude, through a client of Anthropic's own package, `@anthropic-ai/sdk`. It costs money. */
export class ClaudeModel implements LanguageModel {
  constructor(client: object, options?: { model?: string; effort?: string; maxTokens?: number });
  readonly name: string;
  complete(system: string, user: string, shape?: object | null): Promise<string>;
}

/** Where `cached` keeps replies: a Map, or anything with these two that gives back what it was given. */
export interface ReplyStore {
  get(key: string): unknown;
  set(key: string, reply: { reply: string } | { refusal: string }): unknown;
}
/** The same model, with every usable reply kept. A build that was interrupted goes on for free. */
export function cached(model: LanguageModel, store: ReplyStore): LanguageModel;

/** Every error Tekmor raises on purpose, besides TypeError and RangeError. */
export class TekmorError extends Error {}
/** The items cannot be made into a menu, such as two items with one ID. */
export class CatalogError extends TekmorError {}
/** A saved menu is damaged, too new, or made with another embedding model. */
export class SavedMenuError extends TekmorError {}
/** The model could not be reached or did not answer. */
export class ModelError extends TekmorError {}
/** The model declined. Asking the same thing again will not help. */
export class RefusalError extends ModelError {}
/** The reply hit its length limit. */
export class TooLongError extends ModelError {}
/** The prompt is too long for the model. */
export class ContextFullError extends ModelError {}
/** The reply was not the JSON that was asked for. */
export class GarbledReplyError extends ModelError {}
