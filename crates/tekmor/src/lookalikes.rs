//! Each item's closest lookalikes, and whether they have changed since it was described.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use crate::described::{Described, Description};
use crate::desk::Desk;
use crate::embed::Embedder;
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::vectors::{nearest, Matrix};

/// Lookalikes that an entry is told apart from.
pub const COUNT: usize = 5;

/// Compares the lookalikes an entry has now with the ones it had when it was described.
///
/// One sentence of a description says what sets the entry apart from its lookalikes. It stays true
/// until those are really different, which is rare: when a catalog grew by a tenth, about 7% of its
/// entries had two new lookalikes out of five.
pub struct Neighborhood {
    ids: Vec<Id>,
    row_of: HashMap<Id, usize>,
    vectors: Matrix,
}

impl Neighborhood {
    /// This many new lookalikes, out of five, make the sentence worth writing again.
    const MOVED: usize = 2;

    pub async fn new(desk: &Desk, embedder: &Embedder, entries: &[Arc<Entry>]) -> Result<Self> {
        // In order of ID, so that equally close entries are always taken in the same order.
        let mut entries: Vec<&Arc<Entry>> = entries.iter().collect();
        entries.sort_by(|a, b| a.id.cmp(&b.id));
        entries.dedup_by(|a, b| a.id == b.id);
        let texts: Vec<String> = entries.iter().map(|entry| entry.embedded()).collect();
        let vectors = embedder.vectors(desk, &texts).await?;
        let ids: Vec<Id> = entries.iter().map(|entry| entry.id.clone()).collect();
        let row_of = ids.iter().enumerate().map(|(row, id)| (id.clone(), row)).collect();
        Ok(Self { ids, row_of, vectors })
    }

    /// The closest others for each of these entries, closest first.
    pub fn lookalikes(&self, keys: &[Id]) -> HashMap<Id, Vec<Id>> {
        let rows: Vec<usize> = keys.iter().map(|key| self.row_of[key]).collect();
        let near = nearest(&self.vectors, &rows, COUNT);
        let named = |row: Vec<usize>| row.into_iter().map(|n| self.ids[n].clone()).collect();
        keys.iter().cloned().zip(near.into_iter().map(named)).collect()
    }

    /// Note the lookalikes of entries that have just been described.
    pub fn remember(&self, described: &Described, keys: impl IntoIterator<Item = Id>) -> Described {
        let keys: Vec<Id> = keys.into_iter().filter(|key| described.by_id.contains_key(key)).collect();
        let mut by_id = described.by_id.clone();
        for (key, lookalikes) in self.lookalikes(&keys) {
            let about = Description { lookalikes, ..(*by_id[&key]).clone() };
            by_id.insert(key, Arc::new(about));
        }
        described.with(by_id)
    }

    /// Entries with several new lookalikes. Those from before lookalikes were noted are left out.
    pub fn moved(&self, described: &Described) -> Vec<Id> {
        let noted = described.by_id.iter().filter(|(_, about)| !about.lookalikes.is_empty());
        let noted: Vec<Id> =
            noted.map(|(key, _)| key.clone()).filter(|key| self.row_of.contains_key(key)).collect();
        let now = self.lookalikes(&noted);
        let new = |key: &Id| {
            let before: HashSet<&Id> = described.by_id[key].lookalikes.iter().collect();
            now[key].iter().filter(|other| !before.contains(other)).count()
        };
        let mut moved: Vec<Id> = noted.into_iter().filter(|key| new(key) >= Self::MOVED).collect();
        moved.sort();
        moved
    }
}
