//! What goes in and out, as JavaScript writes it.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;
use serde::Deserialize;
use serde_json::{json, Map, Value};
use tekmor::effort::EffortModel;
use tekmor::error::{Error, Kind, Result};
use tekmor::items::{Entry, Id, Item};
use tekmor::language::{Language, Splitter};
use tekmor::layout::Layout;
use tekmor::likes::Likes;
use tekmor::menu::{Category, Choice};
use tekmor::tuning::Tuning;
use tekmor::visits::Visit;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Thing {
    id: String,
    text: String,
    #[serde(default)]
    name: String,
    #[serde(default)]
    fields: IndexMap<String, String>,
    variant_of: Option<String>,
}

impl From<Thing> for Item {
    fn from(thing: Thing) -> Self {
        let Thing { id, text, name, fields, variant_of } = thing;
        Self { id: id.into(), text, name, fields, variant_of: variant_of.map(Id::from) }
    }
}

pub fn thing(item: &Item) -> Value {
    let mut made = json!({ "id": &*item.id, "text": item.text, "name": item.name, "fields": item.fields });
    if let Some(lead) = &item.variant_of {
        made["variantOf"] = (**lead).into();
    }
    made
}

#[derive(Deserialize)]
pub struct Path {
    #[serde(default)]
    chosen: Vec<String>,
    found: Option<String>,
    context: Option<String>,
}

impl From<Path> for Visit {
    fn from(Path { chosen, found, context }: Path) -> Self {
        Self::new(chosen.into_iter().map(Id::from).collect(), found.map(Id::from), context)
    }
}

pub fn path(visit: &Visit) -> Value {
    json!({ "chosen": texts(&visit.chosen), "found": visit.found.as_deref(), "context": visit.context })
}

/// A recommender's scores, whether there is a function to ask for them, or nothing.
#[derive(Deserialize)]
#[serde(untagged)]
pub enum Liked {
    Ask(bool),
    Scores(Vec<(String, f64)>),
}

impl From<Liked> for Likes {
    fn from(liked: Liked) -> Self {
        match liked {
            Liked::Ask(true) => Self::Ask,
            Liked::Ask(false) => Self::None,
            Liked::Scores(scores) => {
                Self::Scores(scores.into_iter().map(|(id, score)| (id.into(), score)).collect())
            }
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Lines {
    results: Option<usize>,
    fewest: Option<usize>,
    more: Option<usize>,
    menus: Option<usize>,
    above: Option<usize>,
    close: Option<f64>,
}

impl Lines {
    pub fn checked(self) -> Result<Layout> {
        let usual = Layout::default();
        let layout = Layout {
            results: self.results.unwrap_or(usual.results),
            fewest: self.fewest.unwrap_or(usual.fewest),
            more: self.more.or(usual.more),
            menus: self.menus.unwrap_or(usual.menus),
            above: self.above.unwrap_or(usual.above),
            close: self.close.unwrap_or(usual.close),
        };
        layout.checked()
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Costs {
    open_cost: Option<f64>,
    read_cost: Option<f64>,
    back_in_opens: Option<f64>,
}

impl From<Costs> for EffortModel {
    fn from(costs: Costs) -> Self {
        let usual = Self::default();
        Self {
            open_cost: costs.open_cost.unwrap_or(usual.open_cost),
            read_cost: costs.read_cost.unwrap_or(usual.read_cost),
            back_in_opens: costs.back_in_opens.unwrap_or(usual.back_in_opens),
        }
    }
}

/// A language, with what differs from English.
#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Spoken {
    name: Option<String>,
    words: Option<Words>,
    note: Option<String>,
    heading_words: Option<usize>,
    heading_letters: Option<usize>,
    name_words: Option<usize>,
    name_letters: Option<usize>,
    joining: Option<HashSet<String>>,
    vague: Option<HashSet<String>>,
    nothing: Option<HashSet<String>>,
    small: Option<HashSet<String>>,
    similar: Option<String>,
    other: Option<String>,
    group: Option<String>,
    everything: Option<String>,
    closest: Option<String>,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Words {
    English,
    Plain,
    /// A function of the app's.
    Own,
}

impl Spoken {
    pub fn checked(self) -> Result<Arc<Language>> {
        fn set<T>(place: &mut T, given: Option<T>) {
            if let Some(given) = given {
                *place = given;
            }
        }
        let mut made = Language::default();
        let words = self.words.map(|words| match words {
            Words::English => Splitter::English,
            Words::Plain => Splitter::Plain,
            Words::Own => Splitter::Host,
        });
        set(&mut made.words, words);
        set(&mut made.name, self.name);
        set(&mut made.note, self.note);
        set(&mut made.heading_words, self.heading_words);
        set(&mut made.heading_letters, self.heading_letters);
        set(&mut made.name_words, self.name_words);
        set(&mut made.name_letters, self.name_letters);
        set(&mut made.joining, self.joining);
        set(&mut made.vague, self.vague);
        set(&mut made.nothing, self.nothing);
        set(&mut made.small, self.small);
        set(&mut made.similar, self.similar);
        set(&mut made.other, self.other);
        set(&mut made.group, self.group);
        set(&mut made.everything, self.everything);
        set(&mut made.closest, self.closest);
        made.checked().map(Arc::new)
    }
}

pub fn tuning(settings: &Map<String, Value>) -> Result<Tuning> {
    Tuning::from_settings(settings)
}

pub fn wrong(error: impl std::fmt::Display) -> Error {
    Error::new(Kind::Type, error.to_string())
}

pub fn texts<T: AsRef<str>>(texts: &[T]) -> Vec<&str> {
    texts.iter().map(AsRef::as_ref).collect()
}

pub fn entry(entry: &Entry) -> Value {
    json!({
        "kind": "item",
        "id": &*entry.id,
        "label": entry.label(),
        "name": entry.name,
        "text": entry.text,
        "itemIds": texts(&entry.item_ids),
        "type": entry.of_type,
        "detail": entry.detail,
    })
}

pub fn entries(entries: &[Arc<Entry>]) -> Value {
    entries.iter().map(|one| entry(one)).collect()
}

/// A heading, without what is under it.
pub fn heading(category: &Category) -> Value {
    let (title, under) = (&category.title, &category.under);
    let label = if under.is_empty() { title.clone() } else { format!("{under} › {title}") };
    json!({
        "kind": "heading",
        "id": &*category.id,
        "label": label,
        "title": title,
        "under": under,
        "size": category.by_id().len(),
    })
}

pub fn headings(categories: &[Arc<Category>]) -> Value {
    categories.iter().map(|one| heading(one)).collect()
}

/// A heading with its options, and with everything below those when it is `whole`.
pub fn opened(category: &Category, whole: bool) -> Value {
    let option = |option: &Choice| match option {
        Choice::Entry(inside) => entry(inside),
        Choice::Category(inside) if whole => opened(inside, true),
        Choice::Category(inside) => heading(inside),
    };
    let mut made = heading(category);
    made["options"] = category.options.iter().map(option).collect();
    made
}
