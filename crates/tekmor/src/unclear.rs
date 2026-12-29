//! Find names that do not say what the thing is.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{in_batches, listed, many, number, parts, place, prompt, Model, Row, Shape};
use crate::chance::Shuffler;
use crate::error::Result;
use crate::items::{Entry, Id};

const SYSTEM: &str = prompt!("unclear");
const BATCH: usize = 40;
const SAMPLE: usize = 60;
static SHAPE: Shape = Shape::new(|| parts([("unclear", many(number()))]).into());

/// The IDs of entries whose name alone does not settle what they are in this catalog.
///
/// A model that has to describe "Seal" will describe something, and it may be the wrong thing. Only
/// names without a description are checked, because a description settles it.
pub async fn unclear(
    model: &Model,
    entries: &[Arc<Entry>],
    catalog: &[Arc<Entry>],
) -> Result<HashSet<Id>> {
    let bare = |entry: &&Arc<Entry>| entry.text == entry.name && entry.hint.is_empty();
    let bare: Vec<Arc<Entry>> = entries.iter().filter(bare).cloned().collect();
    let shown = Shuffler::new(catalog.len()).sample(catalog, SAMPLE);
    let mut sample = vec!["Sample of the catalog:".to_owned()];
    sample.extend(shown.iter().map(|entry| format!("- {}", entry.name)));
    sample.extend(["".into(), "Names:".into()]);
    let sample = &sample;
    let check = |batch: Vec<Arc<Entry>>| async move {
        let lines = [&sample[..], &listed(batch.iter().map(|entry| &entry.name))].concat();
        let said = model.ask(SYSTEM, lines.join("\n"), &SHAPE).await?;
        let found = said.numbers("unclear").filter_map(|n| place(n, batch.len()));
        Ok(found.map(|n| (batch[n].id.clone(), ())).collect::<IndexMap<_, _>>())
    };
    Ok(in_batches(&bare, BATCH, check).await?.into_keys().collect())
}
