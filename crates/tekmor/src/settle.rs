//! Give the leftovers of one branch a look at the rest of the menu.
//!
//! Menus are divided from the top down, so fish food that once went to "Food & Drink" never sees
//! "Pets". Here each leftover is offered the nearest categories of the whole menu. A move is kept only
//! if the checker agrees that the new heading covers it. Nothing is lost, and no category is added.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{in_batches, many, number, numbered, parts, place, prompt, Model, Row, Shape};
use crate::branches::below;
use crate::embed::Embedder;
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::menu::{Category, Choice, MIN_CATEGORY_SIZE};
use crate::misfits::misfits;
use crate::vectors::{largest_first, ranked};

const SYSTEM: &str = prompt!("settle");
/// Places offered for each thing.
const CHOICES: usize = 8;
const BATCH: usize = 10;
static SHAPE: Shape =
    Shape::new(|| parts([("places", many(parts([("thing", number()), ("place", number())])))]).into());

/// A category at the end of a branch, where a leftover could go.
struct Place {
    id: Id,
    path: Vec<String>,
    entries: Vec<Arc<Entry>>,
}

/// The same menu, with every leftover that has a better place moved there.
pub async fn settle(model: &Model, embedder: &Embedder, top: Category) -> Result<Category> {
    let mut places = Vec::new();
    find_places(&top, &[], &mut places);
    let mut left = Vec::new();
    find_leftovers(&top, &mut left);
    let left: IndexMap<Id, Arc<Entry>> = left.into_iter().map(|entry| (entry.id.clone(), entry)).collect();
    if left.is_empty() || places.is_empty() {
        return Ok(top);
    }
    let entries: Vec<Arc<Entry>> = left.values().cloned().collect();
    let chosen = choose(model, embedder, &entries, &places).await?;
    let gone: HashSet<&Id> = chosen.keys().collect();
    let mut arriving: HashMap<&Id, Vec<Choice>> = HashMap::new();
    for (key, &n) in &chosen {
        arriving.entry(&places[n].id).or_default().push(left[key].clone().into());
    }
    Ok(rebuilt(&top, &gone, &arriving))
}

async fn choose(
    model: &Model,
    embedder: &Embedder,
    entries: &[Arc<Entry>],
    places: &[Place],
) -> Result<IndexMap<Id, usize>> {
    let near = &nearest(model, embedder, entries, places).await?;
    let pick = |batch: Vec<Arc<Entry>>| {
        let mut lines = Vec::new();
        for (n, entry) in batch.iter().enumerate() {
            lines.push(format!("Thing {}: {}", n + 1, entry.full()));
            for (n, &at) in near[&entry.id].iter().enumerate() {
                let some: Vec<&str> =
                    places[at].entries.iter().take(5).map(|entry| entry.name.as_str()).collect();
                lines.push(format!("  {}. {} ({})", n + 1, places[at].path.join(" > "), some.join("; ")));
            }
            lines.push(String::new());
        }
        async move {
            let said = model.ask(SYSTEM, lines.join("\n"), &SHAPE).await?;
            let rows = numbered(said.rows("places"), &batch, "thing");
            let picked = rows.filter_map(|(row, entry)| {
                let near = &near[&entry.id];
                Some((entry.id.clone(), near[place(row.number("place"), near.len())?]))
            });
            Ok(picked.collect::<IndexMap<_, _>>())
        }
    };
    let mut chosen = in_batches(entries, BATCH, pick).await?;
    let used: Vec<usize> = (0..places.len()).filter(|n| chosen.values().any(|at| at == n)).collect();
    // Checked among what is there already, because a heading's company tells what it means.
    let company: Vec<Vec<Arc<Entry>>> = used
        .iter()
        .map(|&n| {
            let new = entries.iter().filter(|entry| chosen.get(&entry.id) == Some(&n));
            new.chain(places[n].entries.iter().take(12)).cloned().collect()
        })
        .collect();
    let titles: Vec<String> = used.iter().map(|&n| places[n].path.join(" > ")).collect();
    for (_, key) in misfits(model, &titles, &company, &[]).await? {
        chosen.shift_remove(&key);
    }
    Ok(chosen)
}

