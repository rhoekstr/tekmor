//! Open a menu at the best place for a person: likely items, and the branches most likely to hold the
//! rest.

use std::collections::{BTreeSet, HashMap};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::desk::{Desk, Scored};
use crate::effort::{EffortModel, MenuSizer};
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::likes::strengths;
use crate::memory::Memory;
use crate::menu::{Category, Choice, ROOT};
use crate::state::Tools;
use crate::tuning::Tuning;
use crate::vectors::{largest, ranked, Matrix};
use crate::wordsearch::WordIndex;

/// The share of earlier visits that makes up for words nothing here shares.
const SURE: f64 = 0.5;
/// After this many moves, a person has given up.
const MOVES: usize = 15;

/// Fills a start screen one line at a time, each with the option that saves the most effort.
pub struct Placer {
    tools: Tools,
    tuning: Tuning,
    memory: Arc<Memory>,
    top: Arc<Category>,
    entries: Vec<Arc<Entry>>,
    vectors: Matrix,
    words: WordIndex,
    row_of_item: HashMap<Id, usize>,
    branches: Vec<Arc<Category>>,
    inside: Inside,
    /// A line must help this often to be worth reading.
    least: f64,
    /// How much of the effort of a fruitless visit is saved when the item is in this branch.
    worth: Vec<f64>,
}

impl Placer {
    /// `nearby` holds more words for each entry, `memory` knows what others opened, and `tuning` says
    /// what each of these counts for.
    pub async fn new(
        desk: &Desk,
        tools: Tools,
        top: Arc<Category>,
        effort: EffortModel,
        nearby: &IndexMap<Id, Vec<String>>,
        memory: Arc<Memory>,
        tuning: Tuning,
    ) -> Result<Self> {
        let entries = top.distinct();
        let embedded: Vec<String> = entries.iter().map(|entry| entry.embedded()).collect();
        let vectors = tools.embedder.vectors(desk, &embedded).await?;
        let more = |entry: &Entry| nearby.get(&entry.id).map_or_else(String::new, |more| more.join("; "));
        let texts = entries.iter().zip(embedded).map(|(entry, text)| format!("{text}. {}", more(entry)));
        let words = WordIndex::new(&tools.language.counted(desk, &texts.collect::<Vec<_>>()).await?);

        let row: HashMap<&Id, usize> = entries.iter().enumerate().map(|(n, e)| (&e.id, n)).collect();
        let row_of_item = top.by_item().iter().map(|(id, entry)| (id.clone(), row[&entry.id])).collect();
        let branches = shown_alone(&top);
        let below = |branch: &Arc<Category>| branch.entries().iter().map(|e| row[&e.id]).collect();
        let inside = Inside::new(branches.iter().map(below));

        // The rate was chosen for the start screen with one opening lost for each miss.
        let sizer = MenuSizer::with(effort, tuning.things, 1.0);
        // A line that helps saves going through the whole menu.
        let least = effort.read_cost / sizer.cost(entries.len()).max(1.0);
        let lost = effort.giving_up(MOVES);
        let worth = branches.iter().enumerate().map(|(n, branch)| {
            let saved = (1.0 - sizer.cost(inside.rows(n).len()) / lost).max(0.0);
            saved * (1.0 - tuning.things).powi(branch.depth() as i32)
        });
        let worth = worth.collect();
        Ok(Self {
            tools,
            tuning,
            memory,
            top,
            entries,
            vectors,
            words,
            row_of_item,
            branches,
            inside,
            least,
            worth,
        })
    }

    pub fn size(&self) -> usize {
        self.entries.len()
    }

    /// How likely each entry is to be the one wanted. The first text counts most.
    ///
    /// `likes` are a recommender's scores. With no text they decide alone, and with neither, all are
    /// equally likely.
    pub async fn chances(&self, desk: &Desk, texts: &[String], likes: &Scored) -> Result<Vec<f64>> {
        if self.entries.is_empty() {
            return Ok(Vec::new());
        }
        let mut liked = strengths(likes, &self.row_of_item, self.size());
        liked.iter_mut().for_each(|liked| *liked *= self.tuning.likes);
        let anyway = shared_out(&liked);
        if texts.is_empty() {
            return Ok(anyway);
        }
        let (mut pull, sure) = self.pull(desk, texts).await?;
        pull.iter_mut().zip(&liked).for_each(|(pull, liked)| *pull += liked);
        let mut chances = shared_out(&pull);
        if !sure {
            // When it could be anything, the main headings are worth more than the least bad matches.
            let doubt = self.tuning.doubt;
            for (chance, anyway) in chances.iter_mut().zip(anyway) {
                *chance = (1.0 - doubt) * *chance + doubt * anyway;
            }
        }
        Ok(chances)
    }

