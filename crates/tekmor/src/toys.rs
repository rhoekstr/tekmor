//! Small menus and a scripted model, for the tests.

use std::sync::Arc;

use indexmap::IndexMap;

use crate::items::{Entry, Item};
use crate::menu::{Category, ROOT};
use crate::state::State;

pub fn entry(id: &str, text: &str) -> Arc<Entry> {
    Arc::new(Entry {
        id: id.into(),
        name: id.into(),
        text: if text.is_empty() { id.into() } else { text.into() },
        item_ids: vec![id.into()],
        hint: String::new(),
        short: String::new(),
        category: String::new(),
    })
}

pub fn entries(ids: &[&str]) -> Vec<Arc<Entry>> {
    ids.iter().map(|id| entry(id, "")).collect()
}

/// A menu of lists, each with a title and the IDs of what is in it.
pub fn menu(lists: &[(&str, &[&str])]) -> Category {
    let list = |(title, ids): &(&str, &[&str])| {
        let options = entries(ids).into_iter().map(Into::into).collect();
        Category::new(format!("{ROOT}{title}"), *title, options).into()
    };
    Category::new(ROOT, "Top", lists.iter().map(list).collect())
}

pub fn item(id: &str) -> Item {
    Item { id: id.into(), text: id.into(), name: String::new(), fields: IndexMap::new(), variant_of: None }
}

/// A menu of lists that was never described.
pub fn state(lists: &[(&str, &[&str])]) -> State {
    let top = menu(lists);
    State {
        items: Arc::new(top.distinct().iter().map(|entry| Arc::new(item(&entry.id))).collect()),
        top: Arc::new(top),
        described: None,
        effort: Default::default(),
        tuning: Default::default(),
        added: Default::default(),
        weak: Default::default(),
        generation: 1,
        multiple_homes: false,
        ways: Default::default(),
        learned: Default::default(),
    }
}