/// The places that hold the things most like each entry.
async fn nearest(
    model: &Model,
    embedder: &Embedder,
    entries: &[Arc<Entry>],
    places: &[Place],
) -> Result<HashMap<Id, Vec<usize>>> {
    let embedded = |entries: &[Arc<Entry>]| entries.iter().map(|e| e.embedded()).collect::<Vec<_>>();
    let wanted = embedder.vectors(&model.desk, &embedded(entries)).await?;
    let mut scores = vec![Vec::with_capacity(places.len()); entries.len()];
    for place in places {
        let there = embedder.vectors(&model.desk, &embedded(&place.entries)).await?;
        for (scores, wanted) in scores.iter_mut().zip(wanted.rows()) {
            let mut close = there.times(wanted);
            close.sort_by(largest_first);
            close.truncate(MIN_CATEGORY_SIZE);
            scores.push(close.iter().rev().sum::<f32>() / close.len() as f32);
        }
    }
    let best = scores.iter().map(|scores| ranked(scores).into_iter().take(CHOICES).collect());
    Ok(entries.iter().map(|entry| entry.id.clone()).zip(best).collect())
}

/// Every category that holds only entries, apart from "Other".
fn find_places(category: &Category, path: &[String], found: &mut Vec<Place>) {
    for inside in category.headings().filter(|inside| !inside.is_other()) {
        let path = below(path, inside);
        if inside.is_list() {
            found.push(Place { id: inside.id.clone(), path, entries: inside.listed().cloned().collect() });
        } else {
            find_places(inside, &path, found);
        }
    }
}

/// What stands beside categories by its own name, or is under "Other".
fn find_leftovers(category: &Category, found: &mut Vec<Arc<Entry>>) {
    if category.is_list() {
        return;
    }
    found.extend(category.listed().cloned());
    for inside in category.headings() {
        if inside.is_other() {
            found.extend(inside.entries().into_iter().cloned());
        } else {
            find_leftovers(inside, found);
        }
    }
}

fn rebuilt(category: &Category, gone: &HashSet<&Id>, arriving: &HashMap<&Id, Vec<Choice>>) -> Category {
    if category.is_list() {
        let more = arriving.get(&category.id).into_iter().flatten();
        return category.with(category.options.iter().chain(more).cloned().collect());
    }
    let mut options = Vec::new();
    for option in &category.options {
        match option {
            Choice::Entry(entry) if gone.contains(&entry.id) => {}
            Choice::Entry(_) => options.push(option.clone()),
            Choice::Category(inside) if inside.is_other() => options.extend(thinned(inside, gone)),
            Choice::Category(inside) => options.push(rebuilt(inside, gone, arriving).into()),
        }
    }
    category.with(options)
}

/// The category without what has gone, or only its options when too few are left for a menu.
fn thinned(category: &Category, gone: &HashSet<&Id>) -> Vec<Choice> {
    let mut left: IndexMap<Id, Choice> = IndexMap::new();
    for option in &category.options {
        match option {
            Choice::Category(inside) => {
                left.extend(thinned(inside, gone).into_iter().map(|inner| (inner.id().clone(), inner)));
            }
            Choice::Entry(entry) if gone.contains(&entry.id) => {}
            Choice::Entry(entry) => {
                left.insert(entry.id.clone(), option.clone());
            }
        }
    }
    let options: Vec<Choice> = left.into_values().collect();
    if options.len() < MIN_CATEGORY_SIZE {
        options
    } else {
        vec![category.with(options).into()]
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::menu;

    #[test]
    fn other_goes_when_too_little_is_left_in_it() {
        let top = menu(&[("1", &["a", "b", "c"]), ("other", &["d", "e", "f"])]);
        let gone = "d".into();
        let arriving =
            HashMap::from([(&top.options[0].category().unwrap().id, vec![top.entries()[3].clone().into()])]);
        let after = rebuilt(&top, &HashSet::from([&gone]), &arriving);
        let ids: Vec<&str> = after.options.iter().map(|option| &**option.id()).collect();
        assert_eq!(ids, ["menu:1", "e", "f"]);
        assert_eq!(after.entries().len(), 6);
    }
}