    /// These entries, the likeliest first. They stay as they are when nothing tells them apart.
    ///
    /// Only how they compare with each other counts, so a recommender may score these alone.
    pub async fn ordered(
        &self,
        desk: &Desk,
        entries: Vec<Arc<Entry>>,
        texts: &[String],
        likes: &Scored,
    ) -> Result<Vec<Arc<Entry>>> {
        let mut place = HashMap::new();
        for (n, entry) in entries.iter().enumerate() {
            place.extend([&entry.id].into_iter().chain(&entry.item_ids).map(|id| (id.clone(), n)));
        }
        let mut pull = strengths(likes, &place, entries.len());
        pull.iter_mut().for_each(|pull| *pull *= self.tuning.likes);
        if !texts.is_empty() {
            let (all, _) = self.pull(desk, texts).await?;
            for (pull, entry) in pull.iter_mut().zip(&entries) {
                *pull += all[self.row_of_item[&entry.id]];
            }
        }
        Ok(ranked(&pull).into_iter().map(|n| entries[n].clone()).collect())
    }

    /// How strongly these texts point to each entry, and whether they really match any.
    async fn pull(&self, desk: &Desk, texts: &[String]) -> Result<(Vec<f64>, bool)> {
        let Tools { embedder, language, .. } = &self.tools;
        self.memory.catch_up(desk, embedder).await?;
        let vectors = embedder.vectors(desk, texts).await?;
        let counted = language.counted(desk, texts).await?;
        // An embedder that goes by words alone adds nothing to the search by words.
        let meaning = if embedder.knows_meaning() { self.tuning.meaning } else { 0.0 };
        let weights: Vec<f64> = (0..texts.len()).map(|n| self.tuning.fade.powi(n as i32)).collect();
        let total: f64 = weights.iter().sum();
        let (mut pull, mut learned) = (vec![0.0; self.size()], vec![0.0; self.size()]);
        let mut matched = false;
        for ((vector, counted), weight) in vectors.rows().zip(&counted).zip(weights) {
            let share = weight / total;
            let shared = self.words.scores(counted);
            let best = shared.iter().copied().fold(0.0, f64::max);
            matched |= best > 0.0 && share > 0.0;
            let scale = if best > 0.0 { best } else { 1.0 };
            let close = self.vectors.times(vector);
            let opened = self.memory.shares(vector, &self.row_of_item, self.size(), &self.tuning);
            for row in 0..self.size() {
                learned[row] += share * opened[row];
                pull[row] +=
                    share * (meaning * f64::from(close[row]) + self.tuning.words * (shared[row] / scale));
            }
        }
        pull.iter_mut().zip(&learned).for_each(|(pull, learned)| *pull += self.tuning.visits * learned);
        Ok((pull, matched || learned.iter().any(|&learned| learned >= SURE)))
    }

    /// Whether a recommender had something to say about anything here.
    pub fn likes_any(&self, likes: &Scored) -> bool {
        strengths(likes, &self.row_of_item, self.size()).iter().any(|&liked| liked > 0.0)
    }

    /// Whether anything here shares a word with one of these texts, or others found something with it.
    pub async fn knows(&self, desk: &Desk, texts: &[String]) -> Result<bool> {
        for text in self.tools.language.counted(desk, texts).await? {
            if self.words.scores(&text).iter().any(|&score| score > 0.0) {
                return Ok(true);
            }
        }
        self.memory.catch_up(desk, &self.tools.embedder).await?;
        let vectors = self.tools.embedder.vectors(desk, texts).await?;
        let opened = |vector| self.memory.shares(vector, &self.row_of_item, self.size(), &self.tuning);
        let known = vectors.rows().any(|vector| opened(vector).iter().any(|&share| share >= SURE));
        Ok(known)
    }

    /// Whether each entry sits below any of these branches.
    pub fn within(&self, branches: &[Id]) -> Vec<bool> {
        let mut found = vec![false; self.size()];
        for (n, branch) in self.branches.iter().enumerate() {
            if branches.contains(&branch.id) {
                self.inside.rows(n).iter().for_each(|&row| found[row] = true);
            }
        }
        found
    }

