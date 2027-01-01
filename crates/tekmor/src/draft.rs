//! A retrained copy of a menu, to look at before it replaces the old one.

use std::sync::Arc;

use indexmap::IndexMap;

use crate::apart::shown;
use crate::branches::{homes, paths};
use crate::items::Id;
use crate::language::Language;
use crate::menu::Category;
use crate::state::State;

/// What a retrain would change.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Diff {
    /// Titles of new categories.
    pub added: Vec<String>,
    /// Titles of categories that would go.
    pub removed: Vec<String>,
    /// Old and new titles of categories that would stay.
    pub renamed: Vec<(String, String)>,
    /// Entry ID, old path and new path, for entries that would get another home.
    pub moved: Vec<(Id, Vec<String>, Vec<String>)>,
    /// Entries whose description would change.
    pub described: Vec<Id>,
    /// Entry ID and path of each home that is new because many people looked there first.
    pub learned: Vec<(Id, Vec<String>)>,
}

/// A retrained copy. The menu stays as it is until this is accepted.
#[derive(Clone, Debug)]
pub struct Draft {
    pub before: Arc<State>,
    pub after: Arc<State>,
    pub language: Arc<Language>,
}

impl Draft {
    /// The main menu as it would be.
    pub fn top(&self) -> Arc<Category> {
        shown(&self.after, &self.language).top
    }

    pub fn diff(&self) -> Diff {
        fn titles(state: &State) -> IndexMap<&Id, &String> {
            state.top.categories().into_iter().map(|category| (&category.id, &category.title)).collect()
        }
        let (old, new) = (titles(&self.before), titles(&self.after));
        let only = |here: &IndexMap<&Id, &String>, there: &IndexMap<&Id, &String>| {
            let alone = here.iter().filter(|(id, _)| !there.contains_key(*id));
            alone.map(|(_, title)| (*title).clone()).collect()
        };
        let mut made = Diff { added: only(&new, &old), removed: only(&old, &new), ..Diff::default() };
        for (id, title) in &new {
            if let Some(was) = old.get(id).filter(|was| *was != title) {
                made.renamed.push(((*was).clone(), (*title).clone()));
            }
        }
        let was = homes(&self.before.top);
        for (id, (home, path)) in homes(&self.after.top) {
            if let Some((_, old)) = was.get(&id).filter(|(old, _)| *old != home) {
                made.moved.push((id, old.clone(), path));
            }
        }
        if let Some(described) = &self.after.described {
            made.described = described.differing(self.before.described.as_deref());
        }
        let path_of = paths(&self.after.top);
        for (id, places) in &self.after.learned {
            let known = self.before.learned.get(id);
            for place in places.iter().filter(|place| !known.is_some_and(|known| known.contains(place))) {
                made.learned.push((id.clone(), path_of[place].clone()));
            }
        }
        made
    }
}
