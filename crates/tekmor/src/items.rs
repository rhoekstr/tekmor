//! What a catalog is made of.

use std::sync::Arc;

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};

use crate::error::{Error, Result};
use crate::text;

/// An ID. Cheap to copy, because every part of a menu refers to things by ID.
pub type Id = Arc<str>;

/// One thing in the catalog. `name` is official and is always shown exactly as given.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub id: Id,
    pub text: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub name: String,
    #[serde(default, skip_serializing_if = "IndexMap::is_empty")]
    pub fields: IndexMap<String, String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub variant_of: Option<Id>,
}

impl Item {
    pub fn shown_name(&self) -> &str {
        if self.name.is_empty() {
            &self.text
        } else {
            &self.name
        }
    }

    /// The ID of the entry that shows this item.
    pub fn entry_id(&self) -> &Id {
        match &self.variant_of {
            Some(lead) if !lead.is_empty() => lead,
            _ => &self.id,
        }
    }
}

/// One line in a menu: a single item, or a group of variants behind a picker.
#[derive(Clone, Debug, PartialEq)]
pub struct Entry {
    pub id: Id,
    pub name: String,
    pub text: String,
    pub item_ids: Vec<Id>,
    pub hint: String,
    /// A name of at most four words, for when the official one is too long for a menu.
    pub short: String,
    /// Where the owner of the catalog keeps it. Only used when the name alone is unclear.
    pub category: String,
}

impl Entry {
    /// What a menu shows.
    pub fn label(&self) -> String {
        with_hint(if self.short.is_empty() { &self.name } else { &self.short }, &self.hint)
    }

    /// The official name, with the hint. What a model gets to see.
    pub fn full(&self) -> String {
        with_hint(&self.name, &self.hint)
    }

    /// The text, with the owner's category when there is one.
    pub fn explained(&self) -> String {
        if self.category.is_empty() {
            self.text.clone()
        } else {
            format!("{}. Listed under {}", self.text, self.category)
        }
    }

    /// What is turned into a vector to compare it with others.
    pub fn embedded(&self) -> String {
        if self.text == self.name {
            self.name.clone()
        } else {
            self.name_and_text()
        }
    }

    /// The name and the text, even when they are the same.
    pub fn name_and_text(&self) -> String {
        format!("{}. {}", self.name, self.text)
    }

    /// The name and the start of the text. The name alone when the text adds nothing.
    pub fn summary(&self, longest: usize) -> String {
        if self.text == self.name {
            return self.name.clone();
        }
        format!("{}: {}", self.name, text::start(&text::squeezed(&self.text), longest))
    }
}

fn with_hint(name: &str, hint: &str) -> String {
    if hint.is_empty() {
        name.to_owned()
    } else {
        format!("{name}: {hint}")
    }
}

/// Combine items that share `variant_of` into one entry, in catalog order.
///
/// The entry takes its name from the item the variants point to, or from the first variant when that
/// item is not in the catalog.
pub fn group<'a>(items: impl IntoIterator<Item = &'a Item>) -> Result<Vec<Entry>> {
    let mut groups: IndexMap<&Id, Vec<&Item>> = IndexMap::new();
    let mut seen = std::collections::HashSet::new();
    for item in items {
        if !seen.insert(&item.id) {
            return Err(Error::catalog(format!("Two items share the id {}.", text::quoted(&item.id))));
        }
        groups.entry(item.entry_id()).or_default().push(item);
    }
    let entry = |(key, members): (&Id, Vec<&Item>)| {
        let lead = members.iter().find(|item| item.id == *key).unwrap_or(&members[0]);
        let field = |name: &str| lead.fields.get(name).cloned().unwrap_or_default();
        Entry {
            id: key.clone(),
            name: lead.shown_name().to_owned(),
            text: lead.text.clone(),
            item_ids: members.iter().map(|item| item.id.clone()).collect(),
            hint: field("hint"),
            short: String::new(),
            category: field("category"),
        }
    };
    Ok(groups.into_iter().map(entry).collect())
}
