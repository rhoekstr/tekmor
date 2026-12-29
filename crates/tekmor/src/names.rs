//! Short names for things whose official name is too long for a menu. The official name is kept and
//! never changed.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{in_batches, many, number, numbered, parts, prompt, words, Model, Row, Shape};
use crate::error::Result;
use crate::glossary::explained;
use crate::items::{Entry, Id};
use crate::language::repeated;
use crate::text::folded;

const SYSTEM: &str = prompt!("names");
const BATCH: usize = 20;
/// How often names that cannot be used are asked for again.
const ROUNDS: usize = 4;
static SHAPE: Shape =
    Shape::new(|| parts([("names", many(parts([("thing", number()), ("name", words())])))]).into());

/// Writes names short enough for a menu.
pub struct Shortener<'a> {
    pub model: &'a Model,
    /// What to know about words in the names that mislead.
    pub words: &'a IndexMap<String, String>,
    /// The names of each entry's lookalikes.
    pub beside: &'a HashMap<Id, Vec<String>>,
}

impl Shortener<'_> {
    /// Short names by entry ID, only for entries that need one. `taken` are the names in use.
    ///
    /// An entry that gets no good name keeps its official one.
    pub async fn names(
        &self,
        entries: &[Arc<Entry>],
        taken: impl Iterator<Item = &str>,
    ) -> Result<HashMap<Id, String>> {
        let language = &self.model.language;
        let (fitting, mut waiting): (Vec<_>, Vec<_>) =
            entries.iter().cloned().partition(|entry| language.fits_a_menu(&entry.name));
        let mut used: HashSet<String> = taken.map(folded).collect();
        used.extend(fitting.iter().map(|entry| folded(&entry.name)));
        let mut good = HashMap::new();
        let mut tried: HashMap<Id, Vec<String>> = HashMap::new();
        for _ in 0..ROUNDS {
            if waiting.is_empty() {
                break;
            }
            let drafts = self.ask(&waiting, &tried).await?;
            let clashes = repeated(drafts.values().map(String::as_str));
            let mut left = Vec::new();
            for entry in waiting {
                let draft = drafts.get(&entry.id).cloned().unwrap_or_default();
                let same = folded(&draft);
                let problem = language.name_problem(&draft).or_else(|| {
                    (clashes.contains(&same) || used.contains(&same))
                        .then(|| "is also the name of something else".into())
                });
                let Some(problem) = problem else {
                    good.insert(entry.id.clone(), draft);
                    continue;
                };
                if !draft.is_empty() {
                    tried.entry(entry.id.clone()).or_default().push(format!("\"{draft}\" {problem}"));
                }
                left.push(entry);
            }
            used.extend(good.values().map(|name| folded(name)));
            waiting = left;
        }
        Ok(good)
    }

    async fn ask(
        &self,
        entries: &[Arc<Entry>],
        tried: &HashMap<Id, Vec<String>>,
    ) -> Result<IndexMap<Id, String>> {
        let write = |batch: Vec<Arc<Entry>>| async move {
            let names: Vec<&str> = batch.iter().map(|entry| entry.name.as_str()).collect();
            let mut lines = explained(self.model, self.words, &names).await?;
            lines.push("Things:".into());
            for (n, entry) in batch.iter().enumerate() {
                lines.push(format!("{}. {}", n + 1, entry.name));
                for (what, about) in
                    [("Lookalikes", self.beside.get(&entry.id)), ("Cannot be used", tried.get(&entry.id))]
                {
                    if let Some(about) = about.filter(|about| !about.is_empty()) {
                        lines.push(format!("   {what}: {}", about.join("; ")));
                    }
                }
            }
            let said = self.model.ask(SYSTEM, lines.join("\n"), &SHAPE).await?;
            let rows = numbered(said.rows("names"), &batch, "thing");
            let tidy = |name| self.model.language.tidy(name);
            Ok(rows
                .map(|(row, entry)| (entry.id.clone(), tidy(row.text("name"))))
                .collect::<IndexMap<_, _>>())
        };
        in_batches(entries, BATCH, write).await
    }
}
