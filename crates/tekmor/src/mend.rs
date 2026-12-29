//! Repair a menu whose headings do not honestly cover what is under them.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{many, number, parts, path_above, place, prompt, words, Model, Row, Shape};
use crate::desk::both;
use crate::error::Result;
use crate::filing::Filed;
use crate::items::{Entry, Id};
use crate::language::repeated;
use crate::menu::{LARGEST_MENU, MIN_CATEGORY_SIZE};
use crate::misfits::misfits;
use crate::tree::TreeFiler;

const SYSTEM: &str = prompt!("mend");
/// New headings a full menu may still get. Without them, "Other" would take a line anyway.
const SPARE: usize = 2;
const ROUNDS: usize = 2;
/// Things shown for each heading, besides its misfits.
const SAMPLE: usize = 12;
const MOST_MISFITS: usize = 80;
static SHAPE: Shape = Shape::new(|| {
    let renamed = parts([("heading", number()), ("title", words())]);
    parts([("renamed", many(renamed)), ("new", many(words()))]).into()
});

/// One version of a menu, and everything people would not find or not expect where it is.
struct Draft {
    titles: Vec<String>,
    members: Vec<Vec<Arc<Entry>>>,
    /// Entries their heading does not cover.
    misfits: HashSet<Id>,
    /// Entries that the headings send people elsewhere for.
    strays: HashSet<Id>,
    /// Entries for which people would open none of the headings.
    lost: HashSet<Id>,
}

impl Draft {
    fn trouble(&self) -> usize {
        self.misfits.union(&self.strays).count()
    }
}

/// Better headings, what goes under each, and the few entries that fit under none.
pub struct Mended {
    pub titles: Vec<String>,
    pub members: Vec<Vec<Arc<Entry>>>,
    pub odd: Vec<Arc<Entry>>,
}

/// Renames headings, adds missing ones and moves entries, as long as that leaves less trouble.
///
/// A language model suggests the changes. Whether they are kept is decided by testing the whole menu
/// again: each entry is filed from the headings alone, and each heading is checked against its
/// contents. No entry is ever lost, and no category ends up with fewer than three.
pub struct Mender<'a> {
    pub model: &'a Model,
    pub filer: &'a TreeFiler,
    pub above: &'a [String],
}

