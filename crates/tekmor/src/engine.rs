//! Everything that can be asked of a menu. What an answer takes is worked out once, when it is first
//! needed.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::{Arc, Mutex, OnceLock};

use indexmap::IndexMap;

use crate::apart::{shown, Shown};
use crate::asking::Model;
use crate::branches::{homes, tidied};
use crate::catalog::grouped;
use crate::desk::{Desk, Scored};
use crate::discover::Discoverer;
use crate::error::{Error, Result};
use crate::health::Health;
use crate::items::{Entry, Id};
use crate::layout::{Arranger, Layout, Screen};
use crate::likes::Likes;
use crate::lookalikes::Neighborhood;
use crate::memory::Memory;
use crate::menu::{Category, Choice};
use crate::place::{Asked, Placer};
use crate::reader::{read, Reading};
use crate::starts::Starts;
use crate::state::{State, Tools};
use crate::text::{is_blank, quoted};
use crate::vectors::{dot, largest, unit, Matrix};
use crate::visible::visible;
use crate::ways::{branch, headings_of};

/// The name and the words of every layer of what is known about someone, the most important first.
pub type Layers = Vec<(String, String)>;

/// How sure a start screen is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Confidence {
    High,
    Medium,
    Low,
}

/// Where to open the menu, and why.
#[derive(Clone, Debug)]
pub struct Start {
    pub menu: Category,
    /// For each option shown, the titles above it in the full menu.
    pub paths: IndexMap<Id, Vec<String>>,
    pub confidence: Confidence,
    pub reason: String,
    /// Whether a language model had a say in it.
    pub guessed: bool,
    /// Things that were not asked for but may serve the same need. Show them under their own heading.
    pub related: Vec<Arc<Entry>>,
}

/// One category as it opens: the best few things, the headings below it, and all the others.
#[derive(Clone, Debug)]
pub struct Opened {
    pub category: Arc<Category>,
    /// What to show first, best first.
    pub items: Vec<Arc<Entry>>,
    /// The categories inside this one, always all of them and in their own order, because people learn
    /// where a heading stands.
    pub headings: Vec<Arc<Category>>,
    /// The things past the limit, for a line such as "25 more".
    pub rest: Vec<Arc<Entry>>,
}

/// A category that holds entries: their middle, and how far out the outer ones sit.
struct Shelf {
    category: Arc<Category>,
    middle: Vec<f32>,
    edge: f32,
}

/// For each other way people look, by its title, the heading of every entry that has one.
type Ways = IndexMap<String, IndexMap<Id, String>>;

/// A menu at one moment, for everyone or for one person.
pub struct Engine {
    pub state: Arc<State>,
    tools: Tools,
    memory: Arc<Memory>,
    /// Whether this is what one person may see, so that branches for other ways are thinned out too.
    partial: bool,
    /// What was worked out for an earlier version of the menu, for the categories that are the same.
    known: Mutex<HashMap<Id, Arc<Shelf>>>,

    item_ids: OnceLock<Arc<Vec<Id>>>,
    shown: OnceLock<Shown>,
    entry_of: OnceLock<IndexMap<Id, Arc<Entry>>>,
    ways: OnceLock<Arc<Ways>>,
    top: OnceLock<Arc<Category>>,
    trails: OnceLock<HashMap<Id, Vec<Arc<Category>>>>,
    placer: OnceLock<Arc<Placer>>,
    starts: OnceLock<Arc<Starts>>,
    arranger: OnceLock<Arc<Arranger>>,
    discoverer: OnceLock<Arc<Discoverer>>,
}

/// What is in `kept`, or what this makes, which is then kept.
macro_rules! once {
    ($kept:expr, $made:expr) => {
        match $kept.get() {
            Some(kept) => Ok(kept.clone()),
            None => {
                let made = Arc::new($made);
                Ok($kept.get_or_init(|| made).clone())
            }
        }
    };
}

impl Engine {
    pub fn new(state: Arc<State>, tools: Tools, memory: Arc<Memory>, earlier: Option<&Self>) -> Self {
        let known = earlier.map_or_else(HashMap::new, |earlier| earlier.known.lock().unwrap().clone());
        Self {
            state,
            tools,
            memory,
            partial: false,
            known: Mutex::new(known),
            item_ids: OnceLock::new(),
            shown: OnceLock::new(),
            entry_of: OnceLock::new(),
            ways: OnceLock::new(),
            top: OnceLock::new(),
            trails: OnceLock::new(),
            placer: OnceLock::new(),
            starts: OnceLock::new(),
            arranger: OnceLock::new(),
            discoverer: OnceLock::new(),
        }
    }

