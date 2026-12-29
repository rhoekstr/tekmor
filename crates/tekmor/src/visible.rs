//! The menu as one person may see it, made as if everything else were not in the catalog.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::branches::{refill, tidied};
use crate::catalog::{by_id, grouped};
use crate::error::Result;
use crate::items::{Entry, Id, Item};
use crate::state::State;

/// The same menu with only these items. No category is new, and none is empty or holds one thing.
///
/// A group of variants that is named after a hidden one goes by the first that can be seen: its ID, its
/// name and its text. It has no description then, because that is about the hidden one.
pub fn visible(state: &State, seen: &HashSet<&Id>) -> Result<State> {
    let everything: HashSet<&Id> = state.items.iter().map(|item| &item.id).collect();
    // Who takes the place of a hidden item that others are variants of.
    let mut instead: HashMap<&Id, &Id> = HashMap::new();
    for item in state.items.iter().filter(|item| seen.contains(&item.id)) {
        let lead = item.entry_id();
        if everything.contains(lead) && !seen.contains(lead) {
            instead.entry(lead).or_insert(&item.id);
        }
    }
    let shown = |item: &Arc<Item>| match instead.get(item.entry_id()) {
        Some(&lead) if *lead == item.id => Arc::new(Item { variant_of: None, ..(**item).clone() }),
        Some(&lead) => Arc::new(Item { variant_of: Some(lead.clone()), ..(**item).clone() }),
        None => item.clone(),
    };
    let items: Vec<Arc<Item>> =
        state.items.iter().filter(|item| seen.contains(&item.id)).map(shown).collect();

    let (whole, left) = (grouped(&state.items)?, grouped(&items)?);
    let (left, placed) = (by_id(&left), state.top.by_id());
    let (mut changed, mut gone) = (IndexMap::new(), HashSet::new());
    let mut told: HashSet<&Id> = HashSet::new();
    for before in &whole {
        let Some(&now) = left.get(instead.get(&before.id).copied().unwrap_or(&before.id)) else {
            gone.insert(before.id.clone());
            continue;
        };
        let same = Entry { item_ids: before.item_ids.clone(), ..(**now).clone() } == **before;
        if !same {
            changed.insert(before.id.clone(), now.clone());
            continue;
        }
        told.insert(&before.id);
        if now.item_ids != before.item_ids {
            let entry = Entry { item_ids: now.item_ids.clone(), ..(*placed[&before.id]).clone() };
            changed.insert(before.id.clone(), Arc::new(entry));
        }
    }
    let described = state.described.as_ref().map(|all| Arc::new(all.only(|key| told.contains(key))));
    let top = Arc::new(tidied(&refill(&state.top, &changed, &IndexMap::new(), &gone)));
    Ok(State { items: Arc::new(items), top, described, ..state.clone() })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{item, state};

    #[test]
    fn what_is_hidden_shows_nowhere() {
        let mut whole = state(&[("a", &["1", "2", "3"]), ("b", &["4", "5", "6"])]);
        let of = |id: &str, lead: &str| Arc::new(Item { variant_of: Some(lead.into()), ..item(id) });
        let mut items = whole.items.to_vec();
        items.extend([of("1b", "1"), of("1c", "1")]);
        whole.items = Arc::new(items);
        let ids: Vec<Id> = ["1b", "1c", "2", "4"].map(Id::from).into();
        let part = visible(&whole, &ids.iter().collect()).unwrap();
        assert!(!format!("{part:?}").contains("\"1\"") && !format!("{part:?}").contains("menu:b"));
        let entries = part.top.distinct();
        assert_eq!(entries.iter().map(|entry| &*entry.id).collect::<Vec<_>>(), ["1b", "2", "4"]);
        assert_eq!(entries[0].item_ids, ["1b".into(), "1c".into()] as [Id; 2]);
    }
}
