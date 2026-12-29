//! Repeat things in the other lists where people would look for them first.

use std::collections::{HashMap, HashSet};
use std::future::Future;
use std::pin::Pin;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{
    in_batches, listed, many, number, numbered, parts, path_above, place, prompt, Model, Row, Shape,
};
use crate::branches::{below, repeated_in};
use crate::chance::Shuffler;
use crate::crowd;
use crate::described::Described;
use crate::desk::together;
use crate::effort::MenuSizer;
use crate::error::Result;
use crate::filing::ModelFiler;
use crate::items::{Entry, Id};
use crate::menu::Category;
use crate::misfits::misfits;

const SYSTEM: &str = prompt!("visitors");
const BATCH: usize = 40;
static SHAPE: Shape =
    Shape::new(|| parts([("people", many(parts([("person", number()), ("heading", number())])))]).into());

/// An entry's ID, and what someone who wants it says, without its name.
type Want = (Id, String);
/// The ID of a list for each entry.
type Ends = IndexMap<Id, Id>;
type Boxed<'a, T> = Pin<Box<dyn Future<Output = Result<T>> + Send + 'a>>;

/// Sends simulated visitors through a finished menu, and repeats a thing in the list where they end up.
///
/// A visitor sees headings and a sentence about what they want, never the thing's name or what is under
/// a heading. Where no visitor goes astray, the filer is asked whether people might look elsewhere too.
/// The visitors help people who browse, and the filer those who find something better than what they
/// asked for.
///
/// Then a thing goes into every other list that spares more steps than it costs. How many people look
/// in a list comes half from the visitors and half from the crowd, and `sizer` holds the costs. So
/// there is no limit to the homes of a thing, but the longer a list is, the more people must want the
/// thing there.
pub struct MoreHomes<'a> {
    pub write: &'a Model,
    /// The model that checks whether headings cover what is new under them.
    pub plan: &'a Model,
    pub filer: &'a ModelFiler,
    pub sizer: &'a MenuSizer,
    pub described: &'a Described,
}

