//! Everything a menu is.

use std::collections::BTreeSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::described::Described;
use crate::effort::EffortModel;
use crate::embed::Embedder;
use crate::items::{Id, Item};
use crate::language::Language;
use crate::menu::Category;
use crate::tuning::Tuning;
use crate::ways::Way;

/// A menu at one moment. It never changes in place, so an earlier one can always be restored.
#[derive(Clone, Debug)]
pub struct State {
    pub items: Arc<Vec<Arc<Item>>>,
    pub top: Arc<Category>,
    pub described: Option<Arc<Described>>,
    pub effort: EffortModel,
    pub tuning: Tuning,
    /// Entries filed since the last fit.
    pub added: BTreeSet<Id>,
    /// Entries that suit their place badly, since they were added or since an update.
    pub weak: BTreeSet<Id>,
    pub generation: u64,
    pub multiple_homes: bool,
    /// The other ways people look, each with a branch of its own, such as "Authors".
    pub ways: Arc<Vec<Way>>,
    /// Entries that stand in some categories because many people looked for them there.
    pub learned: IndexMap<Id, Vec<Id>>,
    /// The field that says what type of thing each item is, if the app named one.
    pub type_field: Option<String>,
    /// The field with the headings of the main menu, if the app brought its own.
    pub heading_field: Option<String>,
}

/// What an app brought along for its menu. None of it is saved, apart from its names.
#[derive(Clone)]
pub struct Tools {
    pub embedder: Arc<Embedder>,
    pub language: Arc<Language>,
    /// Whether there is a language model to ask.
    pub has_model: bool,
    /// Whether the app has a search of its own.
    pub has_search: bool,
}
