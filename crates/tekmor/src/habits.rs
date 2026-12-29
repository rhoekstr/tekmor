//! More homes for popular things that many people first look for somewhere else.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::branches::places;
use crate::effort::EffortModel;
use crate::items::Id;
use crate::menu::{Category, Choice, MIN_CATEGORY_SIZE};
use crate::tuning::Tuning;
use crate::visits::Visit;

/// How many standard errors to allow for luck. This many is 95% sure.
const CERTAINTY: f64 = 1.96;

/// An entry that people have earned better homes for.
#[derive(Clone, Debug, PartialEq)]
pub struct Move {
    pub entry: Id,
    /// The categories to add it to, the one where most people look first.
    pub to: Vec<Id>,
    /// The categories it leaves, because hardly anyone looks there.
    pub out_of: Vec<Id>,
}

/// How many people did each thing, the first seen first.
type Count = IndexMap<Id, usize>;

/// What the visits say should stand somewhere else as well, or instead.
///
/// How the menu was organized stands unless the evidence against it is more than luck. So an entry
/// gets a home where people look only when all of this holds:
///
/// - It is popular: at least `tuning.people` people browsed to it, those who went straight to it
///   included.
/// - The habit is real: even at the low end of what the visits allow, `tuning.share` of those people
///   looked in the same other category first.
/// - It pays: the steps it saves them outweigh one more line for everyone who opens that category.
///
/// There is no limit to the homes of an entry. One that gets a new home gives up those of several where
/// fewer than `tuning.share` of the people look.
pub fn moves(top: &Category, visits: &[Arc<Visit>], effort: &EffortModel, tuning: &Tuning) -> Vec<Move> {
    let homes = places(top);
    let (opened, first) = looks(top, &homes, visits);
    let mut left: HashMap<&Id, usize> =
        top.categories().iter().map(|category| (&category.id, category.options.len())).collect();
    let mut found = Vec::new();
    for (entry, looks) in first {
        let total: usize = looks.values().sum();
        if total < tuning.people {
            continue;
        }
        let now = &homes[&entry];
        let wrong_turn = effort.back_cost() + effort.opening(now[0].options.len());
        let mut common: Vec<(&Id, usize)> = looks.iter().map(|(place, &people)| (place, people)).collect();
        common.sort_by_key(|(_, count)| std::cmp::Reverse(*count));
        let to: Vec<Id> = common
            .into_iter()
            .filter(|(place, people)| {
                now.iter().all(|home| home.id != **place)
                    && at_least(*people, total) >= tuning.share
                    && *people as f64 * wrong_turn
                        > opened.get(*place).copied().unwrap_or(0) as f64 * effort.read_cost
            })
            .map(|(place, _)| place.clone())
            .collect();
        if to.is_empty() {
            continue;
        }
        let mut out_of = Vec::new();
        for home in now.iter().filter(|_| now.len() > 1) {
            let here = looks.get(&home.id).copied().unwrap_or(0) as f64;
            let left = left.get_mut(&home.id).expect("a home is a category of this menu");
            if here < tuning.share * total as f64 && *left > MIN_CATEGORY_SIZE {
                *left -= 1;
                out_of.push(home.id.clone());
            }
        }
        found.push(Move { entry, to, out_of });
    }
    found
}

/// How many people opened each category, and for each entry where they looked first.
fn looks(
    top: &Category,
    homes: &IndexMap<Id, Vec<&Category>>,
    visits: &[Arc<Visit>],
) -> (Count, BTreeMap<Id, Count>) {
    let shelves = shelves(top);
    let entry_of = top.by_item();
    let (mut opened, mut first) = (Count::new(), BTreeMap::<Id, Count>::new());
    for visit in visits {
        let passed: Vec<&Id> = visit.chosen.iter().filter(|key| shelves.contains(key)).collect();
        for key in passed.iter().collect::<HashSet<_>>() {
            *opened.entry((**key).clone()).or_default() += 1;
        }
        let Some(entry) = visit.found.as_ref().and_then(|found| entry_of.get(found)) else { continue };
        let at_home = |key: &Id| homes[&entry.id].iter().any(|home| home.id == *key);
        // People pass through a menu that holds other menus, so one tells something only when they
        // opened nothing else.
        let looked = passed.first().copied().or_else(|| visit.chosen.iter().find(|key| at_home(key)));
        let own = |key: &Id| Some(key) == visit.found.as_ref() || *key == entry.id;
        let straight = !visit.chosen.is_empty() && visit.chosen.iter().all(own);
        let place = match looked {
            Some(place) => place,
            // It stands in the first menu, so nothing had to be opened to get there.
            None if straight && at_home(&top.id) && visit.context.is_none() => &top.id,
            None => continue,
        };
        *first.entry(entry.id.clone()).or_default().entry(place.clone()).or_default() += 1;
    }
    (opened, first)
}

