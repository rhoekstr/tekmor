//! A menu as one readable text, and the checks on the way back in.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::catalog::{check_variants, checked, entries_of};
use crate::described::Described;
use crate::effort::EffortModel;
use crate::error::{Error, Result};
use crate::items::{Entry, Id, Item};
use crate::menu::{Category, Choice, ROOT};
use crate::state::State;
use crate::tuning::Tuning;
use crate::visits::Visit;
use crate::ways::{Way, FIELD, LEVEL};

/// Every change to what is written needs a new number, a new setting too. A version that does not know
/// a setting calls the file damaged, and one that does not know a key drops it.
const FORMAT: u64 = 3;
/// What a menu with types needs at least.
const TYPED: u64 = 2;
/// A menu that uses nothing new is written the old way, so that an older version can open it too.
const FIRST: u64 = 1;
/// More retrains than anyone does, and still a whole number in every language.
const MOST_RETRAINS: u64 = 1 << 53;
/// Letters on one line of a saved menu. What fits is not broken up.
const WIDTH: usize = 120;

#[derive(Serialize, Deserialize)]
struct Body {
    format: u64,
    embedder: String,
    language: String,
    effort: EffortModel,
    /// Only the settings that differ from the usual ones.
    #[serde(default)]
    tuning: Map<String, Value>,
    generation: u64,
    multiple_homes: bool,
    learned: IndexMap<Id, Vec<Id>>,
    /// Since format 2.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    type_field: Option<String>,
    /// Since format 3.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    heading_field: Option<String>,
    ways: Arc<Vec<Way>>,
    items: Vec<Arc<Item>>,
    described: Option<Arc<Described>>,
    menu: Branch,
    added: BTreeSet<Id>,
    weak: BTreeSet<Id>,
    visits: Vec<Value>,
}

/// A category with the IDs of its entries.
#[derive(Serialize, Deserialize)]
struct Branch {
    id: Id,
    title: String,
    options: Vec<Twig>,
}

#[derive(Serialize, Deserialize)]
#[serde(untagged, expecting = "an option must be the ID of an item, or a category")]
enum Twig {
    Entry(Id),
    Category(Branch),
}

/// What comes out of a saved menu.
#[derive(Clone, Debug)]
pub struct Loaded {
    pub state: State,
    /// The names of the embedder and the language it was made with.
    pub embedder: String,
    pub language: String,
    pub visits: Vec<Arc<Visit>>,
}

pub fn save(state: &State, embedder: &str, language: &str, visits: &[Arc<Visit>]) -> Result<String> {
    let mut learned = state.learned.clone();
    learned.sort_keys();
    let format = match (&state.heading_field, &state.type_field) {
        (Some(_), _) => FORMAT,
        (None, Some(_)) => TYPED,
        (None, None) => FIRST,
    };
    let body = Body {
        format,
        embedder: embedder.to_owned(),
        language: language.to_owned(),
        effort: state.effort,
        tuning: state.tuning.settings(true),
        generation: state.generation,
        multiple_homes: state.multiple_homes,
        learned,
        type_field: state.type_field.clone(),
        heading_field: state.heading_field.clone(),
        ways: state.ways.clone(),
        items: state.items.to_vec(),
        described: state.described.clone(),
        menu: branch(&state.top),
        added: state.added.clone(),
        weak: state.weak.clone(),
        visits: visits.iter().filter_map(|visit| serde_json::to_value(visit).ok()).collect(),
    };
    let body = serde_json::to_value(body).map_err(|error| Error::other(error.to_string()))?;
    let mut made = String::new();
    write_readable(&body, 0, &mut made);
    made.push('\n');
    Ok(made)
}

/// The menu in this text. `from` is what to call the text when something is wrong with it, such as the
/// name of a file.
pub fn load(text: &str, from: &str) -> Result<Loaded> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text); // Some editors put this mark first.
    let body: Value = serde_json::from_str(text)
        .map_err(|error| Error::saved(format!("{from} is not a saved menu: {error}")))?;
    let Some(format) = body.get("format") else {
        return Err(Error::saved(format!("{from} is not a saved menu.")));
    };
    if !format.as_u64().is_some_and(|format| (FIRST..=FORMAT).contains(&format)) {
        let newer = format.as_u64().is_some_and(|format| format > FORMAT);
        let hint = if newer { " It was saved by a newer one, so update Tekmor to open it." } else { "" };
        return Err(Error::saved(format!(
            "{from} has format {format}, and this version of Tekmor reads {FIRST} to {FORMAT}.{hint}"
        )));
    }
    let damaged = |problem: String| Error::saved(format!("{from} is damaged: {problem}"));
    let body: Body = serde_json::from_value(body).map_err(|error| damaged(error.to_string()))?;
    read(body).map_err(|error| damaged(error.message))
}