    /// What is left of the menu for someone who may only see these items. What they may not see is in no
    /// result, heading or count. The same engine when nothing is hidden from them.
    pub fn seen_by(self: &Arc<Self>, sees: impl Fn(&Id) -> bool) -> Result<Arc<Self>> {
        let seen: HashSet<&Id> = self.state.items.iter().map(|item| &item.id).filter(|id| sees(id)).collect();
        if seen.len() == self.state.items.len() {
            return Ok(self.clone());
        }
        let state = Arc::new(visible(&self.state, &seen)?);
        let part = Self::new(state, self.tools.clone(), self.memory.clone(), None);
        Ok(Arc::new(Self { partial: true, ..part }))
    }

    // What can be asked

    /// The whole menu. Branches for the other ways people look, such as "Authors", come last.
    pub async fn top(&self, desk: &Desk) -> Result<Arc<Category>> {
        let Some(top) = self.top.get() else {
            let ways = self.ways(desk).await?;
            let main = &self.shown().top;
            let made = self.state.ways.iter().filter_map(|way| branch(way, &ways[&way.title], main));
            // With one line left a way sorts nothing, and what it holds is in the main menu too.
            let thin = |way: Category| Some(tidied(&way)).filter(|way| way.options.len() > 1);
            let branches: Vec<Category> =
                if self.partial { made.filter_map(thin).collect() } else { made.collect() };
            let options = main.options.iter().cloned().chain(branches.into_iter().map(Choice::from));
            let top = Arc::new(main.with(options.collect()));
            return Ok(self.top.get_or_init(|| top).clone());
        };
        Ok(top.clone())
    }

    /// Where to open the menu for this person: likely items first, then the best branches.
    ///
    /// The language model is only asked when `ask_model` is on. When it fails or takes too long,
    /// closeness alone decides.
    pub async fn place(&self, desk: &Desk, layers: Layers, ask_model: bool, likes: Likes) -> Result<Start> {
        let layers = useful(layers);
        let texts = texts_of(&layers);
        let liked = likes.at(desk, &texts, Vec::new(), self.item_ids()).await?;
        let (top, placer) = (self.top(desk).await?, self.placer(desk).await?);
        let mut chances = placer.chances(desk, &texts, &liked).await?;
        let mut reading = None;
        if ask_model && self.tools.has_model && !layers.is_empty() && placer.size() > 0 {
            let language = self.tools.language.clone();
            let model = Model { desk: desk.clone(), language, planner: false };
            reading = read(&model, &top, &layers).await.ok().filter(|reading| !reading.guesses.is_empty());
        }
        if let Some(reading) = &reading {
            let trust = self.state.tuning.trust;
            let guessed = self.guessed(desk, reading, &liked).await?;
            for (chance, guessed) in chances.iter_mut().zip(guessed) {
                *chance = trust * guessed + (1.0 - trust) * *chance;
            }
        }
        // The chance held by the five likeliest things tracked success on tuning contexts.
        let held: f64 = placer.closest(&chances, 5).iter().map(|(_, chance)| chance).sum();
        let confidence = match held {
            0.5.. => Confidence::High,
            0.25.. => Confidence::Medium,
            _ => Confidence::Low,
        };
        let menu = placer.screen(&chances);
        let above = titles_above(&top);
        let path =
            |option: &Choice| (option.id().clone(), above.get(option.id()).cloned().unwrap_or_default());
        let (mut reason, mut related) = (String::new(), Vec::new());
        if let Some(first) = texts.first() {
            reason = reading.as_ref().map_or_else(String::new, |reading| reading.reason.clone());
            if reason.is_empty() {
                reason = self.tools.language.closest.replacen("{}", first, 1);
            }
            if placer.knows(desk, &texts[..1]).await? {
                let shown = menu.options.iter().map(|option| option.id().clone()).collect();
                related = self.discoverer(desk).await?.related(desk, first, &shown).await?;
            }
        }
        let paths = menu.options.iter().map(path).collect();
        Ok(Start { menu, paths, confidence, reason, guessed: reading.is_some(), related })
    }

