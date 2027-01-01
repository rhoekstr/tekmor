//! Say what type of thing each one is, and what tells things apart that share a name.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::branches::{homes, refill};
use crate::items::{Entry, Id};
use crate::language::Language;
use crate::menu::Category;
use crate::state::State;
use crate::text::{folded, length};
use crate::ways::{raw, FIELD};

/// A value with more letters than this explains a thing and is no name for what sets it apart.
const LONGEST: usize = 40;
/// At most this many values together tell one thing from another. More would be a description.
const MOST: usize = 3;

/// The menu as people get to see it, with the type and the detail of every entry.
#[derive(Clone, Debug)]
pub struct Shown {
    pub top: Arc<Category>,
    /// Entries that share a name and a type with another, where nothing settles which is which.
    pub same: Vec<Id>,
}

/// For some or all entries, what one source says about them.
type Values = IndexMap<Id, String>;

pub fn shown(state: &State, language: &Language) -> Shown {
    let values = |field: &str| raw(&format!("{FIELD}{field}"), &state.items, None, language);
    let types = state.type_field.as_deref().map(values).unwrap_or_default();
    let type_of = |entry: &Entry| types.get(&entry.id).cloned().unwrap_or_default();

    let entries = state.top.distinct();
    let mut alike: IndexMap<(String, String), Vec<&Id>> = IndexMap::new();
    for entry in &entries {
        alike.entry((folded(&entry.label()), folded(&type_of(entry)))).or_default().push(&entry.id);
    }
    alike.retain(|_, ids| ids.len() > 1);
    let (mut details, mut same) = (HashMap::new(), Vec::new());
    if !alike.is_empty() {
        let sources = sources(state, language);
        for ids in alike.values() {
            same.extend(tell_apart(ids, &sources, &mut details));
        }
    }

    let changed = entries.iter().filter_map(|entry| {
        let (of_type, detail) = (type_of(entry), details.remove(&entry.id).unwrap_or_default());
        let plain = of_type.is_empty() && detail.is_empty();
        let made = || (entry.id.clone(), Arc::new(Entry { of_type, detail, ..(**entry).clone() }));
        (!plain).then(made)
    });
    let changed: IndexMap<Id, Arc<Entry>> = changed.collect();
    let top = if changed.is_empty() {
        state.top.clone()
    } else {
        refill(&state.top, &changed, &IndexMap::new(), &HashSet::new())
    };
    Shown { top, same }
}

/// Everything that can set one thing apart from another.
struct Sources {
    /// What people know best first.
    all: Vec<Values>,
    /// How many of them have values that several things share, such as a maker. Those say more to people
    /// than what only one thing has, such as a serial number.
    known: usize,
}

fn sources(state: &State, language: &Language) -> Sources {
    let mut fields: Vec<&String> = Vec::new();
    for name in state.items.iter().flat_map(|item| item.fields.keys()) {
        // The type is known to be the same, and the hint is part of the label.
        if !fields.contains(&name)
            && name != "hint"
            && ![&state.type_field, &state.heading_field].contains(&&Some(name.clone()))
        {
            fields.push(name);
        }
    }
    fields.sort_by_key(|name| *name != "category"); // Where the owner keeps it, then the others in order.
    let (mut shared, mut own) = (Vec::new(), Vec::new());
    for name in fields {
        let mut values = raw(&format!("{FIELD}{name}"), &state.items, None, language);
        let different: HashSet<&String> = values.values().collect();
        let place = if 2 * different.len() <= values.len() { &mut shared } else { &mut own };
        values.retain(|_, value| length(value) <= LONGEST);
        place.push(values);
    }
    let heading = |(id, (_, path)): (Id, (Id, Vec<String>))| {
        path.last().filter(|title| **title != language.other).map(|title| (id, title.clone()))
    };
    shared.push(homes(&state.top).into_iter().filter_map(heading).collect());
    let known = shared.len();
    shared.extend(own);
    Sources { all: shared, known }
}

/// Finds what sets each of these apart from the others, and returns those that nothing settles.
fn tell_apart(ids: &[&Id], sources: &Sources, details: &mut HashMap<Id, String>) -> Vec<Id> {
    let (said, left) = match parted(ids, &sources.all[..sources.known]) {
        (said, left) if left.is_empty() => (said, left),
        _ => parted(ids, &sources.all),
    };
    details.extend(said.into_iter().map(|(id, said)| (id.clone(), said.join(", "))));
    left
}

