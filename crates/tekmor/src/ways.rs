//! The other ways people look for things, besides the kind of thing it is.
//!
//! One person wants a book about whales, and another wants whatever Jane Austen wrote. Both look for the
//! same book. A way is anything that every thing has a value for: something the owner recorded, such as
//! an author, or something the descriptions say, such as what it is used for.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};

use crate::described::Described;
use crate::desk::Desk;
use crate::embed::Embedder;
use crate::error::Result;
use crate::items::{Entry, Id, Item};
use crate::language::{repeated, Language};
use crate::menu::{Category, Choice, LARGEST_MENU, MIN_CATEGORY_SIZE};
use crate::text::{folded, on_one_line, start, trimmed};
use crate::vectors::largest;

/// Lines in one stretch of the alphabet.
const COMFORTABLE: usize = 14;
const KEY: &str = "menu:by-";
pub const FIELD: &str = "field:";
pub const LEVEL: &str = "level:";
/// Comes before the name that a stretch of the alphabet starts from, in the ID of that stretch.
const STRETCH: &str = "/from:";
/// Letters of a name in the title of a stretch, and how many more it may take to tell two apart.
const STRETCH_LETTERS: usize = 3;
const MOST_STRETCH_LETTERS: usize = 40;
/// Fields that already have a job of their own.
const KEPT_ASIDE: [&str; 2] = ["hint", "category"];

/// One way people look, and the headings it had when the menu was made.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Way {
    /// The heading of its branch, written by a model, or the owner's name for the field.
    pub title: String,
    /// The owner's field or the level of the descriptions that its values come from.
    pub source: String,
    /// How many people out of all would start this way, from 0 to 1.
    pub share: f64,
    pub headings: Vec<String>,
    /// Whether people know the exact value and look it up in the alphabet, as they do with authors.
    pub by_name: bool,
    /// The share before visits corrected it. A retrain without a model starts from this again, so that
    /// no visit counts twice.
    pub judged: f64,
    /// The IDs of the categories in its branch, as planned when the menu was made.
    pub menus: Vec<Id>,
}

impl Way {
    pub fn id(&self) -> String {
        branch_id(&self.source)
    }
}

/// The ID of the branch for this source. Those of everything in it start with it and a slash.
pub fn branch_id(source: &str) -> String {
    let (kind, name) = source.split_once(':').unwrap_or((source, ""));
    format!("{KEY}{kind}:{}", safe(name))
}

/// The level that this source stands for, unless it is a field.
fn level_of(source: &str) -> Option<usize> {
    source.strip_prefix(LEVEL)?.parse().ok()
}

/// Everything that could be a way to look, besides the fields in `aside`.
pub fn sources_of(items: &[Arc<Item>], described: Option<&Described>, aside: &[String]) -> Vec<String> {
    let fields: BTreeSet<&String> = items.iter().flat_map(|item| item.fields.keys()).collect();
    let fields =
        fields.into_iter().filter(|name| !KEPT_ASIDE.contains(&name.as_str()) && !aside.contains(name));
    // The first two levels say what kind of thing it is, and the main menu already follows that.
    let levels = 2..described.map_or(0, |described| described.levels.len());
    fields.map(|name| format!("{FIELD}{name}")).chain(levels.map(|n| format!("{LEVEL}{n}"))).collect()
}

/// The value of every entry that has one. What the owner recorded is taken as it is. What a model wrote
/// must be short enough for a heading.
pub fn raw(
    source: &str,
    items: &[Arc<Item>],
    described: Option<&Described>,
    language: &Language,
) -> IndexMap<Id, String> {
    let mut found = IndexMap::new();
    if let Some(field) = source.strip_prefix(FIELD) {
        for item in items {
            let value = item.fields.get(field).map_or("", |value| trimmed(value));
            if !value.is_empty() {
                // On one line, because a model gets the values in numbered lists.
                found.entry(item.entry_id().clone()).or_insert_with(|| on_one_line(value));
            }
        }
    } else if let (Some(described), Some(level)) = (described, level_of(source)) {
        for (key, about) in &described.by_id {
            let value = about.levels.get(level).map_or("", String::as_str);
            if !language.says_nothing(value) && language.name_problem(value).is_none() {
                let mut letters = value.chars();
                let first = letters.next().into_iter().flat_map(char::to_uppercase);
                found.insert(key.clone(), first.chain(letters).collect());
            }
        }
    }
    found
}

