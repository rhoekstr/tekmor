//! Ask the model how many people in ten would open each list first.

use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{in_batches, listed, many, number, numbered, parts, place, prompt, Model, Row, Shape};
use crate::branches::below;
use crate::chance::Shuffler;
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::menu::Category;

const SYSTEM: &str = prompt!("crowd");
const BATCH: usize = 30;
const LETTERS: usize = 400;
static SHAPE: Shape = Shape::new(|| {
    let list = parts([("list", number()), ("people", number())]);
    parts([("things", many(parts([("thing", number()), ("lists", many(list))])))]).into()
});

/// For the ID of a list, the share of people who open it first.
pub type Shares = IndexMap<Id, f64>;

/// For each thing in a list, where people look first. What the model skipped is left out.
///
/// The model judges a finished menu as a whole. It sees every list at once, with the headings above it.
pub async fn shares(model: &Model, top: &Category) -> Result<IndexMap<Id, Shares>> {
    let mut lists = Vec::new();
    find_lists(top, &[], &mut lists);
    if lists.len() < 2 {
        return Ok(IndexMap::new());
    }
    let mut holds: IndexMap<Id, usize> = IndexMap::new();
    for (n, (_, list)) in lists.iter().enumerate() {
        holds.extend(list.listed().map(|entry| (entry.id.clone(), n + 1)));
    }
    let mut menu = vec!["Lists:".to_owned()];
    menu.extend(listed(lists.iter().map(|(path, _)| path)));
    menu.extend([String::new(), "Things:".into()]);
    let (menu, lists, home) = (&menu, &lists, &holds);
    let judge = |batch: Vec<Arc<Entry>>| async move {
        let thing = |entry: &Arc<Entry>| format!("{} [is in {}]", entry.summary(LETTERS), home[&entry.id]);
        let prompt = [&menu[..], &listed(batch.iter().map(thing))].concat().join("\n");
        let said = model.ask(SYSTEM, prompt, &SHAPE).await?;
        let mut found = IndexMap::new();
        for (row, entry) in numbered(said.rows("things"), &batch, "thing") {
            let mut people: Shares = IndexMap::new();
            for one in row.rows("lists") {
                let list = place(one.number("list"), lists.len());
                if let Some(list) = list.filter(|_| one.number("people") > 0) {
                    *people.entry(lists[list].1.id.clone()).or_default() += one.number("people") as f64;
                }
            }
            let total: f64 = people.values().sum();
            people.values_mut().for_each(|n| *n /= total);
            if !people.is_empty() {
                found.insert(entry.id.clone(), people);
            }
        }
        Ok(found)
    };
    let by_id = top.by_id();
    // Mixed, so that things of one kind do not follow each other to one list.
    let mut mixed: Vec<Arc<Entry>> = holds.keys().map(|key| by_id[key].clone()).collect();
    Shuffler::new(mixed.len()).shuffle(&mut mixed);
    in_batches(&mixed, BATCH, judge).await
}

/// Every list at the end of a branch, with the headings that lead to it. Nobody opens "Other" on
/// purpose.
fn find_lists(top: &Category, above: &[String], found: &mut Vec<(String, Arc<Category>)>) {
    for inside in top.headings().filter(|inside| !inside.is_other()) {
        let path = below(above, inside);
        if inside.is_list() {
            found.push((path.join(" > "), inside.clone()));
        } else {
            find_lists(inside, &path, found);
        }
    }
}