/// What to say about each of these by these sources, and those that are still the same after that.
fn parted<'a>(ids: &[&'a Id], sources: &'a [Values]) -> (HashMap<&'a Id, Vec<&'a str>>, Vec<Id>) {
    let settles = |source: &&Values| {
        let found: HashSet<&String> = ids.iter().filter_map(|id| source.get(*id)).collect();
        found.len() == ids.len()
    };
    // One value that settles it for all of them is the easiest to read.
    if let Some(source) = sources.iter().find(settles) {
        return (ids.iter().map(|&id| (id, vec![source[id].as_str()])).collect(), Vec::new());
    }
    let mut groups = vec![ids.to_vec()];
    let mut said: HashMap<&Id, Vec<&str>> = HashMap::new();
    for source in sources {
        let mut smaller = Vec::new();
        for group in groups {
            let mut parts: IndexMap<&str, Vec<&Id>> = IndexMap::new();
            for &id in &group {
                parts.entry(source.get(id).map_or("", String::as_str)).or_default().push(id);
            }
            if parts.len() == 1 || said.get(group[0]).is_some_and(|said| said.len() >= MOST) {
                smaller.push(group);
                continue;
            }
            for (value, part) in parts {
                if !value.is_empty() {
                    part.iter().for_each(|&id| said.entry(id).or_default().push(value));
                }
                smaller.push(part);
            }
        }
        groups = smaller;
    }
    (said, groups.into_iter().filter(|group| group.len() > 1).flatten().cloned().collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::items::Item;
    use crate::toys::state;

    /// The type and detail of things that are all called Ohio, by these fields, in two lists.
    fn said(fields: &[&[(&str, &str)]], type_field: Option<&str>) -> (Vec<(String, String)>, usize) {
        let ids: Vec<String> = (0..fields.len()).map(|n| n.to_string()).collect();
        let ids: Vec<&str> = ids.iter().map(String::as_str).collect();
        let (left, right) = ids.split_at(ids.len() / 2);
        let mut made = state(&[("Left", left), ("Right", right)]);
        let items = ids.iter().zip(fields).map(|(id, fields)| {
            let fields = fields.iter().map(|(name, value)| ((*name).into(), (*value).into())).collect();
            Arc::new(Item {
                id: (*id).into(),
                text: "A state".into(),
                name: "Ohio".into(),
                fields,
                variant_of: None,
            })
        });
        made.items = Arc::new(items.collect());
        made.type_field = type_field.map(str::to_owned);
        let entries = crate::catalog::entries_of(&made.items, None).unwrap();
        made.top = refill(&made.top, &entries, &IndexMap::new(), &HashSet::new());
        let shown = shown(&made, &Language::default());
        let said = shown.top.distinct().iter().map(|e| (e.of_type.clone(), e.detail.clone())).collect();
        (said, shown.same.len())
    }

    fn pairs(made: &[(&str, &str)]) -> Vec<(String, String)> {
        made.iter().map(|(a, b)| ((*a).into(), (*b).into())).collect()
    }

    #[test]
    fn a_type_settles_it() {
        let fields: [&[(&str, &str)]; 2] = [&[("kind", "Home state")], &[("kind", "Work state")]];
        assert_eq!(said(&fields, Some("kind")), (pairs(&[("Home state", ""), ("Work state", "")]), 0));
        assert_eq!(said(&fields, None), (pairs(&[("", "Left"), ("", "Right")]), 0));
    }

    #[test]
    fn what_many_share_says_more_than_what_one_has() {
        let fields: [&[(&str, &str)]; 4] = [
            &[("serial", "s1"), ("use", "From")],
            &[("serial", "s2"), ("use", "To")],
            &[("serial", "s3"), ("use", "From")],
            &[("serial", "s4"), ("use", "To")],
        ];
        let expected = pairs(&[("", "From, Left"), ("", "To, Left"), ("", "From, Right"), ("", "To, Right")]);
        assert_eq!(said(&fields, None), (expected, 0));
        let fields: Vec<&[(&str, &str)]> = fields.iter().map(|fields| &fields[..1]).collect();
        assert_eq!(said(&fields, None).0[3].1, "s4");
    }

    #[test]
    fn what_nothing_settles_is_listed() {
        assert_eq!(said(&[&[], &[], &[]], None), (pairs(&[("", "Left"), ("", "Right"), ("", "Right")]), 2));
    }
}