    /// The likeliest entries with their chances, best first.
    pub fn closest(&self, chances: &[f64], limit: usize) -> Vec<(Arc<Entry>, f64)> {
        let best = ranked(chances).into_iter().take(limit);
        best.map(|row| (self.entries[row].clone(), chances[row])).collect()
    }

    /// The branches that save the most effort when entries are wanted this often, each chosen for what
    /// those before it do not hold.
    pub fn branches(&self, chances: &[f64], count: usize) -> Vec<Arc<Category>> {
        let (mut unmet, mut worth, mut picked) = (chances.to_vec(), self.worth.clone(), Vec::new());
        while picked.len() < count.min(worth.len()) {
            let gains = self.gains(&worth, &unmet);
            let best = largest(&gains);
            if gains[best] <= 0.0 {
                break;
            }
            picked.push(self.pick(best, &mut worth, &mut unmet));
        }
        picked
    }

    /// The start screen that saves the most effort when entries are wanted this often.
    ///
    /// It is short when a few lines are likely to be enough, and longer when much is possible. Its last
    /// option is always the whole menu.
    pub fn screen(&self, chances: &[f64]) -> Category {
        let (mut unmet, mut worth) = (chances.to_vec(), self.worth.clone());
        let (mut items, mut branches): (Vec<Choice>, Vec<Choice>) = (Vec::new(), Vec::new());
        let lines = if unmet.is_empty() { 0 } else { self.tuning.longest - 1 };
        for _ in 0..lines {
            let item = largest(&unmet);
            let gains = self.gains(&worth, &unmet);
            let branch = largest(&gains);
            let gain = gains.get(branch).copied().unwrap_or(0.0);
            if unmet[item].max(gain) < self.least && items.len() + branches.len() >= self.tuning.shortest {
                break;
            }
            if gain > unmet[item] {
                branches.push(self.pick(branch, &mut worth, &mut unmet).into());
            } else if unmet[item] > 0.0 {
                items.push(self.entries[item].clone().into());
                unmet[item] = 0.0;
            } else {
                break;
            }
        }
        let everything = &self.tools.language.everything;
        let whole = Category::new(self.top.id.clone(), everything, self.top.options.clone());
        items.extend(branches);
        items.push(whole.into());
        Category::new(format!("{ROOT}start"), "Start", items)
    }

    fn gains(&self, worth: &[f64], unmet: &[f64]) -> Vec<f64> {
        let held = |n: usize| self.inside.rows(n).iter().map(|&row| unmet[row]).sum::<f64>();
        worth.iter().enumerate().map(|(n, &worth)| if worth > 0.0 { worth * held(n) } else { 0.0 }).collect()
    }

    /// Takes a branch. People do not always choose the right one, so part of the chance stays unmet.
    fn pick(&self, branch: usize, worth: &mut [f64], unmet: &mut [f64]) -> Arc<Category> {
        worth[branch] = 0.0;
        self.inside.rows(branch).iter().for_each(|&row| unmet[row] *= 1.0 - self.worth[branch]);
        self.branches[branch].clone()
    }
}

/// Which entries are below each branch. A full table would be nearly all zeros, and very large.
struct Inside {
    ends: Vec<usize>,
    rows: Vec<usize>,
}

impl Inside {
    fn new(found: impl Iterator<Item = BTreeSet<usize>>) -> Self {
        let mut made = Self { ends: vec![0], rows: Vec::new() };
        for rows in found {
            made.rows.extend(rows);
            made.ends.push(made.rows.len());
        }
        made
    }

    fn rows(&self, branch: usize) -> &[usize] {
        &self.rows[self.ends[branch]..self.ends[branch + 1]]
    }
}

/// Chances that add up to one. An entry pulled one further is 2.7 times as likely.
fn shared_out(pull: &[f64]) -> Vec<f64> {
    let most = pull.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let odds: Vec<f64> = pull.iter().map(|pull| (pull - most).exp()).collect();
    let total: f64 = odds.iter().sum();
    odds.into_iter().map(|odds| odds / total).collect()
}

/// Every heading that makes sense alone, each with the one above it, as it may need its path.
fn shown_alone(top: &Category) -> Vec<Arc<Category>> {
    fn walk(category: &Category, above: &str, first: bool, found: &mut Vec<Arc<Category>>) {
        for option in category.headings() {
            if !option.step {
                found.push(Arc::new(option.shown_under(above)));
            }
            // A stretch of the alphabet says nothing, but the branch it belongs to does.
            let title = if option.step && !first { above } else { &option.title };
            walk(option, title, false, found);
        }
    }
    let mut found = Vec::new();
    walk(top, "", true, &mut found);
    found
}
