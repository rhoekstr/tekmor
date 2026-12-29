//! Describe every item at several levels, from the broad area it belongs to down to what it is.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{
    in_batches, listed, many, number, numbered, parts, prompt, words, yes_or_no, Model, Row, Shape,
};
use crate::chance::Shuffler;
use crate::described::{Described, Description, Level};
use crate::desk::both;
use crate::embed::Embedder;
use crate::error::Result;
use crate::glossary::{explained, misleading};
use crate::items::{Entry, Id};
use crate::lookalikes::COUNT;
use crate::names::Shortener;
use crate::text::{self, folded, squeezed};
use crate::unclear::unclear;
use crate::vectors::nearest;

const GUIDE: &str = prompt!("guide");
const DESCRIBE: &str = prompt!("describe");
const PLAIN: &str = prompt!("plain");
const APART: &str = prompt!("apart");
const NEARBY: &str = prompt!("nearby");

static GUIDE_SHAPE: Shape = Shape::new(|| {
    let level =
        [("name", words()), ("question", words()), ("closed", yes_or_no()), ("values", many(words()))];
    parts([("levels", many(parts(level)))]).into()
});
static DESCRIBE_SHAPE: Shape = Shape::new(|| {
    let thing = [("thing", number()), ("levels", many(words())), ("also", many(words()))];
    parts([("things", many(parts(thing)))]).into()
});
static NEARBY_SHAPE: Shape = Shape::new(|| {
    parts([("things", many(parts([("thing", number()), ("searches", many(words()))])))]).into()
});
static SENTENCE_SHAPE: Shape =
    Shape::new(|| parts([("things", many(parts([("thing", number()), ("text", words())])))]).into());

/// Things the model sees when it decides on the levels.
const SAMPLE: usize = 400;
const BATCH: usize = 25;
/// Letters of the owner's text.
const LONGEST: usize = 500;
/// Things in a batch that is asked again.
const SECOND_BATCH: usize = 5;

/// Agrees on the levels for a catalog first, then describes every entry with them.
pub struct Describer {
    /// Does the bulk of the work.
    pub write: Model,
    pub plan: Model,
    pub embedder: Arc<Embedder>,
}

/// Lines about some things, with their names, because some words in names need explaining.
struct Things<'a> {
    names: Vec<&'a str>,
    about: Vec<String>,
}

impl Describer {
    /// Descriptors for `entries`.
    ///
    /// To add to a catalog that has been described already, pass what is `known` about it, so that the
    /// levels and the meaning of words stay the same. Pass the entries that are there now as `beside`,
    /// so that the new ones are told apart from those too.
    pub async fn describe(
        &self,
        entries: &[Arc<Entry>],
        known: Option<&Described>,
        beside: &[Arc<Entry>],
    ) -> Result<Described> {
        let catalog = [entries, beside].concat();
        // A bare name can mean two things. For those, the category the owner gave settles it.
        let checking = unclear(&self.plan, entries, &catalog);
        let guide = async {
            match known {
                Some(known) => Ok((known.levels.clone(), known.words.clone())),
                None => both(self.guide(entries), misleading(&self.plan, entries)).await,
            }
        };
        let (unclear, (levels, words)) = both(checking, guide).await?;
        let entries: Vec<Arc<Entry>> = entries
            .iter()
            .map(|entry| if unclear.contains(&entry.id) { explained_in_full(entry) } else { entry.clone() })
            .collect();

        let ask = |batch: Vec<Arc<Entry>>| self.ask(&levels, &words, batch);
        let mut said = in_batches(&entries, BATCH, ask).await?;
        // A long reply can leave things out. Smaller batches get those a second chance.
        let missed: Vec<_> = entries.iter().filter(|e| !said.contains_key(&e.id)).cloned().collect();
        said.extend(in_batches(&missed, SECOND_BATCH, ask).await?);
        let about = |entry: &Arc<Entry>| {
            let about = said.get(&entry.id).cloned().unwrap_or_else(|| Description::empty(levels.len()));
            (entry.id.clone(), Arc::new(about))
        };
        let first = Described { by_id: entries.iter().map(about).collect(), levels: levels.clone(), words };
        self.add_sentences(&first, &entries, beside, &unclear).await
    }

    /// Write again what sets entries apart, and keep everything else that was said about them.
    ///
    /// `entries` carry their own text, without descriptors. Where the model gives nothing the old
    /// sentence stays.
    pub async fn refresh(
        &self,
        described: &Described,
        entries: &[Arc<Entry>],
        lookalikes: &HashMap<Id, Vec<String>>,
    ) -> Result<Described> {
        let about = |entry: &Arc<Entry>| {
            let old = &described.by_id[&entry.id];
            if old.unclear {
                with_area(&explained_in_full(entry), old)
            } else {
                with_area(entry, old)
            }
        };
        let things = Things {
            names: entries.iter().map(|entry| entry.name.as_str()).collect(),
            about: entries.iter().map(about).collect(),
        };
        let told = self.apart(&described.words, &things, entries, lookalikes).await?;
        let mut by_id = described.by_id.clone();
        for (entry, sentence) in entries.iter().zip(told).filter(|(_, sentence)| !sentence.is_empty()) {
            let old = &by_id[&entry.id];
            let plain = old.sentences.first().cloned().unwrap_or_default();
            let fresh = Description { sentences: vec![plain, sentence], ..(**old).clone() };
            by_id.insert(entry.id.clone(), Arc::new(fresh));
        }
        Ok(described.with(by_id))
    }

