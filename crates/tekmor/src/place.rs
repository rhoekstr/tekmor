//! Open a menu at the best place for a person: likely items, and the branches most likely to hold the
//! rest.

use std::collections::{BTreeSet, HashMap};
use std::sync::{Arc, OnceLock};

use indexmap::IndexMap;

use crate::desk::{Desk, Scored};
use crate::effort::{EffortModel, MenuSizer};
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::likes::strengths;
use crate::memory::Memory;
use crate::menu::{Category, Choice, ROOT};
use crate::spelling::respelled;
use crate::starts::{without_last_word, Begun, Starts};
use crate::state::Tools;
use crate::text::{folded, is_blank, trimmed};
use crate::tuning::Tuning;
use crate::vectors::{largest, ranked, toward, Matrix};
use crate::wordsearch::{plain_words, summed, Counted, WordIndex};

/// The share of earlier visits that makes up for words nothing here shares.
const SURE: f64 = 0.5;
/// After this many moves, a person has given up.
const MOVES: usize = 15;
/// At most this many words of one text are taken for misspelled, so that a long one stays quick.
const MISSPELLED: usize = 10;
/// How far the meaning moves from what was typed to what was most likely meant.
const RESPELLED: f64 = 0.6;

/// What someone typed, or what is known about them, the most important first.
#[derive(Clone, Copy)]
pub struct Asked<'a> {
    pub texts: &'a [String],
    /// Whether the first is still being typed, so that its last word may be half a word.
    pub typing: bool,
}

impl<'a> Asked<'a> {
    pub fn of(texts: &'a [String]) -> Self {
        Self { texts, typing: false }
    }
}

/// How likely each entry is to be the one wanted.
#[derive(Default)]
pub struct Weighed {
    pub chances: Vec<f64>,
    /// Whether each shares a word with what was typed, or others opened it after typing the like.
    found: Vec<bool>,
    /// Each word typed that nothing here has, with the one that took its place.
    pub corrected: Vec<(String, String)>,
}

impl Weighed {
    pub fn finds_any(&self) -> bool {
        self.found.contains(&true)
    }
}

/// How strongly some texts point to each entry.
struct Pull {
    pull: Vec<f64>,
    /// Whether they really match any.
    sure: bool,
    found: Vec<bool>,
    corrected: Vec<(String, String)>,
}

/// Fills a start screen one line at a time, each with the option that saves the most effort.
pub struct Placer {
    tools: Tools,
    tuning: Tuning,
    memory: Arc<Memory>,
    top: Arc<Category>,
    entries: Vec<Arc<Entry>>,
    vectors: Matrix,
    words: WordIndex,
    /// Everything that finds each entry by its words.
    texts: Vec<String>,
    /// Every whole word in those. Made when half a word or a misspelled one first needs it.
    starts: OnceLock<Starts>,
    /// The name and the label of each entry, to know a whole one when somebody types it.
    names: Vec<[String; 2]>,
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
        let texts: Vec<String> = texts.collect();
        let words = WordIndex::new(&tools.language.counted(desk, &texts).await?);

        let names = entries.iter().map(|entry| [folded(&entry.name), folded(&entry.label())]).collect();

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
            texts,
            starts: OnceLock::new(),
            names,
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
    pub async fn weighed(&self, desk: &Desk, asked: Asked<'_>, likes: &Scored) -> Result<Weighed> {
        if self.entries.is_empty() {
            return Ok(Weighed::default());
        }
        let mut liked = strengths(likes, &self.row_of_item, self.size());
        liked.iter_mut().for_each(|liked| *liked *= self.tuning.likes);
        let anyway = shared_out(&liked);
        if asked.texts.is_empty() {
            return Ok(Weighed { chances: anyway, found: vec![false; self.size()], corrected: Vec::new() });
        }
        let Pull { mut pull, sure, found, corrected } = self.pull(desk, asked).await?;
        pull.iter_mut().zip(&liked).for_each(|(pull, liked)| *pull += liked);
        let mut chances = shared_out(&pull);
        if !sure {
            // When it could be anything, the main headings are worth more than the least bad matches.
            let doubt = self.tuning.doubt;
            for (chance, anyway) in chances.iter_mut().zip(anyway) {
                *chance = (1.0 - doubt) * *chance + doubt * anyway;
            }
        }
        Ok(Weighed { chances, found, corrected })
    }