/// The heading of every entry. A rare value goes under the heading closest to it in meaning.
///
/// Names are never close to each other in meaning, so those stay as they are.
pub async fn headings_of(
    desk: &Desk,
    embedder: &Embedder,
    language: &Language,
    way: &Way,
    items: &[Arc<Item>],
    described: Option<&Described>,
) -> Result<IndexMap<Id, String>> {
    let mut values = raw(&way.source, items, described, language);
    if way.by_name || way.headings.is_empty() {
        return Ok(values);
    }
    let rare: BTreeSet<&String> = values.values().filter(|value| !way.headings.contains(value)).collect();
    let rare: Vec<String> = rare.into_iter().cloned().collect();
    if rare.is_empty() {
        return Ok(values);
    }
    let close = embedder.vectors(desk, &rare).await?.closeness(&embedder.vectors(desk, &way.headings).await?);
    let best = close.rows().map(|row| &way.headings[largest(row)]);
    let nearest: HashMap<&String, &String> = rare.iter().zip(best).collect();
    for value in values.values_mut() {
        if let Some(heading) = nearest.get(value) {
            *value = (*heading).clone();
        }
    }
    Ok(values)
}

/// The branch of one way, such as "Authors", or nothing when none was planned or nothing is left in it.
///
/// It has the categories that were planned when the menu was made, so new things never add any. A name
/// that is no heading stands in the alphabet as the things themselves.
pub fn branch(way: &Way, values: &IndexMap<Id, String>, main: &Category) -> Option<Category> {
    if way.menus.is_empty() {
        return None;
    }
    Branch { way, plan: Some(way.menus.iter().map(|id| &**id).collect()) }.built(values, main)
}

/// The way with the categories its branch gets, for what the menu holds now.
pub fn planned(way: Way, values: &IndexMap<Id, String>, main: &Category) -> Way {
    let made = Branch { way: &way, plan: None }.built(values, main);
    let menus = made.iter().flat_map(Category::categories).map(|category| category.id.clone()).collect();
    Way { menus, ..way }
}

/// Builds the branch of one way, with the categories in `plan`, or freely without a plan.
struct Branch<'a> {
    way: &'a Way,
    plan: Option<HashSet<&'a str>>,
}

/// A line in the alphabet, by the value it stands under.
type Line = (String, Choice);

impl Branch<'_> {
    fn built(&self, values: &IndexMap<Id, String>, main: &Category) -> Option<Category> {
        let (way, id) = (self.way, self.way.id());
        let mut sharing: BTreeMap<(String, &String), Vec<Arc<Entry>>> = BTreeMap::new();
        for entry in main.distinct() {
            if let Some(value) = values.get(&entry.id).filter(|value| !value.is_empty()) {
                sharing.entry((folded(value), value)).or_default().push(entry);
            }
        }
        let headings: HashSet<&String> = way.headings.iter().collect();
        let (mut lines, mut count): (Vec<Line>, usize) = (Vec::new(), 0);
        for ((_, value), group) in sharing {
            let key = format!("{id}/{}", safe(value));
            let wanted = headings.contains(value) && group.len() >= MIN_CATEGORY_SIZE;
            if self.has(&key, wanted) {
                let inside = self.inside(main, &key, group);
                lines.push((value.clone(), Category::new(key, value.clone(), inside).into()));
                count += 1;
            } else {
                lines.extend(group.into_iter().map(|entry| (value.clone(), entry.into())));
            }
        }
        if lines.is_empty() || !self.has(&id, count >= MIN_CATEGORY_SIZE) {
            return None;
        }
        let options = self.alphabet(&id, lines);
        Some(Category { step: true, ..Category::new(id, way.title.clone(), options) })
    }

    /// Whether there is such a category: as planned, or as wanted when nothing is planned yet.
    fn has(&self, key: &str, wanted: bool) -> bool {
        self.plan.as_ref().map_or(wanted, |plan| plan.contains(key))
    }

    /// What stands under one heading. A long list is split up the way the main menu does it.
    fn inside(&self, main: &Category, key: &str, group: Vec<Arc<Entry>>) -> Vec<Choice> {
        let whole = match &self.plan {
            None => group.len() <= LARGEST_MENU,
            Some(plan) => {
                let inner = format!("{key}/");
                !plan.iter().any(|own| own.starts_with(&inner))
            }
        };
        if whole {
            return group.into_iter().map(Choice::from).collect();
        }
        self.pruned(main, key, &group.iter().map(|entry| entry.id.clone()).collect())
    }

    fn pruned(&self, category: &Category, key: &str, keep: &HashSet<Id>) -> Vec<Choice> {
        if self.plan.is_none() {
            let mut here = category.by_id();
            here.retain(|id, _| keep.contains(id));
            if here.len() <= LARGEST_MENU {
                return here.into_values().map(Choice::from).collect();
            }
        }
        let mut branches: Vec<Arc<Category>> = Vec::new();
        let mut loose: IndexMap<Id, Choice> = IndexMap::new();
        for option in &category.options {
            let Choice::Category(option) = option else {
                if keep.contains(option.id()) {
                    loose.insert(option.id().clone(), option.clone());
                }
                continue;
            };
            let inside = self.pruned(option, key, keep);
            let own = format!("{key}/{}", option.id);
            if !inside.is_empty() && self.has(&own, inside.len() >= MIN_CATEGORY_SIZE) {
                let made = Category::new(own, option.title.clone(), inside);
                branches.push(Arc::new(Category { step: true, ..made }));
                continue;
            }
            for option in inside {
                match option {
                    Choice::Category(inner) => branches.push(inner),
                    Choice::Entry(_) => {
                        loose.insert(option.id().clone(), option);
                    }
                }
            }
        }
        // With so few lines, what is in them stands here itself.
        if self.plan.is_none() && branches.len() + loose.len() < MIN_CATEGORY_SIZE {
            let inside = branches.iter().flat_map(|branch| branch.options.iter().cloned());
            let all = inside.chain(loose.into_values()).map(|option| (option.id().clone(), option));
            return all.collect::<IndexMap<_, _>>().into_values().collect();
        }
        branches.into_iter().map(Choice::from).chain(loose.into_values()).collect()
    }

    /// The lines, in stretches of the alphabet when there are many. A stretch keeps the name it starts
    /// from, and its title says what is in it now.
    fn alphabet(&self, key: &str, lines: Vec<Line>) -> Vec<Choice> {
        let start_of = format!("{key}{STRETCH}");
        let starts = match &self.plan {
            None => cuts(&lines),
            Some(plan) => {
                let after = plan.iter().filter_map(|own| own.strip_prefix(&*start_of));
                let mut starts: Vec<String> =
                    after.filter(|rest| !rest.contains('/')).map(unsafe_again).collect();
                starts.sort();
                starts
            }
        };
        if starts.is_empty() {
            return lines.into_iter().map(|(_, option)| option).collect();
        }
        let mut stretches: Vec<Vec<Line>> = vec![Vec::new(); starts.len()];
        for line in lines {
            let name = folded(&line.0);
            stretches[starts.partition_point(|start| *start <= name).saturating_sub(1)].push(line);
        }
        let titles = stretch_titles(&stretches);
        let mut shown = Vec::new();
        for ((first, stretch), title) in starts.iter().zip(stretches).zip(titles) {
            if let Some(title) = title {
                let own = format!("{start_of}{}", safe(first));
                let options = self.alphabet(&own, stretch);
                shown.push(Category { step: true, ..Category::new(own, title, options) }.into());
            }
        }
        shown
    }
}

