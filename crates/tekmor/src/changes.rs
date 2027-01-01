//! Take items in and out of a menu without changing its categories.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::branches::{homes, places, refill};
use crate::build::Builder;
use crate::catalog::{by_id, check_variants, checked, entries_of, grouped};
use crate::described::Described;
use crate::desk::Desk;
use crate::engine::Engine;
use crate::error::{Error, Result};
use crate::items::{Entry, Id, Item};
use crate::own::Wanted;
use crate::state::State;
use crate::text::quoted;

/// Where `add` put an item. A weak fit is still filed, so that nobody loses it.
#[derive(Clone, Debug, PartialEq)]
pub struct Filed {
    pub item: Id,
    pub path: Vec<String>,
    pub weak: bool,
}

/// Works out what a menu is after items come, go or change. The menu it is given stays as it was.
pub struct Changes<'a> {
    pub desk: &'a Desk,
    pub engine: &'a Engine,
    pub builder: &'a Builder,
}

impl Changes<'_> {
    pub async fn add(&self, items: Vec<Item>) -> Result<(State, Vec<Filed>)> {
        let state = &*self.engine.state;
        let new = checked(items)?;
        let known: HashSet<&Id> = state.items.iter().map(|item| &item.id).collect();
        let again: Vec<&Id> = new.iter().map(|item| &item.id).filter(|id| known.contains(id)).collect();
        if !again.is_empty() {
            return Err(Error::catalog(format!("Already in the menu: {}.", some(&again))));
        }
        check_variants(state.items.iter().chain(&new))?;
        // Only entries that gain an item are looked at, so that adding stays quick in a large catalog.
        let keys: HashSet<&Id> = new.iter().map(|item| item.entry_id()).collect();
        let joined: Vec<Arc<Item>> =
            state.items.iter().filter(|item| keys.contains(item.entry_id())).cloned().collect();
        let touched = [&joined[..], &new].concat();
        let there = state.top.by_id();
        let mut fresh = grouped(&touched)?;
        fresh.retain(|entry| !there.contains_key(&entry.id));
        let described = self.describe(&[&fresh[..], &renamed(&joined, &touched)?].concat()).await?;
        let entries = entries_of(&touched, described.as_deref())?;
        let fresh: Vec<Arc<Entry>> = fresh.iter().map(|entry| entries[&entry.id].clone()).collect();
        let (suits, weak) = self.engine.file(self.desk, &fresh, self.wanted(&touched).as_ref()).await?;
        let after = State {
            items: Arc::new([&state.items[..], &new].concat()),
            top: refill(&state.top, &entries, &suits, &HashSet::new()),
            described,
            added: state.added.iter().chain(suits.keys()).cloned().collect(),
            weak: state.weak.iter().chain(&weak).cloned().collect(),
            ..state.clone()
        };
        let found = homes(&after.top);
        let filed = |item: &Arc<Item>| {
            let key = item.entry_id();
            Filed { item: item.id.clone(), path: found[key].1.clone(), weak: weak.contains(key) }
        };
        let filed = new.iter().map(filed).collect();
        Ok((after, filed))
    }

    pub async fn update(&self, items: Vec<Item>) -> Result<(State, Vec<Id>)> {
        let state = &*self.engine.state;
        let new = checked(items)?;
        let new: HashMap<&Id, &Arc<Item>> = new.iter().map(|item| (&item.id, item)).collect();
        self.check_known(new.keys().copied())?;
        let mut left = state.items.to_vec();
        for item in &mut left {
            let Some(&now) = new.get(&item.id) else { continue };
            if now.variant_of != item.variant_of {
                return Err(Error::catalog(
                    "An update cannot change variant_of. Remove the item and add it.",
                ));
            }
            *item = now.clone();
        }
        let before = grouped(&state.items)?;
        let before = by_id(&before);
        let mut changed = grouped(&left)?;
        changed.retain(|entry| entry != before[&entry.id]);
        let described = self.describe(&changed).await?;
        let entries = entries_of(&left, described.as_deref())?;
        let changed: IndexMap<Id, Arc<Entry>> =
            changed.iter().map(|entry| (entry.id.clone(), entries[&entry.id].clone())).collect();
        let fresh: Vec<Arc<Entry>> = changed.values().cloned().collect();
        let (suits, _) = self.engine.file(self.desk, &fresh, self.wanted(&left).as_ref()).await?;
        let now = places(&state.top);
        let moved = suits.iter().filter(|(id, home)| now[*id].iter().all(|place| place.id != **home));
        let settled = state.weak.iter().filter(|id| !suits.contains_key(*id));
        let after = State {
            items: Arc::new(left),
            top: refill(&state.top, &changed, &IndexMap::new(), &HashSet::new()),
            described,
            weak: settled.chain(moved.map(|(id, _)| id)).cloned().collect(),
            ..state.clone()
        };
        Ok((after, changed.into_keys().collect()))
    }

    async fn describe(&self, entries: &[Arc<Entry>]) -> Result<Option<Arc<Described>>> {
        let state = &self.engine.state;
        match &state.described {
            Some(described) if !entries.is_empty() => {
                let there = state.top.distinct();
                let more = self.builder.describe_more(described, entries, &there).await?;
                Ok(Some(Arc::new(more)))
            }
            described => Ok(described.clone()),
        }
    }

    /// Where these items should stand, when they come with the headings of the main menu.
    fn wanted(&self, items: &[Arc<Item>]) -> Option<Wanted> {
        self.builder.wanted(self.engine.state.heading_field.as_deref(), items)
    }

    fn check_known<'a>(&self, ids: impl Iterator<Item = &'a Id>) -> Result<()> {
        check_known(&self.engine.state, ids)
    }
}