    async fn add_sentences(
        &self,
        first: &Described,
        entries: &[Arc<Entry>],
        beside: &[Arc<Entry>],
        unclear: &HashSet<Id>,
    ) -> Result<Described> {
        let things = Things {
            names: entries.iter().map(|entry| entry.name.as_str()).collect(),
            about: entries.iter().map(|entry| with_area(entry, &first.by_id[&entry.id])).collect(),
        };
        let lookalikes = self.lookalikes(first, entries, beside).await?;
        let taken = beside.iter().flat_map(|entry| [entry.name.as_str(), &entry.short]);
        let shortener = Shortener { model: &self.write, words: &first.words, beside: &lookalikes };
        let sentences = both(self.sentences(PLAIN, &first.words, &things), async {
            if lookalikes.is_empty() {
                return Ok(None);
            }
            self.apart(&first.words, &things, entries, &lookalikes).await.map(Some)
        });
        let names = shortener.names(entries, taken.filter(|name| !name.is_empty()));
        let ((plain, apart), (short, nearby)) =
            both(sentences, both(names, self.nearby(&first.words, &things))).await?;
        let mut by_id = IndexMap::new();
        for (row, (entry, plain)) in entries.iter().zip(plain).enumerate() {
            let mut sentences = vec![plain];
            sentences.extend(apart.as_ref().map(|apart| apart[row].clone()));
            let about = Description {
                sentences,
                short: short.get(&entry.id).cloned().unwrap_or_default(),
                nearby: nearby.get(&row).cloned().unwrap_or_default(),
                unclear: unclear.contains(&entry.id),
                ..(*first.by_id[&entry.id]).clone()
            };
            by_id.insert(entry.id.clone(), Arc::new(about));
        }
        Ok(first.with(by_id))
    }

    /// The names of the closest others for each entry. None when an entry is alone.
    async fn lookalikes(
        &self,
        first: &Described,
        entries: &[Arc<Entry>],
        beside: &[Arc<Entry>],
    ) -> Result<HashMap<Id, Vec<String>>> {
        let others = [entries, beside].concat();
        if others.len() < 2 {
            return Ok(HashMap::new());
        }
        let everyone = [&first.enrich(entries)[..], beside].concat();
        let texts: Vec<String> = everyone.iter().map(|entry| entry.name_and_text()).collect();
        let vectors = self.embedder.vectors(&self.write.desk, &texts).await?;
        let near = nearest(&vectors, &(0..entries.len()).collect::<Vec<_>>(), COUNT);
        let named = |row: Vec<usize>| row.into_iter().map(|n| others[n].name.clone()).collect();
        Ok(entries.iter().map(|entry| entry.id.clone()).zip(near.into_iter().map(named)).collect())
    }

    async fn apart(
        &self,
        words: &IndexMap<String, String>,
        things: &Things<'_>,
        entries: &[Arc<Entry>],
        lookalikes: &HashMap<Id, Vec<String>>,
    ) -> Result<Vec<String>> {
        let beside = |(entry, about): (&Arc<Entry>, &String)| {
            format!("{about} | Lookalikes: {}", lookalikes[&entry.id].join("; "))
        };
        let about = entries.iter().zip(&things.about).map(beside).collect();
        self.sentences(APART, words, &Things { names: things.names.clone(), about }).await
    }

    /// One sentence for each thing, or an empty one where the model gave none.
    async fn sentences(
        &self,
        system: &str,
        words: &IndexMap<String, String>,
        things: &Things<'_>,
    ) -> Result<Vec<String>> {
        let write = |rows: Vec<usize>| async move {
            let prompt = self.about(words, things, &rows).await?;
            let said = self.write.ask(system, prompt, &SENTENCE_SHAPE).await?;
            let told = numbered(said.rows("things"), &rows, "thing");
            let told = told.filter(|(row, _)| !text::is_blank(row.text("text")));
            Ok(told.map(|(row, &at)| (at, squeezed(row.text("text")))).collect::<IndexMap<_, _>>())
        };
        let everything: Vec<usize> = (0..things.about.len()).collect();
        let mut written = in_batches(&everything, BATCH, write).await?;
        let missed: Vec<usize> =
            everything.iter().copied().filter(|row| !written.contains_key(row)).collect();
        written.extend(in_batches(&missed, SECOND_BATCH, write).await?);
        Ok(everything.iter().map(|row| written.swap_remove(row).unwrap_or_default()).collect())
    }