fn read(body: Body) -> Result<Loaded> {
    let items = checked(body.items.into_iter().map(Arc::unwrap_or_clone).collect())?;
    check_variants(&items)?;
    let entries = entries_of(&items, body.described.as_deref())?;
    let still = |ids: BTreeSet<Id>| ids.into_iter().filter(|id| entries.contains_key(id)).collect();
    let state = State {
        items: Arc::new(items),
        top: Arc::new(grown(body.menu, &entries)?),
        described: body.described,
        effort: body.effort.checked()?,
        tuning: Tuning::from_settings(&body.tuning)?,
        added: still(body.added),
        weak: still(body.weak),
        generation: body.generation,
        multiple_homes: body.multiple_homes,
        ways: body.ways,
        learned: body.learned,
        type_field: body.type_field,
        heading_field: body.heading_field,
    };
    if let Some(problem) = problem(&state, &entries) {
        return Err(Error::other(problem));
    }
    // A visit that makes no sense is left out, because a whole menu is worth more than one visit.
    let visits = body.visits.into_iter().filter_map(|row| serde_json::from_value::<Visit>(row).ok());
    let visits = visits.map(|visit| Arc::new(Visit::new(visit.chosen, visit.found, visit.context)));
    Ok(Loaded { state, embedder: body.embedder, language: body.language, visits: visits.collect() })
}

/// Why this cannot be a menu that was saved, or nothing when it can.
fn problem(state: &State, entries: &IndexMap<Id, Arc<Entry>>) -> Option<String> {
    let levels = state.described.as_ref().map_or(0, |described| described.levels.len());
    let known = |way: &Way| {
        let level = way.source.strip_prefix(LEVEL).and_then(|n| n.parse::<usize>().ok());
        way.source.starts_with(FIELD) || level.is_some_and(|level| level < levels)
    };
    let sound = |way: &Way| [way.share, way.judged].iter().all(|n| (0.0..=1.0).contains(n)) && known(way);
    let even = |described: &Arc<Described>| described.by_id.values().all(|a| a.levels.len() == levels);
    let titles: HashSet<&str> = state.ways.iter().map(|way| way.title.as_str()).collect();
    let apart = titles.len() == state.ways.len() && state.generation < MOST_RETRAINS;
    if !apart || !state.ways.iter().all(sound) || !state.described.iter().all(even) {
        return Some("a value in it makes no sense.".into());
    }
    let categories = state.top.categories();
    let mut placed: HashMap<&Id, usize> = HashMap::new();
    state.top.entries().iter().for_each(|entry| *placed.entry(&entry.id).or_default() += 1);
    let allowed = |id: &Id| state.multiple_homes || state.learned.contains_key(id);
    let crowded = placed.iter().any(|(id, &homes)| homes > 1 && !allowed(id));
    let twice_in_one = |category: &&Category| {
        let ids: HashSet<&Id> = category.options.iter().map(Choice::id).collect();
        ids.len() < category.options.len()
    };
    if placed.len() != entries.len() || crowded || categories.iter().any(twice_in_one) {
        return Some("its menu and its items do not match.".into());
    }
    let ids: HashSet<&Id> = categories.iter().map(|category| &category.id).collect();
    if ids.len() < categories.len() {
        return Some("two of its categories share an ID.".into());
    }
    if *state.top.id != *ROOT {
        return Some(format!("the ID of its top is not '{ROOT}'."));
    }
    if !ids.iter().all(|id| id.starts_with(ROOT)) {
        return Some(format!("the ID of a category in it does not start with '{ROOT}'."));
    }
    None
}

fn branch(category: &Category) -> Branch {
    let twig = |option: &Choice| match option {
        Choice::Category(inside) => Twig::Category(branch(inside)),
        Choice::Entry(entry) => Twig::Entry(entry.id.clone()),
    };
    Branch {
        id: category.id.clone(),
        title: category.title.clone(),
        options: category.options.iter().map(twig).collect(),
    }
}

fn grown(branch: Branch, entries: &IndexMap<Id, Arc<Entry>>) -> Result<Category> {
    let choice = |twig| match twig {
        Twig::Category(inside) => Ok(grown(inside, entries)?.into()),
        Twig::Entry(id) => match entries.get(&id) {
            Some(entry) => Ok(entry.clone().into()),
            None => Err(Error::other("its menu and its items do not match.")),
        },
    };
    let options = branch.options.into_iter().map(choice).collect::<Result<_>>()?;
    Ok(Category::new(branch.id, branch.title, options))
}

/// JSON with short things on one line. Order is kept, because prompts are written in it.
fn write_readable(value: &Value, indent: usize, made: &mut String) {
    let begun = made.len();
    if write_line(value, WIDTH.saturating_sub(indent), made) {
        return;
    }
    made.truncate(begun);
    let deeper = format!("\n{}", " ".repeat(indent + 1));
    let start = |n: usize, made: &mut String| {
        made.push_str(if n > 0 { "," } else { "" });
        made.push_str(&deeper);
    };
    match value {
        Value::Object(rows) => {
            made.push('{');
            for (n, (key, inside)) in rows.iter().enumerate() {
                start(n, made);
                made.push_str(&Value::from(key.as_str()).to_string());
                made.push_str(": ");
                write_readable(inside, indent + 1, made);
            }
            made.push_str(&deeper[..=indent]);
            made.push('}');
        }
        Value::Array(rows) => {
            made.push('[');
            for (n, inside) in rows.iter().enumerate() {
                start(n, made);
                write_readable(inside, indent + 1, made);
            }
            made.push_str(&deeper[..=indent]);
            made.push(']');
        }
        // One text or number cannot be broken up.
        _ => made.push_str(&value.to_string()),
    }
}