    /// Search results with the menus around them, each part as long as `layout` says.
    ///
    /// `layers` hold what someone typed, or what the app knows about them before they type. `also` are
    /// the IDs that a search of the app's own has found already. While they are still `typing`, the last
    /// word of the first layer may be half a word.
    pub async fn screen(
        &self,
        desk: &Desk,
        layers: Layers,
        typing: bool,
        layout: &Layout,
        also: Option<Vec<Id>>,
        likes: Likes,
    ) -> Result<Screen> {
        let texts = texts_of(&useful(layers));
        let liked = likes.at(desk, &texts, Vec::new(), self.item_ids()).await?;
        let starts = if typing { Some(self.starts(desk).await?) } else { None };
        let asked = Asked { texts: &texts, starts: starts.as_deref() };
        self.arranger(desk).await?.arrange(desk, asked, layout, also, &liked).await
    }

    /// What is in one category, the likeliest things first and at most `limit` of them.
    pub async fn open(
        &self,
        desk: &Desk,
        category: &str,
        layers: Layers,
        limit: Option<usize>,
        likes: Likes,
    ) -> Result<Opened> {
        let texts = texts_of(&useful(layers));
        let path = self.trail(desk, category).await?;
        let category = match path.last() {
            Some(last) => last.clone(),
            None => self.top(desk).await?,
        };
        let headings = category.headings().cloned().collect();
        let mut items: Vec<Arc<Entry>> = category.listed().cloned().collect();
        if !items.is_empty() {
            let ids = Arc::new(items.iter().flat_map(|entry| entry.item_ids.clone()).collect());
            let path = path.iter().map(|category| category.id.clone()).collect();
            let liked = likes.at(desk, &texts, path, ids).await?;
            items = self.placer(desk).await?.ordered(desk, items, &texts, &liked).await?;
        }
        let rest = items.split_off(limit.unwrap_or(items.len()).min(items.len()));
        Ok(Opened { category, items, headings, rest })
    }

    /// What to show next to one item: similar ones, and its fellows in every way people look.
    pub async fn beside(&self, desk: &Desk, item: &str, limit: usize) -> Result<Vec<Category>> {
        let entry = self.entry(item)?.id.clone();
        let ways = self.ways(desk).await?;
        Ok(self.discoverer(desk).await?.beside(&entry, &ways, limit))
    }

    /// The entries closest to these words, in meaning and in wording. While someone is still `typing`,
    /// the last may be half a word.
    pub async fn search(
        &self,
        desk: &Desk,
        text: &str,
        typing: bool,
        limit: usize,
        likes: Likes,
    ) -> Result<Vec<Arc<Entry>>> {
        if is_blank(text) {
            return Ok(Vec::new());
        }
        let texts = [text.to_owned()];
        let liked = likes.at(desk, &texts, Vec::new(), self.item_ids()).await?;
        let placer = self.placer(desk).await?;
        let starts = if typing { Some(self.starts(desk).await?) } else { None };
        let asked = Asked { texts: &texts, starts: starts.as_deref() };
        let chances = placer.weighed(desk, asked, &liked).await?.chances;
        Ok(placer.closest(&chances, limit).into_iter().map(|(entry, _)| entry).collect())
    }

    /// The titles above an item.
    pub fn path(&self, item: &str) -> Result<Vec<String>> {
        let entry = self.entry(item)?;
        let home = homes(&self.state.top).swap_remove(&entry.id);
        Ok(home.map(|(_, path)| path).unwrap_or_default())
    }

    /// The categories to go through to get to this one, which is the last. None for the top.
    pub async fn trail(&self, desk: &Desk, category: &str) -> Result<Vec<Arc<Category>>> {
        fn walk(category: &Category, above: &[Arc<Category>], found: &mut HashMap<Id, Vec<Arc<Category>>>) {
            for inside in category.headings() {
                let path = [above, std::slice::from_ref(inside)].concat();
                walk(inside, &path, found);
                found.insert(inside.id.clone(), path);
            }
        }
        let top = self.top(desk).await?;
        let trails = self.trails.get_or_init(|| {
            let mut found = HashMap::from([(top.id.clone(), Vec::new())]);
            walk(&top, &[], &mut found);
            found
        });
        let unknown = || Error::catalog(format!("There is no category {}.", quoted(category)));
        trails.get(category).cloned().ok_or_else(unknown)
    }

    pub async fn health(&self, desk: &Desk) -> Result<Health> {
        let state = &self.state;
        let (mut unclear, mut moved) = (Vec::new(), Vec::new());
        if let Some(described) = &state.described {
            let entries = grouped(&state.items)?;
            let settled: HashSet<&Id> =
                entries.iter().filter(|entry| !entry.category.is_empty()).map(|entry| &entry.id).collect();
            let vague = described.by_id.iter().filter(|(id, about)| about.unclear && !settled.contains(id));
            unclear = vague.map(|(id, _)| id.clone()).collect();
            unclear.sort();
            let near = Neighborhood::new(desk, &self.tools.embedder, &state.top.distinct()).await?;
            moved = near.moved(described);
        }
        Ok(Health::of(state, unclear, moved, self.shown().same.clone()))
    }