impl MoreHomes<'_> {
    /// The same menu, with more homes for the things that people look for elsewhere.
    ///
    /// Each sentence about a thing gets a visitor. When both go astray, the thing goes where the first
    /// one looked, and to the other list if that pays.
    pub async fn add(&self, top: &Category) -> Result<Category> {
        let mut homes: IndexMap<Id, HashSet<Id>> = IndexMap::new();
        for category in top.categories() {
            for entry in category.listed() {
                homes.entry(entry.id.clone()).or_default().insert(category.id.clone());
            }
        }
        let said: IndexMap<&Id, Vec<String>> =
            homes.keys().map(|key| (key, self.described.about(key).sentences.clone())).collect();
        let most = said.values().map(Vec::len).max().unwrap_or(0);
        let rounds = (0..most).map(|n| {
            let wants = said.iter().filter_map(|(key, said)| Some(((*key).clone(), said.get(n)?.clone())));
            self.ends(top, wants.filter(|(_, said)| !said.is_empty()).collect(), Vec::new())
        });
        let ends = together(rounds).await?;
        let mut second: Ends = IndexMap::new();
        for (key, place) in ends.iter().flatten() {
            if homes[key].len() == 1 && !homes[key].contains(place) {
                second.entry(key.clone()).or_insert_with(|| place.clone());
            }
        }
        let settled = homes.iter().filter(|(_, places)| places.len() > 1).map(|(key, _)| key.clone());
        let settled = settled.chain(second.keys().cloned()).collect();
        second.extend(self.advised(top, settled, Vec::new()).await?);
        let more = second.into_iter().map(|(key, place)| (key, vec![place])).collect();
        self.paying(top, &repeated_in(top, &more), &ends).await
    }

    /// `top` with each thing also in the lists where that pays, the most wanted things first.
    async fn paying(&self, first: &Category, top: &Category, ends: &[Ends]) -> Result<Category> {
        let crowd = crowd::shares(self.write, first).await?;
        let categories = top.categories();
        let mut size: HashMap<&Id, usize> = categories.iter().map(|c| (&c.id, c.options.len())).collect();
        let holds: HashSet<(&Id, &Id)> =
            categories.iter().flat_map(|c| c.options.iter().map(|option| (&c.id, option.id()))).collect();
        let mut wishes: Vec<(f64, &Id, &Id)> = Vec::new();
        for (key, judged) in &crowd {
            let looked: Vec<&Id> = ends.iter().filter_map(|end| end.get(key)).collect();
            let mut share: IndexMap<&Id, f64> =
                judged.iter().map(|(place, part)| (place, part / 2.0)).collect();
            for place in &looked {
                *share.entry(place).or_default() += 1.0 / (2 * looked.len()) as f64;
            }
            let new = share.into_iter().filter(|(place, _)| !holds.contains(&(place, key)));
            wishes.extend(new.map(|(place, share)| (share, key, place)));
        }
        wishes.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| (b.1, b.2).cmp(&(a.1, a.2))));
        let mut more: IndexMap<Id, Vec<Id>> = IndexMap::new();
        for (share, key, place) in wishes {
            let size = size.get_mut(place).expect("a visitor ends up in a category of this menu");
            if self.sizer.pays(share, *size) {
                more.entry(key.clone()).or_default().push(place.clone());
                *size += 1;
            }
        }
        Ok(repeated_in(top, &more))
    }

    /// The ID of a second list for the things the filer sees one for, from the top down.
    fn advised<'a>(
        &'a self,
        menu: &'a Category,
        settled: HashSet<Id>,
        above: Vec<String>,
    ) -> Boxed<'a, Ends> {
        Box::pin(async move {
            let inside = headings(menu);
            if inside.is_empty() {
                return Ok(Ends::new());
            }
            let titles: Vec<String> = inside.iter().map(|heading| heading.title.clone()).collect();
            let mut home: HashMap<Id, usize> = HashMap::new();
            for (n, heading) in inside.iter().enumerate() {
                home.extend(heading.entries().into_iter().map(|entry| (entry.id.clone(), n)));
            }
            let all = inside.iter().flat_map(|heading| heading.entries());
            let free: Vec<Arc<Entry>> = all.filter(|entry| !settled.contains(&entry.id)).cloned().collect();
            let chosen = if free.is_empty() || inside.len() < 2 {
                HashMap::new()
            } else {
                self.filer.also(&titles, &free, &home, &above).await?
            };
            let arriving = |n: usize| {
                let chosen = &chosen;
                free.iter().filter(move |entry| chosen.get(&entry.id) == Some(&n)).cloned()
            };
            let groups: Vec<Vec<Arc<Entry>>> = (0..inside.len()).map(|n| arriving(n).collect()).collect();
            let wrong = misfits(self.plan, &titles, &groups, &above).await?;
            let settled: HashSet<Id> = settled.into_iter().chain(chosen.into_keys()).collect();

            // Where the arrivals go below each heading, and the second homes of what was there.
            let down = inside.iter().zip(&groups).enumerate().map(|(n, (heading, group))| {
                let path = below(&above, heading);
                let staying = group.iter().filter(|entry| !wrong.contains(&(n, entry.id.clone())));
                let wants = staying.filter_map(|entry| {
                    let about = self.described.about(&entry.id);
                    let said = about.sentences.iter().find(|said| !said.is_empty())?;
                    Some((entry.id.clone(), said.clone()))
                });
                let (wants, settled) = (wants.collect(), settled.clone());
                async move {
                    let mut placed = self.ends(heading, wants, path.clone()).await?;
                    placed.extend(self.advised(heading, settled, path).await?);
                    Ok(placed)
                }
            });
            Ok(together(down).await?.into_iter().flatten().collect())
        })
    }

    /// The ID of the list where each visitor ends up. Who opens nothing is left out.
    fn ends<'a>(&'a self, menu: &'a Category, wants: Vec<Want>, above: Vec<String>) -> Boxed<'a, Ends> {
        Box::pin(async move {
            if menu.is_list() {
                return Ok(wants.into_iter().map(|(key, _)| (key, menu.id.clone())).collect());
            }
            let inside = headings(menu);
            if inside.is_empty() || wants.is_empty() {
                return Ok(Ends::new());
            }
            let titles: Vec<String> = inside.iter().map(|heading| heading.title.clone()).collect();
            let opened = self.opened(&titles, &wants, &above).await?;
            let deeper = inside.iter().enumerate().map(|(n, heading)| {
                let went = wants.iter().filter(|(key, _)| opened.get(key) == Some(&n));
                self.ends(heading, went.cloned().collect(), below(&above, heading))
            });
            Ok(together(deeper).await?.into_iter().flatten().collect())
        })
    }

    /// The heading each one opens first. Those the model gave no answer for are left out.
    async fn opened(
        &self,
        titles: &[String],
        wants: &[Want],
        above: &[String],
    ) -> Result<IndexMap<Id, usize>> {
        let mut menu = path_above(above);
        menu.push("Headings:".into());
        menu.extend(listed(titles));
        menu.extend([String::new(), "People want:".into()]);
        let menu = &menu;
        let look = |batch: Vec<Want>| async move {
            let prompt = [&menu[..], &listed(batch.iter().map(|(_, said)| said))].concat().join("\n");
            let said = self.write.ask(SYSTEM, prompt, &SHAPE).await?;
            let rows = numbered(said.rows("people"), &batch, "person");
            let opened = rows.filter_map(|(row, (key, _))| {
                Some((key.clone(), place(row.number("heading"), titles.len())?))
            });
            Ok(opened.collect::<IndexMap<_, _>>())
        };
        // Mixed, so that things of one kind do not follow each other to one heading.
        let mut mixed = wants.to_vec();
        Shuffler::new(mixed.len()).shuffle(&mut mixed);
        in_batches(&mixed, BATCH, look).await
    }
}