/// What each stretch goes from and to, in as few letters as tell them apart. None for an empty one.
fn stretch_titles(stretches: &[Vec<Line>]) -> Vec<Option<String>> {
    let titled = |letters: usize| -> Vec<Option<String>> {
        let ends = |stretch: &Vec<Line>| {
            let (from, to) = (stretch.first()?, stretch.last()?);
            Some(format!("{}–{}", trimmed(start(&from.0, letters)), trimmed(start(&to.0, letters))))
        };
        stretches.iter().map(ends).collect()
    };
    let apart =
        |titles: &Vec<Option<String>>| repeated(titles.iter().flatten().map(String::as_str)).is_empty();
    (STRETCH_LETTERS..=MOST_STRETCH_LETTERS)
        .map(titled)
        .find(apart)
        .unwrap_or_else(|| titled(STRETCH_LETTERS))
}

/// The names at which stretches of the alphabet start, or none when one list will do.
///
/// A name is never spread over two stretches, and none holds fewer than three lines.
fn cuts(lines: &[Line]) -> Vec<String> {
    let (size, least) = (lines.len(), MIN_CATEGORY_SIZE);
    if size <= LARGEST_MENU {
        return Vec::new();
    }
    let names: Vec<String> = lines.iter().map(|(name, _)| folded(name)).collect();
    let places: Vec<usize> = (least..=size - least).filter(|&n| names[n] != names[n - 1]).collect();
    let count = size.div_ceil(COMFORTABLE).clamp(least, LARGEST_MENU);
    let mut cuts = vec![0];
    for number in 1..count {
        let ideal = (number * size) as f64 / count as f64;
        let free = places.iter().copied().filter(|&place| place >= cuts[cuts.len() - 1] + least);
        let far = |place: usize| (place as f64 - ideal).abs();
        if let Some(best) = free.min_by(|&a, &b| far(a).total_cmp(&far(b))) {
            cuts.push(best);
        }
    }
    if cuts.len() < least {
        return Vec::new();
    }
    cuts.into_iter().map(|n| names[n].clone()).collect()
}

/// The text without the marks that separate the parts of an ID.
pub fn safe(text: &str) -> String {
    text.replace('%', "%25").replace('/', "%2F").replace(':', "%3A")
}

fn unsafe_again(text: &str) -> String {
    text.replace("%3A", ":").replace("%2F", "/").replace("%25", "%")
}