    /// Every item in the menu.
    pub fn item_ids(&self) -> Arc<Vec<Id>> {
        let ids = || self.state.top.distinct().iter().flat_map(|entry| entry.item_ids.clone()).collect();
        self.item_ids.get_or_init(|| Arc::new(ids())).clone()
    }

    /// The entry that an item is shown as, which is another one for a variant.
    pub fn entry(&self, item: &str) -> Result<&Arc<Entry>> {
        let unknown = || Error::catalog(format!("There is no item {}.", quoted(item)));
        self.entry_of.get_or_init(|| self.shown().top.by_item()).get(item).ok_or_else(unknown)
    }

    // What the answers take

    fn shown(&self) -> &Shown {
        self.shown.get_or_init(|| shown(&self.state, &self.tools.language))
    }

    async fn ways(&self, desk: &Desk) -> Result<Arc<Ways>> {
        let Tools { embedder, language, .. } = &self.tools;
        once!(self.ways, {
            let mut found = Ways::new();
            for way in self.state.ways.iter() {
                let described = self.state.described.as_deref();
                let values = headings_of(desk, embedder, language, way, &self.state.items, described);
                found.insert(way.title.clone(), values.await?);
            }
            found
        })
    }

    async fn placer(&self, desk: &Desk) -> Result<Arc<Placer>> {
        once!(self.placer, {
            let nearby = self.words_for(desk).await?;
            let (top, state) = (self.top(desk).await?, &self.state);
            let (tools, memory, tuning) = (self.tools.clone(), self.memory.clone(), state.tuning.clone());
            Placer::new(desk, tools, top, state.effort, &nearby, memory, tuning).await?
        })
    }

    async fn starts(&self, desk: &Desk) -> Result<Arc<Starts>> {
        once!(self.starts, {
            let (entries, nearby) = (self.top(desk).await?.distinct(), self.words_for(desk).await?);
            let more = |entry: &Entry| nearby.get(&entry.id).map_or_else(String::new, |more| more.join("; "));
            let texts = entries.iter().map(|entry| (&**entry, format!("{}. {}", entry.text, more(entry))));
            Starts::new(desk, &self.tools.language, texts.collect()).await?
        })
    }

    /// Words that find an entry besides its own text: needs it serves, its value in each way, and its
    /// type.
    async fn words_for(&self, desk: &Desk) -> Result<IndexMap<Id, Vec<String>>> {
        let mut words = self.nearby();
        for values in self.ways(desk).await?.values() {
            for (id, value) in values {
                words.entry(id.clone()).or_default().push(value.clone());
            }
        }
        for entry in self.shown().top.distinct().iter().filter(|entry| !entry.of_type.is_empty()) {
            let words = words.entry(entry.id.clone()).or_default();
            if !words.contains(&entry.of_type) {
                words.push(entry.of_type.clone());
            }
        }
        Ok(words)
    }

    async fn arranger(&self, desk: &Desk) -> Result<Arc<Arranger>> {
        once!(self.arranger, {
            // How many people look each other way, next to those who use the main menu.
            let ways = &self.state.ways;
            let main = (1.0 - ways.iter().map(|way| way.share).sum::<f64>()).max(0.01);
            let shares = ways.iter().map(|way| (way.id().into(), (way.share / main).min(1.0))).collect();
            let (top, placer) = (self.top(desk).await?, self.placer(desk).await?);
            Arranger::new(desk, self.tools.clone(), &top, placer, shares).await?
        })
    }

    async fn discoverer(&self, desk: &Desk) -> Result<Arc<Discoverer>> {
        once!(self.discoverer, {
            let (entries, tuning) = (self.shown().top.distinct(), self.state.tuning.clone());
            Discoverer::new(desk, self.tools.clone(), entries, &self.nearby(), tuning).await?
        })
    }

    fn nearby(&self) -> IndexMap<Id, Vec<String>> {
        let about = self.state.described.iter().flat_map(|described| &described.by_id);
        about.map(|(id, about)| (id.clone(), about.nearby.clone())).collect()
    }

