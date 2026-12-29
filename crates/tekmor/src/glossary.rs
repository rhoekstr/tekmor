//! Explain the words in names that mean something else in this catalog than a reader would think.
//!
//! Things are described a few at a time. Whoever sees "Allocation of Age" alone may take it for a
//! table of ages, and take the next one for something else. Beside a hundred names like it, what the
//! word means is clear, and then every batch can be told the same.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{in_batches, many, number, numbered, parts, prompt, words, Model, Row, Shape};
use crate::chance::Shuffler;
use crate::desk::together;
use crate::error::Result;
use crate::items::Entry;
use crate::text;

const SYSTEM: &str = prompt!("glossary");
/// At most this many are asked about, the most widespread first.
const WORDS: usize = 90;
/// A word is asked about when at least this share of the names have it.
const SHARE: f64 = 1.0 / 50.0;
/// And at least this many names.
const FEWEST: f64 = 5.0;
/// Names shown with each word.
const SHOWN: usize = 8;
/// How often the model is asked, each time with other names beside the words. Only a word that is
/// listed every time is explained, because a needless note changes descriptions for nothing.
const READINGS: usize = 3;
static SHAPE: Shape =
    Shape::new(|| parts([("words", many(parts([("thing", number()), ("meaning", words())])))]).into());

/// What to know about each word that misleads, by the word in the form in which it is counted.
pub async fn misleading(model: &Model, entries: &[Arc<Entry>]) -> Result<IndexMap<String, String>> {
    let (desk, language) = (&model.desk, &model.language);
    let mixed: Vec<Arc<Entry>> = Shuffler::new(entries.len()).sample(entries, entries.len());
    let texts: Vec<&str> = mixed.iter().map(|entry| entry.name.as_str()).collect();
    let mut names: IndexMap<String, Vec<&str>> = IndexMap::new();
    for (name, counted) in texts.iter().zip(language.counted(desk, &texts).await?) {
        for word in counted.keys().filter(|word| !word.chars().all(char::is_numeric)) {
            names.entry(word.clone()).or_default().push(name);
        }
    }
    let least = FEWEST.max(SHARE * entries.len() as f64);
    let mut shared: Vec<(&String, &Vec<&str>)> =
        names.iter().filter(|(_, having)| having.len() as f64 >= least).collect();
    shared.sort_by(|a, b| b.1.len().cmp(&a.1.len()).then_with(|| a.0.cmp(b.0)));
    shared.truncate(WORDS);
    if shared.is_empty() {
        return Ok(IndexMap::new());
    }

    let readings = (0..READINGS).map(|turn| {
        let shared = &shared;
        in_batches(shared, WORDS, move |batch| async move {
            let mut lines = vec!["Words:".to_owned()];
            for (number, (word, having)) in batch.iter().enumerate() {
                // The other readings start further on in the names, and go round when there are few.
                let from = turn * SHOWN % having.len();
                let shown: Vec<&str> =
                    having[from..].iter().chain(&having[..from]).take(SHOWN).copied().collect();
                lines.push(format!(
                    "{}. {} (in {} of {} names): {}",
                    number + 1,
                    written(model, word, shown[0]).await?,
                    having.len(),
                    entries.len(),
                    shown.join("; ")
                ));
            }
            let said = model.ask(SYSTEM, lines.join("\n"), &SHAPE).await?;
            let rows = numbered(said.rows("words"), &batch, "thing");
            let told = rows.filter(|(row, _)| !text::is_blank(row.text("meaning")));
            Ok(told
                .map(|(row, (word, _))| ((*word).clone(), text::squeezed(row.text("meaning"))))
                .collect::<IndexMap<_, _>>())
        })
    });
    let mut readings = together(readings).await?.into_iter();
    let mut first = readings.next().unwrap_or_default();
    let others: Vec<_> = readings.collect();
    first.retain(|word, _| others.iter().all(|one| one.contains_key(word)));
    Ok(first)
}

/// The word as it stands in this name, because a counted word can be cut short.
async fn written(model: &Model, word: &str, name: &str) -> Result<String> {
    let parts: Vec<&str> = text::words(name).collect();
    let counted = model.language.counted(&model.desk, &parts).await?;
    let same = parts.iter().zip(counted).find(|(_, words)| words.len() == 1 && words.contains_key(word));
    Ok(same.map_or(word, |(part, _)| text::unpunctuated(part)).to_owned())
}

/// What to tell a model about the words in these names, or nothing when none of them mislead.
pub async fn explained(
    model: &Model,
    words: &IndexMap<String, String>,
    names: &[&str],
) -> Result<Vec<String>> {
    if words.is_empty() {
        return Ok(Vec::new());
    }
    let counted = model.language.counted(&model.desk, names).await?;
    let used: HashSet<&String> = counted.iter().flat_map(|words| words.keys()).collect();
    let notes: Vec<String> = words
        .iter()
        .filter(|(word, _)| used.contains(word))
        .map(|(_, meaning)| format!("- {meaning}"))
        .collect();
    if notes.is_empty() {
        return Ok(notes);
    }
    Ok([vec!["About words in these names:".into()], notes, vec![String::new()]].concat())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{entry, with_model};
    use serde_json::json;

    #[test]
    fn a_word_counts_when_every_reading_says_that_it_misleads() {
        let mut readings = 0;
        let reply = |prompt: &str| {
            readings += 1;
            let row = |word: &str| {
                let line = prompt.lines().find(|line| line.contains(&format!(". {word} (in")))?;
                let number: i64 = line.split_once('.')?.0.parse().ok()?;
                Some(json!({"thing": number, "meaning": format!("{word} is odd")}))
            };
            assert!(row("rare").is_none() && row("2024").is_none());
            let odd = [Some("Worsted"), (readings < 3).then_some("Wool")];
            Some(
                json!({"words": odd.into_iter().flatten().map(|word| row(word).unwrap()).collect::<Vec<_>>()}),
            )
        };
        let found = with_model(reply, |model| async move {
            let mut yarns: Vec<_> = (0..9).map(|n| entry(&format!("Worsted Wool 2024 {n}"), "")).collect();
            yarns.push(entry("rare", ""));
            misleading(&model, &yarns).await
        });
        assert_eq!(found.values().collect::<Vec<_>>(), ["Worsted is odd"]);
    }

    #[test]
    fn only_the_words_in_these_names_are_explained() {
        let told = with_model(
            |_| None,
            |model| async move {
                let words = [("sock", "Sock is a yarn"), ("lace", "Lace is a yarn")];
                let words = words.map(|(word, meaning)| (word.to_owned(), meaning.to_owned())).into();
                explained(&model, &words, &["Sock 5"]).await
            },
        );
        assert_eq!(told, ["About words in these names:", "- Sock is a yarn", ""]);
    }
}
