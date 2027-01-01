//! A main menu from headings that came with the catalog, written by its owner or by a coding agent.
//!
//! The headings are taken as they are, in the order in which they first come up, and none is added
//! beside them. The hard rules still hold: what stands under a heading with fewer than three things goes
//! one level up, and nothing is lost.

use std::collections::HashSet;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::fit::DEEPEST;
use crate::items::{Entry, Id, Item};
use crate::language::Language;
use crate::menu::{Category, Choice, MIN_CATEGORY_SIZE, ODD, ROOT};
use crate::state::State;
use crate::text::{folded, trimmed};
use crate::ways::{raw, safe, FIELD};

/// Between a heading and one inside it, as in "Games > Puzzles".
const INSIDE: char = '>';
/// Between two places for the same thing, as in "Games | Gifts".
const ALSO: char = '|';
/// Comes before the headings in the ID of a category, so that the same heading always has the same one.
const MADE: &str = "in:";

/// The headings from the top down to where a thing should stand.
pub type Path = Vec<String>;
/// Where every entry should stand, its first home first. Those without a heading are left out.
pub type Wanted = IndexMap<Id, Vec<Path>>;

/// The fields that are no other way to look. Beside headings of its own, an app gets no branch for the
/// types of its things, because nothing it did not write should stand there.
pub fn aside(heading_field: Option<&String>, type_field: Option<&String>) -> Vec<String> {
    heading_field
        .map_or_else(Vec::new, |own| [Some(own), type_field].into_iter().flatten().cloned().collect())
}

/// What this field of the items asks for.
pub fn wanted(field: &str, items: &[Arc<Item>], language: &Language) -> Wanted {
    let values = raw(&format!("{FIELD}{field}"), items, None, language).into_iter();
    values.map(|(id, value)| (id, paths_in(&value))).filter(|(_, paths)| !paths.is_empty()).collect()
}

fn paths_in(value: &str) -> Vec<Path> {
    let path = |place: &str| -> Path {
        let headings = place.split(INSIDE).map(trimmed).filter(|heading| !heading.is_empty());
        headings.take(DEEPEST).map(str::to_owned).collect()
    };
    value.split(ALSO).map(path).filter(|path| !path.is_empty()).collect()
}

/// A heading and what is under it, before any rule is applied.
#[derive(Default)]
struct Shelf {
    title: String,
    /// By title, without regard to capitals, so that "Board games" and "Board Games" are one.
    inside: IndexMap<String, Shelf>,
    things: IndexMap<Id, Arc<Entry>>,
}

impl Shelf {
    fn put(&mut self, path: &[String], entry: &Arc<Entry>) {
        let Some((title, below)) = path.split_first() else {
            self.things.insert(entry.id.clone(), entry.clone());
            return;
        };
        let new = || Shelf { title: title.clone(), ..Self::default() };
        self.inside.entry(folded(title)).or_insert_with(new).put(below, entry);
    }

    /// The categories in this one, and what stands in it by its own name.
    fn sorted(self, id: &str) -> (Vec<Category>, IndexMap<Id, Arc<Entry>>) {
        let (mut categories, mut loose) = (Vec::new(), IndexMap::new());
        for (_, shelf) in self.inside {
            let (title, key) = (shelf.title.clone(), format!("{id}{}", safe(&shelf.title)));
            let (within, things) = shelf.sorted(&format!("{key}/"));
            if within.len() + things.len() < MIN_CATEGORY_SIZE {
                categories.extend(within);
                loose.extend(things);
            } else {
                categories.push(Category::new(key, title, options(within, things)));
            }
        }
        loose.extend(self.things);
        (categories, loose)
    }
}

fn options(categories: Vec<Category>, things: IndexMap<Id, Arc<Entry>>) -> Vec<Choice> {
    categories.into_iter().map(Choice::from).chain(things.into_values().map(Choice::from)).collect()
}

/// The menu with these headings. Without `multiple_homes`, only the first place of each thing counts.
pub fn menu(entries: &[Arc<Entry>], wanted: &Wanted, multiple_homes: bool, language: &Language) -> Category {
    let mut shelf = Shelf::default();
    for entry in entries {
        let places = wanted.get(&entry.id).map_or(&[][..], |paths| paths);
        let places = if multiple_homes { places } else { &places[..places.len().min(1)] };
        places.iter().for_each(|path| shelf.put(path, entry));
        if places.is_empty() {
            shelf.put(&[], entry);
        }
    }
    let (categories, mut loose) = shelf.sorted(&format!("{ROOT}{MADE}"));
    if categories.is_empty() {
        return Category::new(ROOT, "Top", options(categories, loose));
    }
    let housed: HashSet<Id> = categories.iter().flat_map(|category| category.by_id().into_keys()).collect();
    loose.retain(|id, _| !housed.contains(id));
    let mut top = options(categories, IndexMap::new());
    if loose.len() < MIN_CATEGORY_SIZE {
        top.extend(loose.into_values().map(Choice::from));
    } else {
        let other = Category::new(format!("{ROOT}{ODD}"), language.other.clone(), options(Vec::new(), loose));
        top.push(other.into());
    }
    Category::new(ROOT, "Top", top)
}

