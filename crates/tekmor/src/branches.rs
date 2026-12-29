//! Read and change the branches of a finished menu, without ever inventing one.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::items::{Entry, Id};
use crate::menu::{Category, Choice, ROOT};

/// For each entry, the categories it stands in, the first in the menu first.
pub fn places(top: &Category) -> IndexMap<Id, Vec<&Category>> {
    let mut found: IndexMap<Id, Vec<&Category>> = IndexMap::new();
    for category in top.categories() {
        for entry in category.listed() {
            found.entry(entry.id.clone()).or_default().push(category);
        }
    }
    found
}

/// For each entry, the ID of its first category and the titles above it.
pub fn homes(top: &Category) -> IndexMap<Id, (Id, Vec<String>)> {
    fn walk(category: &Category, path: &[String], found: &mut IndexMap<Id, (Id, Vec<String>)>) {
        for option in &category.options {
            match option {
                Choice::Category(inside) => walk(inside, &below(path, inside), found),
                Choice::Entry(entry) => {
                    let home = || (category.id.clone(), path.to_vec());
                    found.entry(entry.id.clone()).or_insert_with(home);
                }
            }
        }
    }
    let mut found = IndexMap::new();
    walk(top, &[], &mut found);
    found
}

/// For each category, its own title after those above it.
pub fn paths(top: &Category) -> HashMap<Id, Vec<String>> {
    fn walk(category: &Category, path: Vec<String>, found: &mut HashMap<Id, Vec<String>>) {
        for inside in category.headings() {
            walk(inside, below(&path, inside), found);
        }
        found.insert(category.id.clone(), path);
    }
    let mut found = HashMap::new();
    walk(top, Vec::new(), &mut found);
    found
}

/// The path to a category inside the one that this path leads to.
pub fn below(path: &[String], inside: &Category) -> Vec<String> {
    path.iter().chain([&inside.title]).cloned().collect()
}

/// The same category, or the very same object when no option is another one.
fn with_options(category: &Arc<Category>, options: Vec<Choice>) -> Arc<Category> {
    let same = options.len() == category.options.len()
        && options.iter().zip(&category.options).all(|(a, b)| a.is(b));
    if same {
        category.clone()
    } else {
        Arc::new(category.with(options))
    }
}

/// The same categories with some entries changed, new or gone. Emptied categories are dropped.
///
/// A category in which nothing changed stays the very same object, so work done on it can be kept.
pub fn refill(
    top: &Arc<Category>,
    changed: &IndexMap<Id, Arc<Entry>>,
    new: &IndexMap<Id, Id>,
    gone: &HashSet<Id>,
) -> Arc<Category> {
    let mut arriving: HashMap<&Id, Vec<Choice>> = HashMap::new();
    for (entry, home) in new {
        arriving.entry(home).or_default().push(changed[entry].clone().into());
    }
    fn rebuild(
        category: &Arc<Category>,
        changed: &IndexMap<Id, Arc<Entry>>,
        gone: &HashSet<Id>,
        arriving: &mut HashMap<&Id, Vec<Choice>>,
    ) -> Arc<Category> {
        let mut options = Vec::with_capacity(category.options.len());
        for option in &category.options {
            match option {
                Choice::Category(inside) => {
                    let inside = rebuild(inside, changed, gone, arriving);
                    if !inside.options.is_empty() {
                        options.push(inside.into());
                    }
                }
                Choice::Entry(entry) if gone.contains(&entry.id) => {}
                Choice::Entry(entry) => {
                    options.push(changed.get(&entry.id).unwrap_or(entry).clone().into());
                }
            }
        }
        options.extend(arriving.remove(&category.id).unwrap_or_default());
        with_options(category, options)
    }
    rebuild(top, changed, gone, &mut arriving)
}

/// The same category without headings that lead to one thing only. That thing takes their place.
pub fn tidied(category: &Category) -> Category {
    let mut options: IndexMap<Id, Choice> = IndexMap::new();
    for option in &category.options {
        let option = match option {
            Choice::Category(inside) => {
                let inside = tidied(inside);
                if inside.options.len() == 1 {
                    inside.options[0].clone()
                } else {
                    inside.into()
                }
            }
            Choice::Entry(_) => option.clone(),
        };
        options.entry(option.id().clone()).or_insert(option);
    }
    category.with(options.into_values().collect())
}