/// The menu without these items.
pub fn removed(state: &State, gone: &HashSet<Id>) -> Result<State> {
    check_known(state, gone.iter())?;
    let left: Vec<Arc<Item>> = state.items.iter().filter(|item| !gone.contains(&item.id)).cloned().collect();
    if left.is_empty() {
        return Err(Error::catalog("A menu needs at least one item."));
    }
    let renamed: HashSet<Id> = renamed(&state.items, &left)?.iter().map(|entry| entry.id.clone()).collect();
    let there: HashSet<&Id> = left.iter().map(|item| item.entry_id()).collect();
    let described = state
        .described
        .as_ref()
        .map(|described| Arc::new(described.only(|id| there.contains(id) && !renamed.contains(id))));
    let mut entries = entries_of(&left, described.as_deref())?;
    let before = state.top.by_id();
    let lost = before.keys().filter(|id| !entries.contains_key(*id)).cloned().collect();
    entries.retain(|id, entry| *entry != before[id]);
    let staying = |ids: &BTreeSet<Id>| ids.iter().filter(|id| there.contains(id)).cloned().collect();
    let mut learned = state.learned.clone();
    learned.retain(|id, _| there.contains(id));
    Ok(State {
        top: refill(&state.top, &entries, &IndexMap::new(), &lost),
        described,
        added: staying(&state.added),
        weak: staying(&state.weak),
        learned,
        items: Arc::new(left.clone()),
        ..state.clone()
    })
}

fn check_known<'a>(state: &State, ids: impl Iterator<Item = &'a Id>) -> Result<()> {
    let known: HashSet<&Id> = state.items.iter().map(|item| &item.id).collect();
    let mut unknown: Vec<&Id> = ids.filter(|id| !known.contains(id)).collect();
    if unknown.is_empty() {
        return Ok(());
    }
    unknown.sort();
    Err(Error::catalog(format!("Not in the menu: {}.", some(&unknown))))
}

/// Groups of variants that take their name and text from another item than before, because the one they
/// are named after came or went. What was said about them is about something else.
fn renamed(before: &[Arc<Item>], after: &[Arc<Item>]) -> Result<Vec<Arc<Entry>>> {
    let was = grouped(before)?;
    let was = by_id(&was);
    let mut now = grouped(after)?;
    now.retain(|entry| {
        was.get(&entry.id)
            .is_some_and(|was| Entry { item_ids: was.item_ids.clone(), ..(**entry).clone() } != ***was)
    });
    Ok(now)
}

fn some(ids: &[&Id]) -> String {
    ids.iter().take(5).map(|id| quoted(id)).collect::<Vec<_>>().join(", ")
}