/// Writes it on one line if it fits in this many letters. If not, what is written is of no use.
fn write_line(value: &Value, room: usize, made: &mut String) -> bool {
    let begun = made.len();
    fn write(value: &Value, begun: usize, room: usize, made: &mut String) -> bool {
        // Quick, and right for most: a letter is at least one byte and at most four.
        if made.len() - begun > 4 * room {
            return false;
        }
        let comma = |n: usize| if n > 0 { ", " } else { "" };
        match value {
            Value::Object(rows) => {
                made.push('{');
                for (n, (key, inside)) in rows.iter().enumerate() {
                    made.push_str(comma(n));
                    made.push_str(&Value::from(key.as_str()).to_string());
                    made.push_str(": ");
                    if !write(inside, begun, room, made) {
                        return false;
                    }
                }
                made.push('}');
            }
            Value::Array(rows) => {
                made.push('[');
                for (n, inside) in rows.iter().enumerate() {
                    made.push_str(comma(n));
                    if !write(inside, begun, room, made) {
                        return false;
                    }
                }
                made.push(']');
            }
            _ => made.push_str(&value.to_string()),
        }
        true
    }
    write(value, begun, room, made) && made[begun..].chars().count() <= room
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::state;
    use serde_json::json;

    #[test]
    fn a_menu_comes_back_as_it_was() {
        let mut before = state(&[("a", &["1", "2", "3"]), ("b", &["4", "5", "6"])]);
        before.weak.insert("4".into());
        before.tuning.visits = 4.0;
        before.type_field = Some("kind".into());
        let visit = Arc::new(Visit::new(vec!["menu:a".into()], Some("1".into()), Some("één".into())));
        let text = save(&before, "own", "English", std::slice::from_ref(&visit)).unwrap();
        let after = load(&text, "it").unwrap();
        assert_eq!((&after.state.top, &after.state.items), (&before.top, &before.items));
        assert_eq!((&after.state.weak, &after.state.tuning), (&before.weak, &before.tuning));
        assert_eq!(after.state.type_field, before.type_field);
        assert!(text.contains("\"format\": 2"));
        before.heading_field = Some("shelf".into());
        let text = save(&before, "own", "English", std::slice::from_ref(&visit)).unwrap();
        assert_eq!(load(&text, "it").unwrap().state.heading_field, before.heading_field);
        assert!(text.contains("\"format\": 3"));
        assert_eq!((after.embedder.as_str(), after.visits), ("own", vec![visit]));
        assert!(text.lines().all(|line| line.chars().count() <= WIDTH + 1) && text.contains("één"));
    }

    #[test]
    fn long_things_are_broken_up() {
        let mut made = String::new();
        write_readable(&json!({"a": [1, 2.5], "b": ["x".repeat(70), "y".repeat(70)]}), 0, &mut made);
        let expected = format!(
            "{{\n \"a\": [1, 2.5],\n \"b\": [\n  {:?},\n  {:?}\n ]\n}}",
            "x".repeat(70),
            "y".repeat(70)
        );
        assert_eq!(made, expected);
    }

    #[test]
    fn damage_is_noticed() {
        let whole = save(&state(&[("a", &["1", "2", "3"])]), "own", "English", &[]).unwrap();
        let problem = |from: &str, to: &str| load(&whole.replacen(from, to, 1), "it").err().unwrap().message;
        assert!(problem("\"format\": 1", "\"format\": 9").contains("has format 9"));
        assert!(problem("\"generation\": 1", "\"generation\": \"x\"").contains("is damaged"));
        assert!(problem("\"options\": [\"1\", ", "\"options\": [").contains("do not match"));
        assert!(problem("\"options\": [\"1\", ", "\"options\": [\"2\", \"1\", ").contains("do not match"));
        assert!(problem("{", "").contains("is not a saved menu"));
        assert!(problem("\"id\": \"menu:\"", "\"id\": \"menu:x\"").contains("its top"));
        assert!(problem("\"options\": [\"1\", ", "\"options\": [1, ").contains("the ID of an item"));
        assert!(problem("\"generation\": 1", "\"generation\": 18446744073709551615").contains("no sense"));
    }

    #[test]
    fn a_file_that_an_editor_or_another_program_touched_still_opens() {
        let whole = save(&state(&[("a", &["1", "2", "3"])]), "own", "English", &[]).unwrap();
        let marked = format!("\u{feff}{}", whole.replacen("\"weak\": []", "\"weak\": [\"gone\", \"1\"]", 1));
        let loaded = load(&marked, "it").unwrap();
        assert_eq!(loaded.state.weak, ["1".into()].into());
    }
}