    /// Chances from the model's guesses. Half of each stays in the branches it named.
    async fn guessed(&self, desk: &Desk, reading: &Reading, likes: &Scored) -> Result<Vec<f64>> {
        let placer = self.placer(desk).await?;
        let mut total = vec![0.0; placer.size()];
        for guess in &reading.guesses {
            let chances = placer.chances(desk, std::slice::from_ref(&guess.words), likes).await?;
            let within = placer.within(&guess.branches);
            let share: f64 = chances.iter().zip(&within).filter(|(_, within)| **within).map(|(c, _)| c).sum();
            for ((total, chance), within) in total.iter_mut().zip(chances).zip(within) {
                let inside = if within { chance / share } else { 0.0 };
                let chance = if share > 0.0 { 0.5 * chance + 0.5 * inside } else { chance };
                *total += guess.weight * chance;
            }
        }
        let sum: f64 = total.iter().sum();
        Ok(total.into_iter().map(|chance| chance / sum).collect())
    }

    /// The best category for each entry, and the entries that are unlike what is there.
    pub async fn file(
        &self,
        desk: &Desk,
        entries: &[Arc<Entry>],
    ) -> Result<(IndexMap<Id, Id>, BTreeSet<Id>)> {
        let (mut homes, mut weak) = (IndexMap::new(), BTreeSet::new());
        if entries.is_empty() {
            return Ok((homes, weak));
        }
        let shelves = self.shelves(desk).await?;
        let middles = Matrix::from_rows(shelves.iter().map(|shelf| &shelf.middle[..]));
        let texts: Vec<String> = entries.iter().map(|entry| entry.embedded()).collect();
        let scores = self.tools.embedder.vectors(desk, &texts).await?.closeness(&middles);
        for (entry, row) in entries.iter().zip(scores.rows()) {
            let best = largest(row);
            homes.insert(entry.id.clone(), shelves[best].category.id.clone());
            if row[best] < shelves[best].edge {
                weak.insert(entry.id.clone());
            }
        }
        Ok((homes, weak))
    }

    async fn shelves(&self, desk: &Desk) -> Result<Vec<Arc<Shelf>>> {
        fn walk(category: &Arc<Category>, found: &mut Vec<Arc<Category>>) {
            if category.listed().next().is_some() {
                found.push(category.clone());
            }
            category.headings().for_each(|inside| walk(inside, found));
        }
        let mut holding = Vec::new();
        walk(&self.state.top, &mut holding);
        let known = self.known.lock().unwrap().clone();
        let mut shelves = Vec::with_capacity(holding.len());
        for category in holding {
            let same = |shelf: &&Arc<Shelf>| Arc::ptr_eq(&shelf.category, &category);
            if let Some(shelf) = known.get(&category.id).filter(same) {
                shelves.push(shelf.clone());
                continue;
            }
            let texts: Vec<String> = category.listed().map(|entry| entry.embedded()).collect();
            let vectors = self.tools.embedder.vectors(desk, &texts).await?;
            let mut middle = vectors.mean(0..vectors.len());
            unit(&mut middle);
            let edge = tenth(vectors.rows().map(|row| dot(row, &middle)).collect());
            shelves.push(Arc::new(Shelf { category, middle, edge }));
        }
        *self.known.lock().unwrap() =
            shelves.iter().map(|shelf| (shelf.category.id.clone(), shelf.clone())).collect();
        Ok(shelves)
    }
}

/// The value that a tenth of these are below.
fn tenth(mut values: Vec<f32>) -> f32 {
    values.sort_by(f32::total_cmp);
    let place = (values.len() - 1) as f64 * 0.1;
    let (low, high) = (values[place.floor() as usize], values[place.ceil() as usize]);
    low + (high - low) * place.fract() as f32
}

/// The layers that say something.
fn useful(mut layers: Layers) -> Layers {
    layers.retain(|(_, words)| !is_blank(words));
    layers
}

fn texts_of(layers: &Layers) -> Vec<String> {
    layers.iter().map(|(_, words)| words.clone()).collect()
}

/// The titles above every option. Of several homes the first counts, which is in the main menu.
fn titles_above(top: &Category) -> HashMap<Id, Vec<String>> {
    fn walk(category: &Category, above: &[String], found: &mut HashMap<Id, Vec<String>>) {
        for option in &category.options {
            found.entry(option.id().clone()).or_insert_with(|| above.to_vec());
            if let Choice::Category(inside) = option {
                walk(inside, &crate::branches::below(above, inside), found);
            }
        }
    }
    let mut found = HashMap::from([(top.id.clone(), Vec::new())]);
    walk(top, &[], &mut found);
    found
}