    /// The same for texts that are complete, and only the chances.
    pub async fn chances(&self, desk: &Desk, texts: &[String], likes: &Scored) -> Result<Vec<f64>> {
        Ok(self.weighed(desk, Asked::of(texts), likes).await?.chances)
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
            let all = self.pull(desk, Asked::of(texts)).await?.pull;
            for (pull, entry) in pull.iter_mut().zip(&entries) {
                *pull += all[self.row_of_item[&entry.id]];
            }
        }
        Ok(ranked(&pull).into_iter().map(|n| entries[n].clone()).collect())
    }

    async fn pull(&self, desk: &Desk, asked: Asked<'_>) -> Result<Pull> {
        let Tools { embedder, language, .. } = &self.tools;
        self.memory.catch_up(desk, embedder).await?;
        let counted = language.counted(desk, asked.texts).await?;
        let begun = match asked.texts.first() {
            Some(text) if asked.typing => Some(self.starts(desk).await?.begun(text)),
            _ => None,
        };
        // The last word while it is being typed, in the form in which words are compared.
        let typed = begun.as_ref().and_then(|begun| begun.last.as_deref());
        let last = language.counted(desk, typed.as_slice()).await?.pop();
        // Another form of a word here is complete too, such as "drops" for "drop".
        let is_half = begun.as_ref().is_some_and(|begun| begun.is_half)
            && !last.as_ref().is_some_and(|last| self.words.knows(last));
        // Half a word has no meaning yet, so what goes before it has to do.
        let mut whole = asked.texts.to_vec();
        let mut silent = false;
        if is_half {
            whole[0] = without_last_word(&whole[0]).to_owned();
            silent = is_blank(&whole[0]);
        }
        let (corrected, meant) = self.corrected(desk, &asked.texts[0], &counted[0], typed, is_half).await?;
        let mut vectors = embedder.vectors(desk, &whole[usize::from(silent)..]).await?;
        if !corrected.is_empty() {
            // A misspelled word has hardly any meaning. But the correction may be wrong, so both count.
            let right = embedder.vectors(desk, &[respelled(&whole[0], &corrected)]).await?;
            toward(vectors.row_mut(0), right.row(0), RESPELLED * self.tuning.spelling);
        }
        let mut vectors = vectors.rows();
        // An embedder that goes by words alone adds nothing to the search by words.
        let meaning = if embedder.knows_meaning() { self.tuning.meaning } else { 0.0 };
        let weights: Vec<f64> = (0..whole.len()).map(|n| self.tuning.fade.powi(n as i32)).collect();
        let total: f64 = weights.iter().sum();
        let (mut pull, mut learned) = (vec![0.0; self.size()], vec![0.0; self.size()]);
        let (mut found, mut matched) = (vec![false; self.size()], false);
        let mut lifts = self.lifts(&asked.texts[0], begun.as_ref());
        if !corrected.is_empty() {
            let right = respelled(&asked.texts[0], &corrected);
            let begun = if asked.typing { Some(self.starts(desk).await?.begun(&right)) } else { None };
            let named = self.lifts(&right, begun.as_ref());
            lifts
                .iter_mut()
                .zip(named)
                .for_each(|(lift, named)| *lift = lift.max(self.tuning.spelling * named));
        }
        for (n, (counted, weight)) in counted.iter().zip(weights).enumerate() {
            let share = weight / total;
            let mut shared = self.words.scores(counted);
            if n == 0 {
                let meant = self.words.scores(&meant);
                let weight = self.tuning.spelling;
                shared.iter_mut().zip(meant).for_each(|(shared, meant)| *shared += weight * meant);
            }
            shared = scaled(shared);
            if n == 0 {
                // A whole word is found as in any search, and adding to that would only blur it.
                if let Some(begun) = begun.as_ref().filter(|_| is_half) {
                    shared.iter_mut().zip(&begun.words).for_each(|(shared, begun)| *shared += begun);
                    shared = scaled(shared);
                }
                shared.iter_mut().zip(&lifts).for_each(|(shared, lift)| *shared += lift);
            }
            matched |= share > 0.0 && shared.iter().any(|&shared| shared > 0.0);
            let vector = if silent && n == 0 { None } else { vectors.next() };
            let close = vector.map(|vector| self.vectors.times(vector));
            let opened = vector.map(|v| self.memory.shares(v, &self.row_of_item, self.size(), &self.tuning));
            for row in 0..self.size() {
                let (close, opened) =
                    (close.as_ref().map_or(0.0, |c| c[row]), opened.as_ref().map_or(0.0, |o| o[row]));
                found[row] |= shared[row] > 0.0 || opened >= SURE;
                learned[row] += share * opened;
                pull[row] += share * (meaning * f64::from(close) + self.tuning.words * shared[row]);
            }
        }
        pull.iter_mut().zip(&learned).for_each(|(pull, learned)| *pull += self.tuning.visits * learned);
        let sure = matched || learned.iter().any(|&learned| learned >= SURE);
        Ok(Pull { pull, sure, found, corrected })
    }

    /// What each entry gets when this is its name, or the start of it, which most likely means that it is
    /// the one wanted. So that counts for more than the same word elsewhere.
    fn lifts(&self, text: &str, begun: Option<&Begun>) -> Vec<f64> {
        let typed = folded(trimmed(text));
        let lift = |(row, names): (usize, &[String; 2])| {
            let is_whole = !typed.is_empty() && names.contains(&typed);
            let named = if is_whole { 1.0 } else { begun.map_or(0.0, |begun| begun.names[row]) };
            if named > 0.0 {
                1.0 + named
            } else {
                0.0
            }
        };
        self.names.iter().enumerate().map(lift).collect()
    }

    async fn starts(&self, desk: &Desk) -> Result<&Starts> {
        if let Some(made) = self.starts.get() {
            return Ok(made);
        }
        let entries = self.entries.iter().zip(&self.texts).map(|(entry, text)| (&**entry, &**text));
        let made = Starts::new(desk, &self.tools.language, entries.collect()).await?;
        Ok(self.starts.get_or_init(|| made))
    }

    /// Each word of this text that nothing here has, with the one that was most likely meant, and all of
    /// those as a search compares them. `last` is the one that is still being typed, and when it
    /// `is_half` of a word here, it is no mistake.
    async fn corrected(
        &self,
        desk: &Desk,
        text: &str,
        counted: &Counted,
        last: Option<&str>,
        is_half: bool,
    ) -> Result<(Vec<(String, String)>, Counted)> {
        let (mut pairs, mut found) = (Vec::new(), Vec::new());
        if self.tuning.spelling == 0.0 || counted.keys().all(|word| self.words.has(word)) {
            return Ok((pairs, Counted::new()));
        }
        let typed = plain_words(text);
        let compared = self.tools.language.counted(desk, &typed).await?;
        let unknown = typed.into_iter().zip(compared).filter(|(word, compared)| {
            let is_last = last == Some(word);
            !compared.is_empty() && !self.words.knows(compared) && !(is_half && is_last)
        });
        let starts = self.starts(desk).await?;
        for (word, compared) in unknown.take(MISSPELLED) {
            if let Some(meant) = starts.meant(&word, &compared, last == Some(&word)) {
                found.extend(meant.compared.iter().map(|(word, &uses)| (word.clone(), uses)));
                pairs.push((word, meant.text.clone()));
            }
        }
        Ok((pairs, summed(found)))
    }

    /// Whether a recommender had something to say about anything here.
    pub fn likes_any(&self, likes: &Scored) -> bool {
        strengths(likes, &self.row_of_item, self.size()).iter().any(|&liked| liked > 0.0)
    }

    /// Whether anything here shares a word with one of these texts, or others found something with it.
    pub async fn knows(&self, desk: &Desk, texts: &[String]) -> Result<bool> {
        Ok(!self.entries.is_empty() && self.pull(desk, Asked::of(texts)).await?.found.contains(&true))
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

    /// Whether this was found by a word or by earlier visits, and not only because it is close.
    pub fn is_found(&self, entry: &Id, weighed: &Weighed) -> bool {
        self.row_of_item.get(entry).is_some_and(|&row| weighed.found[row])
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

/// The same scores, where the best is one.
fn scaled(mut scores: Vec<f64>) -> Vec<f64> {
    let best = scores.iter().copied().fold(0.0, f64::max);
    if best > 0.0 {
        scores.iter_mut().for_each(|score| *score /= best);
    }
    scores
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