/// The lowest share that this many out of `total` still allows (Wilson's lower bound).
fn at_least(count: usize, total: usize) -> f64 {
    let (z, total) = (CERTAINTY, total as f64);
    let share = count as f64 / total;
    let spread = z * (share * (1.0 - share) / total + z * z / (4.0 * total * total)).sqrt();
    (share + z * z / (2.0 * total) - spread) / (1.0 + z * z / total)
}

/// The same menu after these moves.
pub fn give(top: &Category, moves: &[Move]) -> Category {
    let entries = top.by_id();
    let mut arriving: HashMap<&Id, Vec<Choice>> = HashMap::new();
    let mut leaving: HashSet<(&Id, &Id)> = HashSet::new();
    for one in moves {
        for place in &one.to {
            arriving.entry(place).or_default().push(entries[&one.entry].clone().into());
        }
        leaving.extend(one.out_of.iter().map(|place| (place, &one.entry)));
    }
    fn rebuilt(
        category: &Category,
        arriving: &HashMap<&Id, Vec<Choice>>,
        leaving: &HashSet<(&Id, &Id)>,
    ) -> Category {
        let staying = category.options.iter().filter(|o| !leaving.contains(&(&category.id, o.id())));
        let inside = staying.map(|option| match option {
            Choice::Category(inside) => rebuilt(inside, arriving, leaving).into(),
            Choice::Entry(_) => option.clone(),
        });
        let new = arriving.get(&category.id).into_iter().flatten().cloned();
        category.with(inside.chain(new).collect())
    }
    rebuilt(top, &arriving, &leaving)
}

/// The categories at the end of a branch.
///
/// One that also holds other categories says nothing, because people pass through it on their way.
fn shelves(top: &Category) -> HashSet<&Id> {
    let below = top.categories().into_iter().skip(1);
    below.filter(|category| category.is_list()).map(|category| &category.id).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::menu;

    fn went(chosen: &[&str], found: &str) -> Arc<Visit> {
        Arc::new(Visit::new(chosen.iter().map(|&key| key.into()).collect(), Some(found.into()), None))
    }

    #[test]
    fn a_popular_thing_gets_a_home_where_people_look_first() {
        let top = menu(&[("a", &["1", "2", "3", "4"]), ("b", &["5", "6", "7"])]);
        let mut visits = vec![went(&["menu:b", "menu:a"], "1"); 15];
        visits.extend(vec![went(&["menu:a"], "1"); 10]);
        let learn = |visits: &[Arc<Visit>]| moves(&top, visits, &EffortModel::default(), &Tuning::default());
        let found = learn(&visits);
        assert_eq!(found, [Move { entry: "1".into(), to: vec!["menu:b".into()], out_of: vec![] }]);
        assert!(learn(&visits[..19]).is_empty());
        let after = give(&top, &found);
        assert_eq!(after.categories()[2].options.len(), 4);
        assert_eq!(after.distinct().len(), 7);
    }

    #[test]
    fn luck_is_not_enough() {
        assert!(at_least(3, 25) < 0.1 && at_least(6, 25) > 0.1);
    }

    #[test]
    fn a_home_where_hardly_anyone_looks_makes_way_for_a_better_one() {
        let top =
            menu(&[("a", &["1", "2", "3", "4"]), ("b", &["5", "6", "7"]), ("c", &["1", "8", "9", "10"])]);
        let mut visits = vec![went(&["menu:b", "menu:a"], "1"); 20];
        visits.extend(vec![went(&["menu:a"], "1"); 20]);
        let found = moves(&top, &visits, &EffortModel::default(), &Tuning::default());
        assert_eq!(
            found,
            [Move { entry: "1".into(), to: vec!["menu:b".into()], out_of: vec!["menu:c".into()] }]
        );
        // It stays when the list would be left with fewer than three.
        let small = menu(&[("a", &["1", "2", "3", "4"]), ("b", &["5", "6", "7"]), ("c", &["1", "8", "9"])]);
        let found = moves(&small, &visits, &EffortModel::default(), &Tuning::default());
        assert!(found.iter().all(|one| one.out_of.is_empty()), "{found:?}");
    }

    #[test]
    fn a_search_or_a_scattered_crowd_changes_nothing() {
        let names: Vec<String> = (0..20).map(|n| format!("x{n}")).collect();
        let lists: Vec<(&str, &[&str])> = names.iter().map(|name| (&**name, &["5", "6", "7"][..])).collect();
        let top = menu(&[&[("a", &["1", "2", "3", "4"][..])], &lists[..]].concat());
        let search = vec![went(&[], "1"); 40];
        let scattered: Vec<_> = names
            .iter()
            .map(|name| went(&[&format!("menu:{name}"), "menu:a"], "1"))
            .chain(vec![went(&["menu:a"], "1"); 20])
            .collect();
        for visits in [search, scattered] {
            let found = moves(&top, &visits, &EffortModel::default(), &Tuning::default());
            assert!(found.iter().all(|one| *one.entry != *"1"), "{found:?}");
        }
    }
}
