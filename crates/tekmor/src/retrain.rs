//! Build a menu again from what it holds now and what people did with it.

use std::collections::BTreeSet;
use std::sync::Arc;

use crate::branches::keep_ids;
use crate::build::Builder;
use crate::catalog::grouped;
use crate::error::Result;
use crate::habits::{give, moves};
use crate::items::Entry;
use crate::own::aside;
use crate::state::State;
use crate::visits::Visit;

/// What an app may ask of a retrain, besides the retrain itself.
#[derive(Clone, Copy, Debug, Default)]
pub struct Wishes {
    /// Write the sentence that sets an entry apart again, for those whose lookalikes have changed.
    pub refresh_lookalikes: bool,
    /// Let the model read some of the searches people typed. Those can be personal.
    pub show_searches: bool,
}

pub async fn retrained(
    before: &State,
    builder: &Builder,
    visits: &[Arc<Visit>],
    wishes: Wishes,
) -> Result<State> {
    let entries = grouped(&before.items)?;
    let described = match &before.described {
        None => builder.describe(&entries).await?.map(Arc::new),
        Some(described) if builder.has_model() => {
            let bare =
                |entry: &&Arc<Entry>| described.about(&entry.id).levels.iter().all(|level| level.is_empty());
            let bare: Vec<Arc<Entry>> = entries.iter().filter(bare).cloned().collect();
            let mut now = builder.describe_more(described, &bare, &before.top.distinct()).await?;
            if wishes.refresh_lookalikes {
                now = builder.refresh(now, &entries).await?;
            }
            Some(Arc::new(now))
        }
        Some(described) => Some(described.clone()),
    };
    let generation = before.generation + 1;
    let wanted = builder.wanted(before.heading_field.as_deref(), &before.items);
    let aside = aside(before.heading_field.as_ref(), before.type_field.as_ref());
    let homes = before.multiple_homes;
    let built = builder.menu(&entries, described.as_ref(), before.effort, homes, wanted.as_ref()).await?;
    let top = keep_ids(&before.top, &built, generation);
    let moves = moves(&top, visits, &before.effort, &before.tuning);
    let ways = builder
        .ways(&top, &before.items, described.as_deref(), &before.ways, visits, wishes.show_searches, &aside)
        .await?;
    Ok(State {
        items: before.items.clone(),
        top: Arc::new(give(&top, &moves)),
        described,
        effort: before.effort,
        tuning: before.tuning.clone(),
        added: BTreeSet::new(),
        weak: BTreeSet::new(),
        generation,
        multiple_homes: before.multiple_homes,
        ways: Arc::new(ways),
        learned: moves.into_iter().map(|one| (one.entry, one.to)).collect(),
        type_field: before.type_field.clone(),
        heading_field: before.heading_field.clone(),
    })
}