/// Give a new category the ID of the old one it continues, so that saved links still work.
///
/// It continues an old category when it holds at least half of what that one held.
pub fn keep_ids(old: &Category, new: &Category, generation: u64) -> Category {
    type Held<'a> = Vec<(&'a Id, HashSet<&'a Id>)>;
    fn held(top: &Category) -> Held<'_> {
        let below = top.categories().into_iter().skip(1);
        below.map(|c| (&c.id, c.entries().into_iter().map(|entry| &entry.id).collect())).collect()
    }
    let (before, after) = (held(old), held(new));
    let mut pairs = Vec::new();
    for (was, held) in &before {
        for (now, holds) in &after {
            let shared = held.intersection(holds).count();
            if !held.is_empty() && 2 * shared >= held.len() {
                pairs.push((shared as f64 / (held.len() + holds.len() - shared) as f64, *was, *now));
            }
        }
    }
    pairs.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| (a.1, a.2).cmp(&(b.1, b.2))));
    let (mut kept, mut used) = (HashMap::new(), HashSet::new());
    for (_, was, now) in pairs {
        if !kept.contains_key(now) && used.insert(was) {
            kept.insert(now, was);
        }
    }
    fn renamed(category: &Category, name: &impl Fn(&Id) -> Id) -> Vec<Choice> {
        let options = category.options.iter().map(|option| match option {
            Choice::Entry(_) => option.clone(),
            Choice::Category(inside) => {
                Category::new(name(&inside.id), inside.title.clone(), renamed(inside, name)).into()
            }
        });
        options.collect()
    }
    let name = |id: &Id| match kept.get(id) {
        Some(was) => (*was).clone(),
        None => format!("{ROOT}g{generation}:{}", id.strip_prefix(ROOT).unwrap_or(id)).into(),
    };
    new.with(renamed(new, &name))
}

/// The menu with each thing also in the categories named for it, at the end of each.
pub fn repeated_in(top: &Category, more: &IndexMap<Id, Vec<Id>>) -> Category {
    let entries = top.by_id();
    let mut arriving: HashMap<&Id, Vec<Choice>> = HashMap::new();
    for (key, places) in more {
        for place in places {
            arriving.entry(place).or_default().push(entries[key].clone().into());
        }
    }
    fn rebuilt(category: &Category, arriving: &mut HashMap<&Id, Vec<Choice>>) -> Category {
        let mut options: Vec<Choice> = Vec::with_capacity(category.options.len());
        for option in &category.options {
            options.push(match option {
                Choice::Category(inside) => rebuilt(inside, arriving).into(),
                Choice::Entry(_) => option.clone(),
            });
        }
        options.extend(arriving.remove(&category.id).unwrap_or_default());
        category.with(options)
    }
    rebuilt(top, &mut arriving)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{entry, menu};

    #[test]
    fn a_category_in_which_nothing_changed_is_the_same_object() {
        let top = Arc::new(menu(&[("a", &["1", "2", "3"]), ("b", &["4", "5", "6"])]));
        let new = IndexMap::from([("7".into(), "menu:b".into())]);
        let changed = IndexMap::from([("7".into(), entry("7", ""))]);
        let after = refill(&top, &changed, &new, &HashSet::new());
        assert!(after.options[0].is(&top.options[0]) && !after.options[1].is(&top.options[1]));
        let gone = ["1", "2", "3"].map(Id::from).into();
        assert_eq!(refill(&top, &IndexMap::new(), &IndexMap::new(), &gone).options.len(), 1);
    }

    #[test]
    fn a_new_category_continues_the_old_one_with_the_same_things() {
        let old = menu(&[("a", &["1", "2", "3", "4"]), ("b", &["5", "6", "7"])]);
        let new = menu(&[("b", &["1", "2", "3"]), ("c", &["4", "8", "9"])]);
        let ids: Vec<Id> = keep_ids(&old, &new, 2).headings().map(|c| c.id.clone()).collect();
        assert_eq!(ids, ["menu:a".into(), "menu:g2:c".into()] as [Id; 2]);
    }

    #[test]
    fn a_heading_over_one_thing_gives_way_to_it() {
        let top = menu(&[("a", &["1"]), ("b", &["2", "3"])]);
        let ids: Vec<Id> = tidied(&top).options.iter().map(|o| o.id().clone()).collect();
        assert_eq!(ids, ["1".into(), "menu:b".into()] as [Id; 2]);
    }
}
