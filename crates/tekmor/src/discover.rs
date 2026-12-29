//! Show people useful things they did not ask for.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::desk::Desk;
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::menu::{Category, ROOT};
use crate::state::Tools;
use crate::text::is_blank;
use crate::tuning::Tuning;
use crate::vectors::{dot, ranked, unit, Matrix};
use crate::wordsearch::{Counted, WordIndex};

/// Finds entries by the needs they also serve, not by what they are.
pub struct Discoverer {
    tools: Tools,
    tuning: Tuning,
    entries: Vec<Arc<Entry>>,
    /// The entry that serves each need, by its row.
    serves: Vec<usize>,
    needs: Matrix,
    vectors: Matrix,
    /// The words of each entry, to go by when the embedder knows no meaning.
    words: Option<(WordIndex, Vec<Arc<Counted>>)>,
    row_of: HashMap<Id, usize>,
}

impl Discoverer {
    /// `nearby` holds, for each entry, short searches made by people who would be glad to find it but
    /// would not think to ask for it.
    pub async fn new(
        desk: &Desk,
        tools: Tools,
        entries: Vec<Arc<Entry>>,
        nearby: &IndexMap<Id, Vec<String>>,
        tuning: Tuning,
    ) -> Result<Self> {
        let (mut serves, mut needs) = (Vec::new(), Vec::new());
        for (row, entry) in entries.iter().enumerate() {
            for need in nearby.get(&entry.id).into_iter().flatten() {
                serves.push(row);
                needs.push(need);
            }
        }
        let needs = tools.embedder.vectors(desk, &needs).await?;
        let embedded: Vec<String> = entries.iter().map(|entry| entry.embedded()).collect();
        let vectors = tools.embedder.vectors(desk, &embedded).await?;
        let words = if tools.embedder.knows_meaning() {
            None
        } else {
            let counted = tools.language.counted(desk, &embedded).await?;
            Some((WordIndex::new(&counted), counted))
        };
        let row_of = entries.iter().enumerate().map(|(row, entry)| (entry.id.clone(), row)).collect();
        Ok(Self { tools, tuning, entries, serves, needs, vectors, words, row_of })
    }

    /// Entries that serve this need, without those already `shown` and without near copies.
    pub async fn related(&self, desk: &Desk, text: &str, shown: &HashSet<Id>) -> Result<Vec<Arc<Entry>>> {
        if self.needs.is_empty() || is_blank(text) {
            return Ok(Vec::new());
        }
        let wanted = self.tools.embedder.vectors(desk, &[text]).await?;
        let mut best = vec![-1.0f32; self.entries.len()];
        for (&row, close) in self.serves.iter().zip(self.needs.times(wanted.row(0))) {
            best[row] = best[row].max(close);
        }
        let Tuning { suggestions, related, copies, .. } = self.tuning;
        let mut picked: Vec<usize> = Vec::new();
        for row in ranked(&best) {
            if picked.len() == suggestions || f64::from(best[row]) < related {
                break;
            }
            let close = |&other: &usize| f64::from(dot(self.vectors.row(other), self.vectors.row(row)));
            if !shown.contains(&self.entries[row].id) && picked.iter().map(close).all(|n| n < copies) {
                picked.push(row);
            }
        }
        Ok(picked.into_iter().map(|row| self.entries[row].clone()).collect())
    }

    /// What to show next to one entry: things like it, and its fellows in every other way people look.
    ///
    /// For a book that is similar books, others by its author, and one book each by similar authors. The
    /// second goes by the name of that author, and the third by the heading of the way, such as
    /// "Authors". `ways` holds, for each heading, the value of every entry that has one.
    pub fn beside(
        &self,
        entry: &Id,
        ways: &IndexMap<String, IndexMap<Id, String>>,
        limit: usize,
    ) -> Vec<Category> {
        let own = self.row_of[entry];
        let (order, similar) = match &self.words {
            None => {
                let mut order = ranked(&self.vectors.times(self.vectors.row(own)));
                order.retain(|&row| row != own);
                (order.clone(), order)
            }
            Some((words, counted)) => {
                let shared = words.scores(&counted[own]);
                let mut order = ranked(&shared);
                order.retain(|&row| row != own);
                // Without a word in common, nothing says that two things are alike.
                let similar = order.iter().copied().filter(|&row| shared[row] > 0.0).collect();
                (order, similar)
            }
        };
        let mut groups = vec![("similar".to_owned(), &self.tools.language.similar, similar)];
        for (title, values) in ways {
            let value = |row: usize| values.get(&self.entries[row].id).map_or("", String::as_str);
            let Some(mine) = values.get(entry).filter(|mine| !mine.is_empty()) else { continue };
            let same = order.iter().copied().filter(|&row| value(row) == mine).collect();
            groups.push((format!("same:{title}"), mine, same));
            let first = |near: String| order.iter().copied().find(|&row| value(row) == near);
            let alike = self.most_similar(values, mine, limit).into_iter().filter_map(first).collect();
            groups.push((format!("near:{title}"), title, alike));
        }
        let groups = groups.into_iter().filter(|(_, _, rows)| !rows.is_empty() && limit > 0);
        let shown = |rows: Vec<usize>| {
            rows.into_iter().take(limit).map(|row| self.entries[row].clone().into()).collect()
        };
        groups
            .map(|(id, title, rows)| Category::new(format!("{ROOT}beside:{id}"), title, shown(rows)))
            .collect()
    }

    /// The values whose entries are, on the whole, closest in meaning to those with this one.
    fn most_similar(&self, values: &IndexMap<Id, String>, mine: &str, limit: usize) -> Vec<String> {
        let mut rows: HashMap<&str, Vec<usize>> = HashMap::new();
        for (id, value) in values.iter().filter(|(_, value)| !value.is_empty()) {
            if let Some(&row) = self.row_of.get(id) {
                rows.entry(value).or_default().push(row);
            }
        }
        let Some(own) = rows.remove(mine) else { return Vec::new() };
        let mut others: Vec<(&str, Vec<usize>)> =
            rows.into_iter().filter(|(_, rows)| rows.len() > 1).collect();
        others.sort();
        let middle = self.vectors.mean(own);
        let close = |(_, rows): &(&str, Vec<usize>)| {
            let mut other = self.vectors.mean(rows.iter().copied());
            unit(&mut other);
            dot(&other, &middle)
        };
        let close: Vec<f32> = others.iter().map(close).collect();
        ranked(&close).into_iter().take(limit).map(|n| others[n].0.to_owned()).collect()
    }
}
