//! What other people opened after typing something like this.

use std::collections::{HashMap, VecDeque};
use std::sync::Mutex;

use crate::desk::Desk;
use crate::embed::Embedder;
use crate::error::Result;
use crate::items::Id;
use crate::text::is_blank;
use crate::tuning::Tuning;
use crate::vectors::{largest, Matrix};
use crate::visits::Visit;

/// Learns from visits that say what was typed and which item was opened.
///
/// It remembers items, not categories, so what it learned still holds after a retrain. A visit is only
/// noted when it comes in, and turned into a vector at the next search, so that nobody waits for it.
pub struct Memory {
    /// How many visits count. Older ones make room for later ones.
    pub keep: usize,
    notes: Mutex<Notes>,
}

/// What was opened, and at which visit, counted from the first.
type Opening = (Id, usize);

#[derive(Default)]
struct Notes {
    /// Every visit so far, also those that say nothing.
    visits: usize,
    /// What was typed and what was opened, for visits without a vector yet.
    waiting: VecDeque<(String, Opening)>,
    /// How many have left the line, with a vector or because too many came after them.
    gone: usize,
    typed: Matrix,
    opened: Vec<Opening>,
    /// How many have a vector or had one.
    count: usize,
}

impl Memory {
    pub fn new<'a>(visits: impl IntoIterator<Item = &'a Visit>, keep: usize) -> Self {
        let memory = Self { keep, notes: Mutex::default() };
        visits.into_iter().for_each(|visit| memory.add(visit));
        memory
    }

    pub fn add(&self, visit: &Visit) {
        let mut notes = self.notes.lock().unwrap();
        notes.visits += 1;
        let (Some(typed), Some(found)) = (&visit.context, &visit.found) else { return };
        if is_blank(typed) {
            return;
        }
        let opening = (found.clone(), notes.visits);
        notes.waiting.push_back((typed.clone(), opening));
        if notes.waiting.len() > self.keep {
            notes.waiting.pop_front();
            notes.gone += 1;
        }
    }

    /// Gives every visit that waits a vector. Call it before asking for shares.
    pub async fn catch_up(&self, desk: &Desk, embedder: &Embedder) -> Result<()> {
        let (from, waiting) = {
            let notes = self.notes.lock().unwrap();
            (notes.gone, notes.waiting.clone())
        };
        if waiting.is_empty() {
            return Ok(());
        }
        let texts: Vec<&str> = waiting.iter().map(|(typed, _)| typed.as_str()).collect();
        let vectors = embedder.vectors(desk, &texts).await?;
        let mut notes = self.notes.lock().unwrap();
        // Another search may have done some of these while this one waited for the vectors.
        let done = notes.gone - from;
        for (vector, (_, opening)) in vectors.rows().zip(&waiting).skip(done) {
            let row = notes.count % self.keep;
            if row < notes.opened.len() {
                notes.typed.row_mut(row).copy_from_slice(vector);
                notes.opened[row] = opening.clone();
            } else {
                notes.typed.push(vector);
                notes.opened.push(opening.clone());
            }
            notes.count += 1;
            notes.gone += 1;
            notes.waiting.pop_front();
        }
        Ok(())
    }

    /// For each entry, its share of the earlier visits that began with something like this.
    ///
    /// When visits are split, `tuning.split` raises them, so together they can be more than one.
    pub fn shares(
        &self,
        typed: &[f32],
        row_of: &HashMap<Id, usize>,
        size: usize,
        tuning: &Tuning,
    ) -> Vec<f64> {
        let notes = self.notes.lock().unwrap();
        let mut total = vec![0.0; size];
        if notes.opened.is_empty() || tuning.visits == 0.0 {
            return total;
        }
        let (alike, room) = (tuning.alike as f32, (1.0 - tuning.alike) as f32);
        for (close, (opened, visit)) in notes.typed.times(typed).into_iter().zip(&notes.opened) {
            let near = f64::from((close - alike) / room);
            let counts = near > 0.0 && visit + self.keep > notes.visits;
            if let Some(&row) = row_of.get(opened).filter(|_| counts) {
                total[row] += near * near;
            }
        }
        let visits: f64 = total.iter().sum();
        if visits > 0.0 {
            let most = total[largest(&total)] / visits;
            let scale = (visits + tuning.caution) * most.powf(tuning.split);
            total.iter_mut().for_each(|share| *share /= scale);
        }
        total
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::Job;
    use std::sync::Arc;

    #[test]
    fn the_latest_visits_count() {
        let visits: Vec<Visit> = ["a", "b", "c"]
            .iter()
            .map(|id| Visit::new(vec![], Some((*id).into()), Some("red lamp".into())))
            .collect();
        let memory = Arc::new(Memory::new(&visits, 2));
        let tuning = Tuning { caution: 0.0, split: 0.0, ..Tuning::default() };
        let shares = |memory: Arc<Memory>| {
            let tuning = tuning.clone();
            let work = Job::new(1, |desk| async move {
                let words = Embedder::words();
                memory.catch_up(&desk, &words).await?;
                let typed = words.vectors(&desk, &["red lamp"]).await?;
                let rows = ["a", "b", "c"].iter().enumerate().map(|(n, id)| ((*id).into(), n)).collect();
                Ok(memory.shares(typed.row(0), &rows, 3, &tuning))
            });
            work.run(|_| unreachable!()).unwrap()
        };
        assert_eq!(shares(memory.clone()), [0.0, 0.5, 0.5]);
        memory.add(&visits[0]);
        assert_eq!(shares(memory.clone()), [0.5, 0.0, 0.5]);
        // Someone who found nothing is a visit too, so that a menu that is loaded counts the same.
        memory.add(&Visit::default());
        assert_eq!(shares(memory), [1.0, 0.0, 0.0]);
    }
}
