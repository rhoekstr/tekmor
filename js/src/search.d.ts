/** `tekmor/search`: the small version, for a page that opens a saved menu and searches it. */

import type { LoadOptions, SearchMenu } from "./index.js";

export {
  byType,
  CatalogError,
  ready,
  SavedMenuError,
  smallEmbedder,
  TekmorError,
  wordsEmbedder,
} from "./index.js";
export type {
  BuiltInEmbedder,
  Category,
  Context,
  Embedder,
  Entry,
  Group,
  Heading,
  Item,
  Language,
  Layout,
  Likes,
  Opened,
  Readable,
  Scored,
  Screen,
  Search,
  SearchMenu,
  Spot,
  Start,
  Tree,
  Tuning,
  Visit,
} from "./index.js";

/** Read a saved menu, which `tekmor` made here or in Python. */
export function load(saved: string, options?: Omit<LoadOptions, "llm" | "planner">): Promise<SearchMenu>;
