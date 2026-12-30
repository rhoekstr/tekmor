//! A layered menu, and the hard rules every Tekmor menu must meet.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::items::{Entry, Id};

pub const MIN_CATEGORY_SIZE: usize = 3;
pub const LARGEST_MENU: usize = 20;
/// Every category ID starts with this, and no item ID may, so the two never clash.
pub const ROOT: &str = "menu:";
/// The end of the ID of a category for what fits under no heading. Only code makes one.
pub const ODD: &str = "other";

/// An option that opens another menu. The top of a menu is a category too.
#[derive(Clone, Debug, PartialEq)]
pub struct Category {
    pub id: Id,
    pub title: String,
    pub options: Vec<Choice>,
    /// The heading above this one, given when the category is shown away from its own menu.
    pub under: String,
    /// Whether this only leads on to other headings, such as a stretch of the alphabet.
    pub step: bool,
}

/// One line of a menu: a category to open, or an entry to pick.
#[derive(Clone, Debug, PartialEq)]
pub enum Choice {
    Category(Arc<Category>),
    Entry(Arc<Entry>),
}

impl Choice {
    pub fn id(&self) -> &Id {
        match self {
            Self::Category(category) => &category.id,
            Self::Entry(entry) => &entry.id,
        }
    }

    pub fn category(&self) -> Option<&Arc<Category>> {
        match self {
            Self::Category(category) => Some(category),
            Self::Entry(_) => None,
        }
    }

    pub fn entry(&self) -> Option<&Arc<Entry>> {
        match self {
            Self::Entry(entry) => Some(entry),
            Self::Category(_) => None,
        }
    }

    /// Whether this is the very same thing, and not only an equal one.
    pub fn is(&self, other: &Self) -> bool {
        match (self, other) {
            (Self::Category(a), Self::Category(b)) => Arc::ptr_eq(a, b),
            (Self::Entry(a), Self::Entry(b)) => Arc::ptr_eq(a, b),
            _ => false,
        }
    }
}

impl From<Arc<Entry>> for Choice {
    fn from(entry: Arc<Entry>) -> Self {
        Self::Entry(entry)
    }
}

impl From<Category> for Choice {
    fn from(category: Category) -> Self {
        Self::Category(Arc::new(category))
    }
}

impl From<Arc<Category>> for Choice {
    fn from(category: Arc<Category>) -> Self {
        Self::Category(category)
    }
}

impl Category {
    pub fn new(id: impl Into<Id>, title: impl Into<String>, options: Vec<Choice>) -> Self {
        Self { id: id.into(), title: title.into(), options, under: String::new(), step: false }
    }

    /// The same category with other options.
    pub fn with(&self, options: Vec<Choice>) -> Self {
        Self {
            id: self.id.clone(),
            title: self.title.clone(),
            options,
            under: self.under.clone(),
            step: self.step,
        }
    }

    /// The same category, shown away from its own menu.
    pub fn shown_under(&self, heading: &str) -> Self {
        Self { under: heading.to_owned(), ..self.clone() }
    }

    /// Whether this holds what fits under no heading of its menu.
    pub fn is_other(&self) -> bool {
        // Such an ID, perhaps from a retrain, and not the one of a branch for a field named "other".
        let Some(rest) = self.id.strip_prefix(ROOT) else { return false };
        let rest = match rest.split_once(':') {
            Some((made, rest)) => {
                let digits = made.strip_prefix('g').unwrap_or_default();
                if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
                    return false;
                }
                rest
            }
            None => rest,
        };
        match rest.strip_suffix(ODD) {
            Some("") => true,
            Some(place) => place.strip_suffix('.').is_some_and(|place| {
                let numbered = |part: &str| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit());
                place.split('.').all(|part| part == ODD || numbered(part))
            }),
            None => false,
        }
    }

    /// The categories directly in this one.
    pub fn headings(&self) -> impl Iterator<Item = &Arc<Category>> {
        self.options.iter().filter_map(Choice::category)
    }

    /// The entries directly in this one.
    pub fn listed(&self) -> impl Iterator<Item = &Arc<Entry>> {
        self.options.iter().filter_map(Choice::entry)
    }

    /// Whether nothing in this opens another menu.
    pub fn is_list(&self) -> bool {
        self.headings().next().is_none()
    }

    /// This category and every category below it, top first.
    pub fn categories(&self) -> Vec<&Category> {
        fn walk<'a>(category: &'a Category, found: &mut Vec<&'a Category>) {
            found.push(category);
            category.headings().for_each(|inside| walk(inside, found));
        }
        let mut found = Vec::new();
        walk(self, &mut found);
        found
    }

    /// Every entry below this category, once for each home it has.
    pub fn entries(&self) -> Vec<&Arc<Entry>> {
        fn walk<'a>(category: &'a Category, found: &mut Vec<&'a Arc<Entry>>) {
            for option in &category.options {
                match option {
                    Choice::Category(inside) => walk(inside, found),
                    Choice::Entry(entry) => found.push(entry),
                }
            }
        }
        let mut found = Vec::new();
        walk(self, &mut found);
        found
    }

    /// Every entry below this category by ID, in menu order, once even when it has several homes.
    pub fn by_id(&self) -> IndexMap<Id, Arc<Entry>> {
        self.entries().into_iter().map(|entry| (entry.id.clone(), entry.clone())).collect()
    }

    /// Every entry below this category once, in menu order.
    pub fn distinct(&self) -> Vec<Arc<Entry>> {
        self.by_id().into_values().collect()
    }

    /// The entry that shows each item, and the entry for its own ID when no item has that ID.
    pub fn by_item(&self) -> IndexMap<Id, Arc<Entry>> {
        let entries = self.distinct();
        let mut found: IndexMap<Id, Arc<Entry>> =
            entries.iter().map(|entry| (entry.id.clone(), entry.clone())).collect();
        for entry in &entries {
            for item in &entry.item_ids {
                found.insert(item.clone(), entry.clone());
            }
        }
        found
    }

    pub fn depth(&self) -> usize {
        1 + self.headings().map(|inside| inside.depth()).max().unwrap_or(0)
    }
}

/// What is wrong with a fresh menu, in which every entry has one home, or nothing when all is well.
/// The top may be short, because a short list stays flat.
pub fn rule_break(top: &Category, catalog: &[Arc<Entry>]) -> Option<String> {
    let expected: IndexMap<&Id, &str> = catalog.iter().map(|e| (&e.id, e.name.as_str())).collect();
    let mut placed = HashSet::new();
    for entry in top.entries() {
        match expected.get(&entry.id) {
            None => return Some(format!("{} was invented", entry.id)),
            Some(name) if *name != entry.name => return Some(format!("{} was renamed", entry.id)),
            Some(_) if !placed.insert(&entry.id) => return Some(format!("{} is there twice", entry.id)),
            Some(_) => {}
        }
    }
    if let Some(lost) = expected.keys().find(|id| !placed.contains(**id)) {
        return Some(format!("{lost} was lost"));
    }
    let small = |c: &&&Category| !std::ptr::eq(**c, top) && c.options.len() < MIN_CATEGORY_SIZE;
    top.categories().iter().find(small).map(|c| format!("{} is too small", c.id))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_code_makes_an_other() {
        let is_other = |id: &str| Category::new(id, "", vec![]).is_other();
        assert!(is_other("menu:other") && is_other("menu:3.other") && is_other("menu:g12:1.2.other"));
        assert!(!is_other("menu:by-field:other") && !is_other("menu:3") && !is_other("menu:g:other"));
        assert!(!is_other("menu:another") && !is_other("menu:.other"));
    }
}
