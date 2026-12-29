//! Decide which items belong together by asking where a person would look for each one.

use std::collections::HashMap;
use std::sync::Arc;

use indexmap::{IndexMap, IndexSet};

use crate::asking::{
    in_batches, listed, many, number, numbered, parts, path_above, place, prompt, words, Model, Row, Shape,
};
use crate::chance::Shuffler;
use crate::error::{Error, Kind, Result};
use crate::items::{Entry, Id};
use crate::menu::LARGEST_MENU;
use crate::text::{is_blank, squeezed};

const PLAN: &str = prompt!("plan");
const FILE: &str = prompt!("file");
const ALSO: &str = prompt!("also");
/// How often the categories are planned. Later plans see what the one before led to.
const ROUNDS: usize = 2;
/// Things the first plan sees.
const FIRST_LOOK: usize = 300;
/// Things a later plan sees of each category.
const SAMPLE: usize = 25;
const BATCH: usize = 40;
/// Letters of a description.
const LONGEST: usize = 400;

static PLAN_SHAPE: Shape =
    Shape::new(|| parts([("categories", many(parts([("title", words()), ("covers", words())])))]).into());
static FILE_SHAPE: Shape =
    Shape::new(|| parts([("filed", many(parts([("thing", number()), ("category", number())])))]).into());

/// The number of a category for each entry, or none for an entry that fits in no category.
pub type Filed = HashMap<Id, Option<usize>>;

/// Plans a menu's categories with a language model, then files every entry into one of them.
#[derive(Clone)]
pub struct ModelFiler {
    pub write: Model,
    pub plan: Model,
}

/// What a plan led to, for the next one to see.
struct FirstDraft {
    titles: Vec<String>,
    inside: Vec<Vec<Arc<Entry>>>,
    homeless: Vec<Arc<Entry>>,
}

impl ModelFiler {
    /// Refile the entries of a rough grouping.
    pub async fn file(&self, groups: &[Vec<Arc<Entry>>], above: &[String]) -> Result<Filed> {
        let (entries, ways) = (groups.concat(), groups.len());
        let look = Shuffler::new(ways).sample(&entries, FIRST_LOOK);
        let mut sample = vec!["Sample:".to_owned()];
        sample.extend(look.iter().map(|entry| format!("- {}", entry.full())));
        sample.push(String::new());
        let mut titles = match self.categories(ways, above, sample).await {
            Ok(titles) => titles,
            Err(error) if error.is_unusable_reply() => {
                return Ok(entries.iter().map(|entry| (entry.id.clone(), None)).collect())
            }
            Err(error) => return Err(error),
        };
        let mut filed = self.follow(&titles, &entries, above).await?;
        for _ in 1..ROUNDS {
            let mut draft = FirstDraft { inside: vec![vec![]; titles.len()], titles, homeless: vec![] };
            for entry in &entries {
                let home = filed[&entry.id].map_or(&mut draft.homeless, |n| &mut draft.inside[n]);
                home.push(entry.clone());
            }
            titles = match self.categories(ways, above, draft.shown()).await {
                Ok(titles) => titles,
                Err(error) if error.is_unusable_reply() => return Ok(filed),
                Err(error) => return Err(error),
            };
            filed = self.follow(&titles, &entries, above).await?;
        }
        Ok(filed)
    }

    /// Where a person who reads only the titles would look for each entry.
    pub async fn follow(&self, titles: &[String], entries: &[Arc<Entry>], above: &[String]) -> Result<Filed> {
        self.file_all(titles, entries, above, None).await
    }

    /// A second category, for the entries that many people would look for there. `home` says where
    /// each is already.
    pub async fn also(
        &self,
        titles: &[String],
        entries: &[Arc<Entry>],
        home: &HashMap<Id, usize>,
        above: &[String],
    ) -> Result<HashMap<Id, usize>> {
        let found = self.file_all(titles, entries, above, Some(home)).await?;
        let elsewhere = found.into_iter().filter_map(|(key, n)| Some((key, n?)));
        Ok(elsewhere.filter(|(key, n)| home[key] != *n).collect())
    }

    /// Each category as "heading: what it covers".
    async fn categories(&self, ways: usize, above: &[String], shown: Vec<String>) -> Result<Vec<String>> {
        let (fewest, most) = (ways.saturating_sub(3).max(2), LARGEST_MENU.min(ways + 5));
        let mut lines = path_above(above);
        lines.extend([format!("Write {fewest} to {most} categories."), String::new()]);
        lines.extend(shown);
        let said = self.plan.ask(PLAN, lines.join("\n"), &PLAN_SHAPE).await?;
        let rows = said.rows("categories").iter().filter(|row| !is_blank(row.text("title")));
        let tidy = |title| self.plan.language.tidy(title);
        let planned: IndexSet<String> = rows
            .map(|row| format!("{}: {}", tidy(row.text("title")), squeezed(row.text("covers"))))
            .collect();
        if planned.is_empty() {
            return Err(Error::new(Kind::Garbled, "The model planned a menu without any categories."));
        }
        Ok(planned.into_iter().take(most).collect())
    }

    async fn file_all(
        &self,
        titles: &[String],
        entries: &[Arc<Entry>],
        above: &[String],
        home: Option<&HashMap<Id, usize>>,
    ) -> Result<Filed> {
        let system = if home.is_none() { FILE } else { ALSO };
        let mut menu = path_above(above);
        menu.push("Categories:".into());
        menu.extend(listed(titles));
        menu.extend([String::new(), "Things:".into()]);
        let menu = &menu;
        let file = |batch: Vec<Arc<Entry>>| async move {
            let thing = |entry: &Arc<Entry>| match home {
                Some(home) => format!("{} [is in {}]", entry.summary(LONGEST), home[&entry.id] + 1),
                None => entry.summary(LONGEST),
            };
            let prompt = [&menu[..], &listed(batch.iter().map(thing))].concat().join("\n");
            let said = self.write.ask(system, prompt, &FILE_SHAPE).await?;
            let rows = numbered(said.rows("filed"), &batch, "thing");
            let placed = rows.filter_map(|(row, entry)| {
                Some((entry.id.clone(), Some(place(row.number("category"), titles.len())?)))
            });
            Ok(placed.collect::<IndexMap<_, _>>())
        };
        // Mixed batches keep neighbors from being filed together only because they arrive together.
        let mut mixed = entries.to_vec();
        Shuffler::new(mixed.len()).shuffle(&mut mixed);
        let mut filed: Filed = entries.iter().map(|entry| (entry.id.clone(), None)).collect();
        filed.extend(in_batches(&mixed, BATCH, file).await?);
        Ok(filed)
    }
}

impl FirstDraft {
    fn shown(&self) -> Vec<String> {
        let some = |group: &[Arc<Entry>], seed: usize| {
            let shown = if group.len() <= SAMPLE {
                group.to_vec()
            } else {
                Shuffler::new(seed).sample(group, SAMPLE)
            };
            shown.into_iter().map(|entry| format!("- {}", entry.full())).collect::<Vec<_>>()
        };
        let mut lines = vec![
            "This is a second draft. Below is the first, with what was filed in it.".to_owned(),
            String::new(),
        ];
        for (n, (title, group)) in self.titles.iter().zip(&self.inside).enumerate() {
            lines.push(format!("{title} ({} things):", group.len()));
            lines.extend(some(group, n + 1));
            lines.push(String::new());
        }
        if !self.homeless.is_empty() {
            lines.push(format!("Fits nowhere yet ({} things):", self.homeless.len()));
            lines.extend(some(&self.homeless, 0));
        }
        lines
    }
}