impl Mender<'_> {
    /// `drawn` says where these headings send people for each entry. Without it, that is asked.
    pub async fn mend(
        &self,
        titles: Vec<String>,
        members: Vec<Vec<Arc<Entry>>>,
        drawn: Option<Filed>,
    ) -> Result<Mended> {
        let mut now = self.test(titles, members, drawn).await?;
        for _ in 0..ROUNDS {
            if now.misfits.is_empty() {
                break;
            }
            let headings = self.suggest(&now).await?;
            let mut better = self.tried(&now, &headings).await?;
            if better.trouble() >= now.trouble() && headings != now.titles {
                // The new headings did not help. Moving misfits under the old ones still might.
                better = self.tried(&now, &now.titles).await?;
            }
            if better.trouble() >= now.trouble() {
                break;
            }
            now = better;
        }
        let mut odd = Vec::new();
        let mut members = Vec::new();
        for group in now.members {
            let fits = |entry: &Arc<Entry>| !(now.misfits.contains(&entry.id) && now.lost.contains(&entry.id));
            if group.iter().filter(|entry| fits(entry)).count() < MIN_CATEGORY_SIZE {
                members.push(group);
                continue;
            }
            let (kept, homeless): (Vec<_>, Vec<_>) = group.into_iter().partition(fits);
            members.push(kept);
            odd.extend(homeless);
        }
        Ok(Mended { titles: now.titles, members, odd })
    }

    async fn test(
        &self,
        titles: Vec<String>,
        members: Vec<Vec<Arc<Entry>>>,
        drawn: Option<Filed>,
    ) -> Result<Draft> {
        let following = async {
            match drawn {
                Some(drawn) => Ok(drawn),
                None => self.filer.follow(&titles, &members.concat(), self.above).await,
            }
        };
        let (wrong, drawn) = both(misfits(self.model, &titles, &members, self.above), following).await?;
        let (mut strays, mut lost) = (HashSet::new(), HashSet::new());
        for (home, entry) in members.iter().enumerate().flat_map(|(n, group)| group.iter().map(move |e| (n, e))) {
            match drawn[&entry.id] {
                None => lost.insert(entry.id.clone()),
                Some(went) => went != home && strays.insert(entry.id.clone()),
            };
        }
        let misfits = wrong.into_iter().map(|(_, key)| key).collect();
        Ok(Draft { titles, members, misfits, strays, lost })
    }

    /// The headings to try: today's, some renamed, then new ones at the end.
    async fn suggest(&self, draft: &Draft) -> Result<Vec<String>> {
        let mut lines = path_above(self.above);
        let mut left = MOST_MISFITS;
        for (n, (title, group)) in draft.titles.iter().zip(&draft.members).enumerate() {
            let (bad, fits): (Vec<_>, Vec<_>) =
                group.iter().partition(|entry| draft.misfits.contains(&entry.id));
            let step = (fits.len() / SAMPLE).max(1);
            let some: Vec<String> =
                fits.iter().step_by(step).take(SAMPLE).map(|entry| entry.full()).collect();
            lines.push(format!("{}. {title} ({} things): {}", n + 1, group.len(), some.join("; ")));
            let bad = &bad[..bad.len().min(left)];
            left -= bad.len();
            lines.extend(bad.iter().map(|entry| format!("   misfit: {}", entry.full())));
        }
        let said = match self.model.ask(SYSTEM, lines.join("\n"), &SHAPE).await {
            Ok(said) => said,
            Err(error) if error.is_unusable_reply() => return Ok(draft.titles.clone()),
            Err(error) => return Err(error),
        };
        let mut headings = draft.titles.clone();
        for row in said.rows("renamed") {
            if let Some(at) = place(row.number("heading"), headings.len()) {
                self.put(&mut headings, at, row.text("title"));
            }
        }
        for title in said.texts("new") {
            if headings.len() < LARGEST_MENU + SPARE {
                let end = headings.len();
                self.put(&mut headings, end, title);
            }
        }
        Ok(headings)
    }

    /// Use a heading if it meets the rules and is not in this menu yet.
    fn put(&self, headings: &mut Vec<String>, place: usize, title: &str) {
        let title = self.model.language.tidy(title);
        if self.model.language.heading_problem(&title).is_some() {
            return;
        }
        let mut changed = headings.clone();
        changed.splice(place..(place + 1).min(headings.len()), [title]);
        if repeated(changed.iter().map(String::as_str)).is_empty() {
            *headings = changed;
        }
    }

    /// The menu with these headings, after moving what they would move.
    async fn tried(&self, draft: &Draft, headings: &[String]) -> Result<Draft> {
        let everything = draft.members.concat();
        let drawn = self.filer.follow(headings, &everything, self.above).await?;
        let old = draft.titles.len();
        let home: IndexMap<Id, usize> = (draft.members.iter().enumerate())
            .flat_map(|(n, group)| group.iter().map(move |entry| (entry.id.clone(), n)))
            .collect();
        let goes = |(key, &home): (&Id, &usize)| {
            let away = drawn[key].filter(|&n| n >= old || draft.misfits.contains(key));
            (key.clone(), away.unwrap_or(home))
        };
        let mut place: IndexMap<Id, usize> = home.iter().map(goes).collect();
        // A thing that is no better off where it went goes back, and so does one that left too few.
        let moved = groups(&everything, &place, headings.len());
        for (number, key) in misfits(self.model, headings, &moved, self.above).await? {
            if place[&key] == number {
                place[&key] = home[&key];
            }
        }
        keep_whole(&mut place, &home, headings.len(), old);
        let (mut titles, mut members, mut number) = (Vec::new(), Vec::new(), HashMap::new());
        for (n, group) in groups(&everything, &place, headings.len()).into_iter().enumerate() {
            if !group.is_empty() {
                number.insert(n, members.len());
                titles.push(headings[n].clone());
                members.push(group);
            }
        }
        let drawn = drawn.into_iter().map(|(key, n)| (key, n.and_then(|n| number.get(&n).copied())));
        self.test(titles, members, Some(drawn.collect())).await
    }
}

fn groups(entries: &[Arc<Entry>], place: &IndexMap<Id, usize>, count: usize) -> Vec<Vec<Arc<Entry>>> {
    let mut groups = vec![Vec::new(); count];
    for entry in entries {
        groups[place[&entry.id]].push(entry.clone());
    }
    groups
}

/// Undo moves until every category has three things. New ones that fall short disappear.
fn keep_whole(place: &mut IndexMap<Id, usize>, home: &IndexMap<Id, usize>, count: usize, old: usize) {
    loop {
        let mut size = vec![0; count];
        place.values().for_each(|&number| size[number] += 1);
        let short = |n: usize| size[n] < MIN_CATEGORY_SIZE && (n < old || size[n] > 0);
        let mut settled = true;
        for (key, number) in place.iter_mut() {
            if *number != home[key] && (short(*number) || short(home[key])) {
                *number = home[key];
                settled = false;
            }
        }
        if settled {
            return;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn moves_that_leave_too_few_are_undone() {
        let home: IndexMap<Id, usize> =
            (0..7).map(|n| (n.to_string().into(), usize::from(n > 3))).collect();
        let mut place = home.clone();
        place["0"] = 1;
        place["4"] = 2;
        keep_whole(&mut place, &home, 3, 2);
        assert_eq!((place["0"], place["4"]), (1, 1));
        place["1"] = 1;
        keep_whole(&mut place, &home, 3, 2);
        assert_eq!(place, home);
    }
}
