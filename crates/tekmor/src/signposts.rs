//! Find the headings that lead on from the things on a screen.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::{IndexMap, IndexSet};

use crate::desk::Desk;
use crate::error::Result;
use crate::items::Id;
use crate::language::Language;
use crate::menu::{Category, Choice};
use crate::wordsearch::Counted;

/// The way of the main menu. The others are named by the ID of their branch, which is never empty.
const MAIN: &str = "";

/// How much each entry counts.
pub type Weights = IndexMap<Id, f64>;
/// A heading, and the way of looking it belongs to.
type Heading = (Id, Arc<Category>);

/// One place of an entry: its way, and the headings above it, the closest first.
type Place = (Id, Vec<Arc<Category>>);

/// Finds the headings around some entries, whichever way of looking they belong to.
///
/// A book stands under its topic, under its author, and perhaps under what it is good for. Every heading
/// is weighed by the same rule, so none of these ways gets a place of its own.
#[derive(Default)]
pub struct Signposts {
    /// How many people look in each branch that is another way in, next to those who use the main menu.
    shares: HashMap<Id, f64>,
    /// For each entry, the places it stands in.
    above: HashMap<Id, Vec<Place>>,
    size: HashMap<Id, usize>,
    /// The words of every heading in another way than the main menu.
    words: HashMap<Id, Vec<Arc<Counted>>>,
}

impl Signposts {
    pub async fn new(
        desk: &Desk,
        language: &Language,
        top: &Category,
        shares: HashMap<Id, f64>,
    ) -> Result<Self> {
        let mut made = Self { shares, ..Self::default() };
        let mut titles: Vec<(Id, String)> = Vec::new();
        for option in top.headings() {
            let other = made.shares.contains_key(&option.id);
            let (way, start) =
                if other { (option.id.clone(), option.title.as_str()) } else { (MAIN.into(), "") };
            made.walk(option, &way, &mut Vec::new(), start, &mut titles);
        }
        let texts: Vec<&str> = titles.iter().map(|(_, title)| title.as_str()).collect();
        for ((way, _), words) in titles.iter().zip(language.counted(desk, &texts).await?) {
            made.words.entry(way.clone()).or_default().push(words);
        }
        Ok(made)
    }

    fn walk(
        &mut self,
        category: &Category,
        way: &Id,
        path: &mut Vec<Arc<Category>>,
        start: &str,
        titles: &mut Vec<(Id, String)>,
    ) {
        if !category.step {
            let under = path.last().map_or(start, |above| &above.title);
            let shown = Arc::new(category.shown_under(under));
            path.push(shown);
            self.size.insert(category.id.clone(), category.by_id().len());
            if **way != *MAIN {
                titles.push((way.clone(), category.title.clone()));
            }
        }
        for option in &category.options {
            match option {
                Choice::Category(inside) => self.walk(inside, way, path, start, titles),
                Choice::Entry(entry) if !path.is_empty() => {
                    let up = path.iter().rev().cloned().collect();
                    self.above.entry(entry.id.clone()).or_default().push((way.clone(), up));
                }
                Choice::Entry(_) => {}
            }
        }
        if !category.step {
            path.pop();
        }
    }

    /// The best `count` headings for entries that matter this much, likeliest first.
    ///
    /// Each heading is chosen for what the ones before it do not hold yet. `shown` are the results on
    /// the screen, with what they still count for. Someone who is looking at one may want more like it,
    /// and what "like it" means differs by the way they look. So a result stays open in every other way
    /// when a heading has followed it in one. `typed` are the words that were typed. When those name a
    /// heading of some way, such as an author, this person looks that way.
    pub fn around(
        &self,
        weights: &Weights,
        count: usize,
        above: usize,
        shown: &Weights,
        typed: &Counted,
    ) -> Vec<Arc<Category>> {
        let mut left = weights.clone();
        left.retain(|id, _| !shown.contains_key(id));
        let mut headings: IndexMap<Id, Heading> = IndexMap::new();
        let mut holds: HashMap<Id, IndexSet<Id>> = HashMap::new();
        for entry in left.keys().chain(shown.keys()) {
            for (way, path) in self.above.get(entry).into_iter().flatten() {
                for heading in path.iter().take(above) {
                    headings.insert(heading.id.clone(), (way.clone(), heading.clone()));
                    holds.entry(heading.id.clone()).or_default().insert(entry.clone());
                }
            }
        }
        let ways: HashSet<&Id> = headings.values().map(|(way, _)| way).collect();
        let share: HashMap<Id, f64> =
            ways.iter().map(|way| ((*way).clone(), self.share(way, typed))).collect();
        let mut open: HashMap<Id, Weights> =
            ways.into_iter().map(|way| (way.clone(), shown.clone())).collect();

        let mut picked = Vec::new();
        while picked.len() < count {
            // Headings with more to read must hold more of what is wanted.
            let worth = |(id, (way, _)): (&Id, &Heading)| {
                let value = |id: &Id| {
                    left.get(id).copied().unwrap_or(0.0) + open[way].get(id).copied().unwrap_or(0.0)
                };
                let votes: f64 = holds[id].iter().map(value).sum();
                (share[way] * votes / (2.0 + self.size[id] as f64).log2(), id.clone())
            };
            let best =
                headings.iter().map(worth).max_by(|a, b| a.0.total_cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
            let Some((_, best)) = best else { break };
            let (way, heading) = headings.swap_remove(&best).expect("it was just found there");
            for entry in &holds[&best] {
                left.insert(entry.clone(), 0.0);
                open.get_mut(&way).expect("every way is open").insert(entry.clone(), 0.0);
            }
            picked.push(heading);
        }
        picked
    }

    /// How likely someone is to look this way, next to the main menu.
    fn share(&self, way: &Id, typed: &Counted) -> f64 {
        let titles = self.words.get(way).into_iter().flatten();
        let named = titles.map(|title| typed.keys().filter(|word| title.contains_key(*word)).count()).max();
        let named = named.unwrap_or(0) as f64 / typed.len().max(1) as f64;
        self.shares.get(way).copied().unwrap_or(1.0).max(named)
    }
}
