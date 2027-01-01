//! How people really looked, counted from their visits. Nothing leaves the device for this.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::described::Described;
use crate::desk::Desk;
use crate::error::Result;
use crate::items::{Id, Item};
use crate::language::Language;
use crate::menu::Category;
use crate::visits::Visit;
use crate::ways::{branch_id, raw, sources_of};

/// Counts how many people looked each way.
///
/// Someone who types "austen" and opens "Emma" looked by author: the word is in the author's name, and
/// not in what the book is called or in the kind of book it is. Someone who opens "Authors", or a
/// heading below it, did so too.
#[derive(Default)]
pub struct Evidence {
    total: usize,
    looked: HashMap<String, f64>,
}

impl Evidence {
    /// What earlier visits say about every way there could be, also those without a branch yet.
    pub async fn of(
        desk: &Desk,
        language: &Language,
        visits: &[Arc<Visit>],
        top: &Category,
        items: &[Arc<Item>],
        described: Option<&Described>,
        aside: &[String],
    ) -> Result<Self> {
        let sources = sources_of(items, described, aside);
        let values: Vec<IndexMap<Id, String>> =
            sources.iter().map(|source| raw(source, items, described, language)).collect();
        let branches: Vec<String> = sources.iter().map(|source| format!("{}/", branch_id(source))).collect();
        let entry_of = top.by_item();

        let mut found = Self::default();
        for visit in visits {
            let entry = visit.found.as_ref().and_then(|id| entry_of.get(id));
            let typed = language.counted(desk, &[visit.context.as_deref().unwrap_or("")]).await?.remove(0);
            if (entry.is_none() || typed.is_empty()) && visit.chosen.is_empty() {
                continue;
            }
            found.total += 1;
            let way_of = |key: &Id| {
                // The slash tells the branch of "price" from the one of "price.range".
                branches.iter().position(|branch| format!("{key}/").starts_with(branch))
            };
            let mut looked: BTreeSet<&String> =
                visit.chosen.iter().filter_map(way_of).map(|n| &sources[n]).collect();
            if let Some(entry) = entry.filter(|_| looked.is_empty()) {
                // What it is called, and what kind of thing it is.
                let about = described.map(|described| described.about(&entry.id)).unwrap_or_default();
                let kind: Vec<&str> = [entry.name.as_str()]
                    .into_iter()
                    .chain(about.levels.iter().take(2).chain(&about.also).map(String::as_str))
                    .collect();
                let mut texts = vec![kind.join(" ")];
                texts.extend(values.iter().map(|way| way.get(&entry.id).cloned().unwrap_or_default()));
                let mut counted = language.counted(desk, &texts).await?.into_iter();
                let kind = counted.next().unwrap_or_default();
                let typed: HashSet<&String> = typed.keys().filter(|word| !kind.contains_key(*word)).collect();
                let named =
                    counted.zip(&sources).filter(|(words, _)| typed.iter().any(|w| words.contains_key(*w)));
                looked = named.map(|(_, source)| source).collect();
            }
            for way in &looked {
                *found.looked.entry((*way).clone()).or_default() += 1.0 / looked.len() as f64;
            }
        }
        Ok(found)
    }

    /// The share of people who look this way: the first judgement, corrected by what they did.
    pub fn settle(&self, way: &str, first: f64, caution: f64) -> f64 {
        let looked = self.looked.get(way).copied().unwrap_or(0.0);
        (caution * first + looked) / (caution + self.total as f64)
    }
}

/// Some of what people typed, with what they then opened, for a model to read.
pub fn searches_of(visits: &[Arc<Visit>], top: &Category, count: usize) -> Vec<(String, String)> {
    let entry_of = top.by_item();
    let typed = visits.iter().filter_map(|visit| {
        let entry = entry_of.get(visit.found.as_ref()?)?;
        Some((visit.context.clone()?, entry.full()))
    });
    crate::chance::Shuffler::new(0).sample(&typed.collect::<Vec<_>>(), count)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{item, menu, with_model};

    fn shares(visits: Vec<Visit>) -> [f64; 2] {
        with_model(
            |_| None,
            |model| async move {
                let ids = ["emma", "persuasion", "dracula"];
                let maker = |id: &str| if id == "dracula" { "Bram Stoker" } else { "Jane Austen" };
                let made = |id: &str| {
                    let fields = [("author", maker(id)), ("author.born", "1775")];
                    Item { fields: fields.map(|(k, v)| (k.to_owned(), v.to_owned())).into(), ..item(id) }
                };
                let items: Vec<_> = ids.iter().map(|id| Arc::new(made(id))).collect();
                let visits: Vec<_> = visits.into_iter().map(Arc::new).collect();
                let top = menu(&[("Novels", &ids)]);
                let found =
                    Evidence::of(&model.desk, &model.language, &visits, &top, &items, None, &[]).await?;
                Ok(["field:author", "field:author.born"].map(|way| found.settle(way, 0.2, 10.0)))
            },
        )
    }

    fn visit(chosen: &[&str], found: &str, typed: &str) -> Visit {
        Visit::new(chosen.iter().map(|&key| key.into()).collect(), Some(found.into()), Some(typed.into()))
    }

    #[test]
    fn people_who_type_a_makers_name_teach_that_makers_matter() {
        assert_eq!(shares(vec![]), [0.2, 0.2]);
        assert_eq!(shares(vec![visit(&[], "emma", "austen"); 10]), [0.6, 0.1]);
        // The word is in the name of the thing, so it says nothing about another way.
        assert_eq!(shares(vec![visit(&[], "emma", "emma"); 10]), [0.1, 0.1]);
    }

    #[test]
    fn opening_a_heading_of_another_way_counts_and_fields_are_told_apart() {
        assert_eq!(shares(vec![visit(&["menu:by-field:author/x"], "emma", ""); 10]), [0.6, 0.1]);
        assert_eq!(shares(vec![visit(&["menu:by-field:author.born"], "emma", ""); 10]), [0.1, 0.6]);
    }
}