/// The headings someone may open. Nobody opens "Other" on purpose.
fn headings(menu: &Category) -> Vec<&Arc<Category>> {
    menu.headings().filter(|heading| !heading.is_other()).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::described::Description;
    use crate::effort::EffortModel;
    use crate::toys::{listed_after, menu, with_model};
    use serde_json::json;

    /// The titles of the lists that hold a thing in the end, when its visitor opens the list with this
    /// number, and this many people in ten do so too.
    fn homes_of_a(visitor: i64, crowd: i64) -> Vec<String> {
        let reply = move |prompt: &str| {
            assert!(!prompt.contains(". other"));
            let rows = |about: &str| 1..=listed_after(prompt, about).len();
            if prompt.contains("People want:") {
                // A visitor tells what they want and never the name.
                assert!(prompt.contains("something to sit on") && !prompt.contains("a1"));
                let rows = rows("People want:").map(|n| json!({"person": n, "heading": visitor}));
                return Some(json!({"people": rows.collect::<Vec<_>>()}));
            }
            if prompt.contains("Lists:") {
                let rows = rows("Things:").map(|n| {
                    json!({"thing": n, "lists": [{"list": 1, "people": 10 - crowd}, {"list": 2, "people": crowd}]})
                });
                return Some(json!({"things": rows.collect::<Vec<_>>()}));
            }
            None
        };
        with_model(reply, |model| async move {
            let top = menu(&[
                ("Chairs", &["a1", "c2", "c3"]),
                ("Garden", &["g1", "g2", "g3"]),
                ("other", &["o1", "o2", "o3"]),
            ]);
            let said = Description { sentences: vec!["something to sit on".into()], ..Description::empty(0) };
            let by_id = [("a1".into(), Arc::new(said))].into();
            let described = Described { levels: vec![], words: IndexMap::new(), by_id };
            let filer = ModelFiler { write: model.clone(), plan: model.clone() };
            let sizer = MenuSizer::new(EffortModel::default());
            let homes = MoreHomes {
                write: &model,
                plan: &model,
                filer: &filer,
                sizer: &sizer,
                described: &described,
            };
            let top = homes.add(&top).await?;
            let having = top.categories().into_iter().filter(|c| c.listed().any(|entry| *entry.id == *"a1"));
            Ok(having.map(|category| category.title.clone()).collect())
        })
    }

    #[test]
    fn a_thing_is_repeated_where_its_reader_looked() {
        assert_eq!(homes_of_a(2, 0), ["Chairs", "Garden"]);
        assert_eq!(homes_of_a(1, 0), ["Chairs"]);
    }

    #[test]
    fn a_thing_stands_in_every_list_where_that_pays() {
        assert_eq!(homes_of_a(1, 5), ["Chairs", "Garden"]);
    }
}
