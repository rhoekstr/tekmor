//! Choose what each menu is split by, the way a decision tree chooses its next question.

use std::collections::BTreeMap;
use std::sync::Arc;

use crate::described::Described;
use crate::effort::MenuSizer;
use crate::embed::Embedder;
use crate::error::Result;
use crate::filing::{Filed, ModelFiler};
use crate::items::Entry;
use crate::menu::{LARGEST_MENU, MIN_CATEGORY_SIZE};
use crate::split::{renumbered, rows_of, split};
use crate::vectors::{dot, largest, unit, Matrix};

/// How much larger than an even share a group of descriptors may be.
const SLACK: f64 = 3.0;

/// One level a menu could be split by, and the effort that split would cost a person.
struct Question {
    cost: f64,
    /// The entries that have each value.
    having: BTreeMap<String, Vec<Arc<Entry>>>,
}

/// Splits by the descriptor level that saves the most effort, then files whole descriptors.
///
/// Things described alike therefore stay together. A model only combines descriptors when a level has
/// more of them than fit in one menu.
#[derive(Clone)]
pub struct TreeFiler {
    pub described: Arc<Described>,
    pub filer: ModelFiler,
    pub embedder: Arc<Embedder>,
    pub sizer: Arc<MenuSizer>,
}

impl TreeFiler {
    /// Refile the entries of a rough grouping.
    pub async fn file(&self, groups: &[Vec<Arc<Entry>>], above: &[String]) -> Result<Filed> {
        let entries = groups.concat();
        let Some(question) = self.best_question(&entries, groups.len()).await? else {
            return self.filer.file(groups, above).await;
        };
        let values = question.having.len();
        let filed: Vec<Option<usize>> = if values <= LARGEST_MENU {
            (0..values).map(Some).collect() // They can serve as categories as they are.
        } else {
            let stand_ins: Vec<Arc<Entry>> =
                question.having.iter().map(|(value, having)| stand_in(value, having)).collect();
            let ways = groups.len();
            let rough: Vec<Vec<Arc<Entry>>> =
                (0..ways).map(|n| stand_ins.iter().skip(n).step_by(ways).cloned().collect()).collect();
            let filed = self.filer.file(&rough, above).await?;
            question.having.keys().map(|value| filed[value.as_str()]).collect()
        };
        let mut places: Filed = entries.iter().map(|entry| (entry.id.clone(), None)).collect();
        for (having, place) in question.having.values().zip(filed) {
            places.extend(having.iter().map(|entry| (entry.id.clone(), place)));
        }
        Ok(places)
    }

    /// Where a person who reads only the titles would look for each entry.
    pub async fn follow(&self, titles: &[String], entries: &[Arc<Entry>], above: &[String]) -> Result<Filed> {
        self.filer.follow(titles, entries, above).await
    }

    async fn best_question(&self, entries: &[Arc<Entry>], ways: usize) -> Result<Option<Question>> {
        let mut best: Option<Question> = None;
        for level in 0..self.described.levels.len() {
            if let Some(question) = self.weigh(entries, level, ways).await? {
                if best.as_ref().is_none_or(|best| question.cost < best.cost) {
                    best = Some(question);
                }
            }
        }
        Ok(best)
    }

    async fn weigh(&self, entries: &[Arc<Entry>], level: usize, ways: usize) -> Result<Option<Question>> {
        let mut having: BTreeMap<String, Vec<Arc<Entry>>> = BTreeMap::new();
        for entry in entries {
            let value = &self.described.about(&entry.id).levels[level];
            if !value.is_empty() {
                having.entry(value.clone()).or_default().push(entry.clone());
            }
        }
        if having.len() < 2 {
            return Ok(None);
        }
        let desk = &self.filer.write.desk;
        let grouped = if having.len() <= LARGEST_MENU {
            (0..having.len()).collect()
        } else {
            let values: Vec<&String> = having.keys().collect();
            split(&self.embedder.vectors(desk, &values).await?, ways, SLACK)
        };
        let of_value = having.values().zip(&grouped);
        let groups: Vec<usize> = of_value.flat_map(|(entries, &group)| vec![group; entries.len()]).collect();
        let (groups, used) = renumbered(&groups);
        let sizes: Vec<usize> = rows_of(&groups, used.len()).iter().map(Vec::len).collect();
        // A level with too few usable answers cannot fill a menu.
        if sizes.iter().filter(|&&size| size >= MIN_CATEGORY_SIZE).count() < MIN_CATEGORY_SIZE {
            return Ok(None);
        }
        let texts: Vec<String> = having.values().flatten().map(|entry| entry.name_and_text()).collect();
        let vectors = self.embedder.vectors(desk, &texts).await?;
        let cost = self.sizer.expected(&sizes, confusion(&vectors, &groups, used.len()));
        Ok(Some(Question { cost, having }))
    }
}

/// How often a thing is closer to another group's middle than to its own. A stand-in for misses.
fn confusion(vectors: &Matrix, groups: &[usize], count: usize) -> f64 {
    let mut sums = Matrix::new(vectors.width(), vec![0.0; count * vectors.width()]);
    for (vector, &group) in vectors.rows().zip(groups) {
        sums.row_mut(group).iter_mut().zip(vector).for_each(|(sum, value)| *sum += value);
    }
    let mut centers = sums.clone();
    (0..count).for_each(|group| unit(centers.row_mut(group)));
    let mut scores = vectors.closeness(&centers);
    let mut wrong = 0;
    for (row, (vector, &group)) in vectors.rows().zip(groups).enumerate() {
        // A thing must not vouch for its own group, or groups of one would look perfect.
        let mut own: Vec<f32> = sums.row(group).iter().zip(vector).map(|(sum, value)| sum - value).collect();
        unit(&mut own);
        scores.row_mut(row)[group] = dot(vector, &own);
        wrong += usize::from(largest(scores.row(row)) != group);
    }
    wrong as f64 / vectors.len() as f64
}

/// A descriptor dressed as an entry, so that it can be filed like one.
fn stand_in(value: &str, entries: &[Arc<Entry>]) -> Arc<Entry> {
    let names: Vec<&str> = entries.iter().take(4).map(|entry| entry.name.as_str()).collect();
    let many = if entries.len() > 1 { "s" } else { "" };
    let size = format!("{} thing{many}, such as {}", entries.len(), names.join(", "));
    Arc::new(Entry {
        id: value.into(),
        name: value.into(),
        text: size.clone(),
        item_ids: vec![value.into()],
        hint: size,
        of_type: String::new(),
        detail: String::new(),
        short: String::new(),
        category: String::new(),
    })
}
