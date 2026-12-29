//! What a model has said about a catalog.

use std::sync::Arc;

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};

use crate::items::{Entry, Id};

/// One way of describing things. `values` is the full list for a broad level, else examples.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Level {
    pub name: String,
    pub question: String,
    pub values: Vec<String>,
    pub closed: bool,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Description {
    /// One descriptor per level, in the guide's order. Empty where the model gave none.
    pub levels: Vec<String>,
    /// Other words people use for the same thing.
    pub also: Vec<String>,
    /// What it is, for someone who cannot name it, and what sets it apart from its lookalikes. In that
    /// order, and empty where the model gave none.
    pub sentences: Vec<String>,
    /// At most four words, when the official name is longer than that.
    pub short: String,
    /// Searches by people who would be glad to find it, but would not think to ask for it.
    pub nearby: Vec<String>,
    /// Whether the name alone does not say what the thing is.
    pub unclear: bool,
    /// IDs of the closest others when this was written. The second sentence tells it from those.
    pub lookalikes: Vec<Id>,
}

impl Description {
    /// One in which the model gave nothing.
    pub fn empty(levels: usize) -> Self {
        Self { levels: vec![String::new(); levels], ..Self::default() }
    }

    /// Whether this says the same, whatever the lookalikes were.
    fn says_the_same(&self, other: &Self) -> bool {
        self.levels == other.levels
            && self.also == other.also
            && self.sentences == other.sentences
            && self.short == other.short
            && self.nearby == other.nearby
            && self.unclear == other.unclear
    }
}

/// A catalog with a description for every entry.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Described {
    pub levels: Vec<Level>,
    /// What to know about words in the names that mislead, by the word in the form it is counted in.
    #[serde(default)]
    pub words: IndexMap<String, String>,
    pub by_id: IndexMap<Id, Arc<Description>>,
}

impl Described {
    /// What was said about an entry, or an empty description when it has none yet.
    pub fn about(&self, entry: &str) -> Arc<Description> {
        let known = self.by_id.get(entry).cloned();
        known.unwrap_or_else(|| Arc::new(Description::empty(self.levels.len())))
    }

    /// The same, for these entries alone.
    pub fn only(&self, keep: impl Fn(&Id) -> bool) -> Self {
        let by_id = self.by_id.iter().filter(|(key, _)| keep(key));
        self.with(by_id.map(|(key, about)| (key.clone(), about.clone())).collect())
    }

    pub fn with(&self, by_id: IndexMap<Id, Arc<Description>>) -> Self {
        Self { levels: self.levels.clone(), by_id, words: self.words.clone() }
    }

    /// Entries that are described in other words than before.
    pub fn differing(&self, earlier: Option<&Self>) -> Vec<Id> {
        let before = |key: &Id| earlier.and_then(|earlier| earlier.by_id.get(key));
        let same = |key: &Id, about: &Description| before(key).is_some_and(|old| old.says_the_same(about));
        let mut found: Vec<Id> =
            self.by_id.iter().filter(|(key, about)| !same(key, about)).map(|(key, _)| key.clone()).collect();
        found.sort();
        found
    }

    /// The same entries, with a short name and with their descriptors in the text.
    pub fn enrich(&self, entries: &[Arc<Entry>]) -> Vec<Arc<Entry>> {
        let enriched = |entry: &Arc<Entry>| {
            let about = self.about(&entry.id);
            let (text, short) = (told(entry, &about), about.short.clone());
            Arc::new(Entry { text, short, ..(**entry).clone() })
        };
        entries.iter().map(enriched).collect()
    }
}

fn told(entry: &Entry, about: &Description) -> String {
    let also = about.also.join(", ");
    // The sentences go first, because embedding models stop reading long texts partway.
    let mut parts: Vec<&str> = about.sentences.iter().map(String::as_str).collect();
    parts.push(&also);
    parts.extend(about.levels.iter().rev().map(String::as_str));
    if entry.text != entry.name {
        parts.push(&entry.text);
    }
    parts.retain(|part| !part.is_empty());
    if parts.is_empty() {
        entry.text.clone()
    } else {
        parts.join(". ")
    }
}
