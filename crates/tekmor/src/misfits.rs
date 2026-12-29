//! Find things that sit under a heading where nobody would expect them.
//!
//! Asking where a thing belongs is not enough. Among poor choices something is always the least bad.
//! So a language model sees each heading with what is under it, and is asked what does not belong.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{
    in_batches, listed, many, number, numbered, parts, path_above, place, prompt, Model, Row, Shape,
};
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::text;

const SYSTEM: &str = prompt!("misfits");
/// Things under one heading that are checked together.
const SHELF: usize = 40;
/// Headings in one question.
const BATCH: usize = 4;
/// Letters of a description.
const LONGEST: usize = 90;
static SHAPE: Shape = Shape::new(|| {
    parts([("headings", many(parts([("heading", number()), ("misfits", many(number()))])))]).into()
});

/// Every category number with the ID of an entry that its heading does not honestly cover.
pub type Misfits = HashSet<(usize, Id)>;

pub async fn misfits(
    model: &Model,
    titles: &[String],
    members: &[Vec<Arc<Entry>>],
    above: &[String],
) -> Result<Misfits> {
    // Part of one category each, small enough to check in one go.
    let shelves: Vec<(usize, &[Arc<Entry>])> = members
        .iter()
        .enumerate()
        .flat_map(|(number, group)| group.chunks(SHELF).map(move |shelf| (number, shelf)))
        .collect();
    let found = in_batches(&shelves, BATCH, |batch| {
        let mut lines = path_above(above);
        for (n, (category, shelf)) in batch.iter().enumerate() {
            lines.push(format!("Heading {}: {}", n + 1, titles[*category]));
            lines.extend(listed(shelf.iter().map(|entry| about(entry))));
            lines.push(String::new());
        }
        async move {
            let said = model.ask(SYSTEM, lines.join("\n"), &SHAPE).await?;
            let mut found = IndexMap::new();
            for (row, (category, shelf)) in numbered(said.rows("headings"), &batch, "heading") {
                let wrong = row.numbers("misfits").filter_map(|n| place(n, shelf.len()));
                found.extend(wrong.map(|n| ((*category, shelf[n].id.clone()), ())));
            }
            Ok(found)
        }
    });
    Ok(found.await?.into_keys().collect())
}

fn about(entry: &Entry) -> String {
    if entry.text == entry.name {
        return entry.full();
    }
    format!("{}: {}", entry.full(), text::start(&text::squeezed(&entry.text), LONGEST))
}