/// The category that this path leads to, as far as the menu has it, and whether it has the last heading.
///
/// A heading that is not there is passed over, because what was under it went one level up.
pub fn followed<'a>(top: &'a Category, path: &[String]) -> Option<(&'a Category, bool)> {
    let (mut here, mut exact) = (None, false);
    for title in path {
        let inside = here.unwrap_or(top).headings().find(|one| folded(&one.title) == folded(title));
        exact = inside.is_some();
        here = inside.map(|found| &**found).or(here);
    }
    here.map(|here| (here, exact))
}

/// Entries that stand under none of the headings they came with, or came with none.
pub fn unplaced(state: &State, language: &Language) -> Vec<Id> {
    let Some(field) = &state.heading_field else { return Vec::new() };
    let wanted = wanted(field, &state.items, language);
    let stands = |id: &Id, path: &Path| {
        followed(&state.top, path)
            .is_some_and(|(here, exact)| exact && here.listed().any(|one| one.id == *id))
    };
    let placed = |id: &Id| wanted.get(id).is_some_and(|paths| paths.iter().any(|path| stands(id, path)));
    state.top.by_id().into_keys().filter(|id| !placed(id)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::entries;

    fn made(rows: &[(&str, &str)], multiple_homes: bool) -> Category {
        let ids: Vec<&str> = rows.iter().map(|(id, _)| *id).collect();
        let wanted: Wanted = rows.iter().map(|(id, value)| ((*id).into(), paths_in(value))).collect();
        menu(&entries(&ids), &wanted, multiple_homes, &Language::default())
    }

    fn shown(category: &Category) -> String {
        let one = |option: &Choice| match option {
            Choice::Category(inside) => format!("{}({})", inside.title, shown(inside)),
            Choice::Entry(entry) => entry.id.to_string(),
        };
        category.options.iter().map(one).collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn headings_stand_as_they_came() {
        let rows = [("1", "Play > Board"), ("2", "play > board"), ("3", "Play > Board"), ("4", "Play")];
        let more = [("5", "Play"), ("6", "Art and craft"), ("7", "Art and craft"), ("8", "Art and craft")];
        let top = made(&[&rows[..], &more].concat(), true);
        assert_eq!(shown(&top), "Play(Board(1 2 3) 4 5) Art and craft(6 7 8)");
        let ids: Vec<&str> = top.categories().iter().map(|category| &*category.id).collect();
        assert_eq!(ids, ["menu:", "menu:in:Play", "menu:in:Play/Board", "menu:in:Art and craft"]);
    }

    #[test]
    fn a_heading_over_too_little_gives_way() {
        let rows = [("1", "A > B"), ("2", "A > B"), ("3", "A"), ("4", "C"), ("5", "")];
        assert_eq!(shown(&made(&rows, true)), "A(1 2 3) 4 5");
        let rows = [("1", "A"), ("2", "A"), ("3", "A"), ("4", "C"), ("5", "D"), ("6", "")];
        assert_eq!(shown(&made(&rows, true)), "A(1 2 3) Other(4 5 6)");
        assert_eq!(shown(&made(&[("1", "A"), ("2", "B")], true)), "1 2");
    }

    #[test]
    fn a_thing_can_stand_in_several_places() {
        let rows = [("1", "A | B"), ("2", "A"), ("3", "A|C"), ("4", "B"), ("5", "B")];
        assert_eq!(shown(&made(&rows, true)), "A(1 2 3) B(1 4 5)");
        assert_eq!(shown(&made(&rows, false)), "A(1 2 3) 4 5");
    }

    #[test]
    fn a_path_is_followed_as_far_as_it_goes() {
        let top = made(&[("1", "A > B"), ("2", "A > B"), ("3", "A > B"), ("4", "A"), ("5", "A")], true);
        let to = |value: &str| {
            followed(&top, &paths_in(value)[0]).map(|(category, exact)| (category.title.clone(), exact))
        };
        assert_eq!(to("a > b"), Some(("B".into(), true)));
        assert_eq!(to("A > New"), Some(("A".into(), false)));
        assert_eq!(to("New"), None);
    }
}