    /// For each thing, by its row, what people search for who would be glad to find it.
    async fn nearby(
        &self,
        words: &IndexMap<String, String>,
        things: &Things<'_>,
    ) -> Result<IndexMap<usize, Vec<String>>> {
        let write = |rows: Vec<usize>| async move {
            let prompt = self.about(words, things, &rows).await?;
            let said = self.write.ask(NEARBY, prompt, &NEARBY_SHAPE).await?;
            let searches = |row: &serde_json::Value| {
                let some = row.texts("searches").take(5).filter(|search| !text::is_blank(search));
                some.map(|search| squeezed(&search.to_lowercase())).collect::<Vec<_>>()
            };
            let told = numbered(said.rows("things"), &rows, "thing");
            Ok(told.map(|(row, &at)| (at, searches(row))).collect::<IndexMap<_, _>>())
        };
        in_batches(&(0..things.about.len()).collect::<Vec<_>>(), BATCH, write).await
    }

    /// A prompt about these things, with what to know about the words in their names.
    async fn about(
        &self,
        words: &IndexMap<String, String>,
        things: &Things<'_>,
        rows: &[usize],
    ) -> Result<String> {
        let names: Vec<&str> = rows.iter().map(|&row| things.names[row]).collect();
        let mut lines = explained(&self.write, words, &names).await?;
        lines.push("Things:".into());
        lines.extend(listed(rows.iter().map(|&row| &things.about[row])));
        Ok(lines.join("\n"))
    }

    /// The levels at which this catalog is described.
    async fn guide(&self, entries: &[Arc<Entry>]) -> Result<Vec<Level>> {
        let mut shown = Shuffler::new(entries.len()).sample(entries, SAMPLE);
        let said = loop {
            let mut lines = vec!["Sample:".to_owned()];
            lines.extend(shown.iter().map(|entry| format!("- {}", entry.summary(150))));
            match self.plan.ask(GUIDE, lines.join("\n"), &GUIDE_SHAPE).await {
                Ok(said) => break said,
                // One thing in the sample can be enough for a refusal, so try a smaller one.
                Err(error) if error.is_unusable_reply() && shown.len() >= 20 => {
                    shown.truncate(shown.len() / 2);
                }
                Err(error) => return Err(error),
            }
        };
        let level = |row: &serde_json::Value| Level {
            name: row.text("name").into(),
            question: row.text("question").into(),
            values: row.texts("values").map(str::to_owned).collect(),
            closed: row.yes("closed"),
        };
        Ok(said.rows("levels").iter().map(level).collect())
    }

    async fn ask(
        &self,
        levels: &[Level],
        words: &IndexMap<String, String>,
        batch: Vec<Arc<Entry>>,
    ) -> Result<IndexMap<Id, Description>> {
        let mut lines = vec!["Levels:".to_owned()];
        for (n, level) in levels.iter().enumerate() {
            let how = if level.closed { "choose" } else { "write" };
            lines.push(format!("{}. {} ({how}): {}", n + 1, level.name, level.question));
            lines.push(format!("   Values: {}", level.values.join("; ")));
        }
        lines.push(String::new());
        let names: Vec<&str> = batch.iter().map(|entry| entry.name.as_str()).collect();
        lines.extend(explained(&self.write, words, &names).await?);
        lines.push("Things:".into());
        lines.extend(listed(batch.iter().map(|entry| entry.summary(LONGEST))));
        let said = self.write.ask(DESCRIBE, lines.join("\n"), &DESCRIBE_SHAPE).await?;
        let mut found = IndexMap::new();
        for (row, entry) in numbered(said.rows("things"), &batch, "thing") {
            let mut given = row.texts("levels").map(squeezed);
            let kept = levels.iter().map(|level| known(&given.next().unwrap_or_default(), level));
            let levels = kept.collect();
            let also = row.texts("also").take(4).map(squeezed).filter(|word| !word.is_empty());
            let about = Description { levels, also: also.collect(), ..Description::default() };
            found.insert(entry.id.clone(), about);
        }
        Ok(found)
    }
}

/// The entry with the category its owner keeps it in.
fn explained_in_full(entry: &Entry) -> Arc<Entry> {
    Arc::new(Entry { text: entry.explained(), ..entry.clone() })
}

fn with_area(entry: &Entry, about: &Description) -> String {
    let broad: Vec<&str> =
        about.levels.iter().take(3).map(String::as_str).filter(|value| !value.is_empty()).collect();
    format!("{} [{}]", entry.summary(LONGEST), broad.join("; "))
}

/// A value the level allows. Closed levels accept only their own list.
fn known(value: &str, level: &Level) -> String {
    let same = folded(value);
    let listed = level.values.iter().rev().map(|known| squeezed(known)).find(|known| folded(known) == same);
    listed.unwrap_or_else(|| if level.closed { String::new() } else { value.to_lowercase() })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_closed_level_accepts_only_its_own_values() {
        let mut level = Level {
            name: String::new(),
            question: String::new(),
            values: vec!["Food  & Drink".into()],
            closed: true,
        };
        assert_eq!(known("food & drink", &level), "Food & Drink");
        assert_eq!(known("Toys", &level), "");
        level.closed = false;
        assert_eq!(known("Toys", &level), "toys");
    }
}
