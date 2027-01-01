//! What is straining in a menu since it was built.

use std::collections::HashMap;

use crate::effort::MenuSizer;
use crate::items::Id;
use crate::menu::{Category, MIN_CATEGORY_SIZE};
use crate::state::State;

/// What is straining since the last fit. Reading it changes nothing.
#[derive(Clone, Debug, PartialEq)]
pub struct Health {
    pub items: usize,
    pub categories: usize,
    pub levels: usize,
    pub added: usize,
    /// How many entries stand in more than one category.
    pub repeated: usize,
    /// Entries that were filed without a good fit.
    pub weak: Vec<Id>,
    /// Categories that have grown so long that dividing them would save effort. With headings that came
    /// with the catalog, also those that were as long from the start.
    pub crowded: Vec<Id>,
    /// Categories that removals have left with fewer than three options.
    pub thin: Vec<Id>,
    /// Entries whose name could mean two things, with nothing to settle it. Give them a fuller text or a
    /// `category` field with `update`.
    pub unclear: Vec<Id>,
    /// Entries whose closest lookalikes have changed a good deal since they were described. When there
    /// are many, a retrain that refreshes lookalikes describes those again.
    pub moved: Vec<Id>,
    /// Entries that share a name and a type with another, with nothing to tell people which is which.
    /// Give them another name, or a field that differs.
    pub same: Vec<Id>,
    /// Entries that stand under none of the headings they came with, because it was missing, had fewer
    /// than three things, or has changed since the menu was built. Always empty without a heading field.
    pub unplaced: Vec<Id>,
    /// Whether the headings came with the catalog, so that no retrain divides a long list.
    own: bool,
}

impl Health {
    /// More weak fits than this, out of all items, and a retrain is worth looking at.
    const WEAK_SHARE: f64 = 0.05;

    pub fn of(state: &State, unclear: Vec<Id>, moved: Vec<Id>, same: Vec<Id>, unplaced: Vec<Id>) -> Self {
        let own = state.heading_field.is_some();
        let categories = state.top.categories();
        let sizer = MenuSizer::new(state.effort);
        // Whether a list grew so long that dividing it would save effort, and not only a little.
        let crowded = |category: &Category| {
            let size = category.options.len();
            let grown = own || category.listed().any(|entry| state.added.contains(&entry.id));
            category.is_list() && grown && sizer.cost(size) < 0.95 * state.effort.opening(size)
        };
        let ids = |keep: &dyn Fn(&Category) -> bool| {
            categories.iter().filter(|category| keep(category)).map(|category| category.id.clone()).collect()
        };
        let mut homes: HashMap<&Id, usize> = HashMap::new();
        for entry in categories.iter().flat_map(|category| category.listed()) {
            *homes.entry(&entry.id).or_default() += 1;
        }
        Self {
            items: state.items.len(),
            categories: categories.len() - 1,
            levels: state.top.depth(),
            added: state.added.len(),
            repeated: homes.values().filter(|&&count| count > 1).count(),
            weak: state.weak.iter().cloned().collect(),
            crowded: ids(&crowded),
            thin: ids(&|c| c.id != state.top.id && c.options.len() < MIN_CATEGORY_SIZE),
            unclear,
            moved,
            same,
            unplaced,
            own,
        }
    }

    /// Whether a retrain is worth looking at.
    pub fn retrain(&self) -> bool {
        let weak = self.weak.len() as f64 > Self::WEAK_SHARE * self.items as f64;
        (!self.own && !self.crowded.is_empty()) || !self.thin.is_empty() || weak
    }
}
