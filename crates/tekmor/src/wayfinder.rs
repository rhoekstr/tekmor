//! Find out which other ways people look in a catalog.
//!
//! Which of them people really start from differs by catalog, so a model judges that. Code checks that a
//! way narrows things down, and visits correct the judgement.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{many, number, numbered, parts, prompt, words, yes_or_no, Model, Row, Shape};
use crate::chance::Shuffler;
use crate::described::Described;
use crate::desk::together;
use crate::error::Result;
use crate::evidence::Evidence;
use crate::items::Item;
use crate::language::{repeated, Language};
use crate::menu::{Category, LARGEST_MENU, MIN_CATEGORY_SIZE};
use crate::text::{self, folded};
use crate::tuning::Tuning;
use crate::ways::{raw, sources_of, Way, FIELD, LEVEL};

const ASK: &str = prompt!("ways");
const OWNED: &str = " (recorded by the owner)";
/// One guess at a number is shaky, so this is asked a few times, in another order each time.
const ASKED: usize = 3;
/// The share of a way that no model could judge.
const UNASKED: f64 = 0.25;
static SHAPE: Shape = Shape::new(|| {
    let way = [("way", number()), ("people", number()), ("title", words()), ("by_name", yes_or_no())];
    parts([("ways", many(parts(way)))]).into()
});

/// What a model says about one way: how many start from it, and what to call it.
#[derive(Clone)]
struct Judgement {
    share: f64,
    title: String,
    by_name: bool,
}

/// How many things have each value, the first seen first.
type Values = IndexMap<String, usize>;

/// Finds the ways people look in a catalog.
pub struct WayFinder<'a> {
    pub model: Option<&'a Model>,
    pub language: &'a Language,
    pub tuning: &'a Tuning,
    pub items: &'a [Arc<Item>],
    pub described: Option<&'a Described>,
    /// Fields that are no way of their own.
    pub aside: &'a [String],
}

impl WayFinder<'_> {
    /// The ways to add beside the main menu, the most used first.
    ///
    /// When no model answers, the `known` ways stay, with headings for what the catalog holds now.
    /// `evidence` says how people really looked, and the more of it there is, the less the first
    /// judgement counts. `searches` are shown to the model: what was typed, and what was opened.
    pub async fn find(
        &self,
        top: &Category,
        known: &[Way],
        evidence: Option<&Evidence>,
        searches: &[(String, String)],
    ) -> Result<Vec<Way>> {
        let language = self.language;
        let size = top.by_id().len();
        let mut values: IndexMap<String, Values> = IndexMap::new();
        for source in sources_of(self.items, self.described, self.aside) {
            let mut count = Values::new();
            for value in raw(&source, self.items, self.described, language).into_values() {
                *count.entry(value).or_default() += 1;
            }
            if narrows(&count, size) {
                values.insert(source, count);
            }
        }
        let mut judged = match self.model {
            Some(model) if !values.is_empty() => self.judge(model, top, &values, searches).await?,
            _ => HashMap::new(),
        };
        if judged.is_empty() && !known.is_empty() {
            let before =
                |way: &Way| Judgement { share: way.judged, title: way.title.clone(), by_name: way.by_name };
            judged = known.iter().map(|way| (way.source.clone(), before(way))).collect();
        } else if self.model.is_none() {
            let unasked = Judgement { share: UNASKED, title: String::new(), by_name: true };
            let fields = values.keys().filter(|source| source.starts_with(FIELD));
            judged = fields.map(|source| (source.clone(), unasked.clone())).collect();
        }
        let own: HashMap<&String, String> =
            values.keys().map(|source| (source, self.own_title(source))).collect();
        let taken: HashSet<String> = top.headings().map(|heading| folded(&heading.title)).collect();
        let mut ways = Vec::new();
        for (source, count) in &values {
            let said = judged.remove(source).unwrap_or_else(|| Judgement {
                share: 0.0,
                title: String::new(),
                by_name: source.starts_with(FIELD),
            });
            let share = match evidence {
                Some(evidence) => evidence.settle(source, said.share, self.tuning.guess),
                None => said.share,
            };
            if share < self.tuning.way {
                continue;
            }
            let breaks = |title: &str| language.heading_problem(title).is_some();
            let mut title = said.title;
            if title.is_empty()
                || taken.contains(&folded(&title))
                || (breaks(&title) && !breaks(&own[source]))
            {
                title = own[source].clone();
            }
            ways.push(Way {
                title,
                source: source.clone(),
                share,
                headings: headings(count, said.by_name),
                by_name: said.by_name,
                judged: said.share,
                menus: Vec::new(),
            });
        }
        ways.sort_by(|a, b| b.share.total_cmp(&a.share).then_with(|| a.source.cmp(&b.source)));
        let mut ways = told_apart(ways, &own);
        // An owner's own name for a field may be long, but one such as "_" leaves no heading at all.
        // What a model wrote must keep every rule.
        ways.retain(|way| {
            (!way.title.is_empty() && way.source.starts_with(FIELD))
                || language.heading_problem(&way.title).is_none()
        });
        Ok(ways)
    }

    /// The average of several answers, with the first title that can be used.
    async fn judge(
        &self,
        model: &Model,
        top: &Category,
        values: &IndexMap<String, Values>,
        searches: &[(String, String)],
    ) -> Result<HashMap<String, Judgement>> {
        let turns = (0..ASKED).map(|turn| {
            let mut order: Vec<&String> = values.keys().collect();
            Shuffler::new(turn).shuffle(&mut order);
            self.ask(model, top, order, values, searches)
        });
        let mut answers: HashMap<String, Vec<Judgement>> = HashMap::new();
        for (source, said) in together(turns).await?.into_iter().flatten() {
            answers.entry(source).or_default().push(said);
        }
        let average = |said: Vec<Judgement>| {
            let share = said.iter().map(|one| one.share).sum::<f64>() / said.len() as f64;
            let good = said.iter().find(|one| self.language.heading_problem(&one.title).is_none());
            Judgement { share, ..good.unwrap_or(&said[said.len() - 1]).clone() }
        };
        Ok(answers.into_iter().map(|(source, said)| (source, average(said))).collect())
    }

    async fn ask(
        &self,
        model: &Model,
        top: &Category,
        sources: Vec<&String>,
        values: &IndexMap<String, Values>,
        searches: &[(String, String)],
    ) -> Result<Vec<(String, Judgement)>> {
        let entries = top.distinct();
        let mut lines = vec!["Some things in the catalog:".to_owned()];
        let sample = Shuffler::new(1).sample(&entries, 40);
        lines.extend(sample.iter().map(|entry| format!("- {}", text::start(&entry.full(), 90))));
        let headings: Vec<&str> = top.headings().map(|heading| heading.title.as_str()).collect();
        lines.extend([String::new(), "Ways:".into()]);
        lines.push(format!("1. The kind of thing it is. Headings: {}", headings.join("; ")));
        for (n, source) in sources.iter().enumerate() {
            let count = &values[*source];
            let share = |n: usize| text::percent(n as f64 / entries.len() as f64);
            let common: Vec<String> =
                most_common(count).take(15).map(|(value, n)| format!("{value} ({})", share(n))).collect();
            lines.push(format!(
                "{}. {}. {} values, most common: {}",
                n + 2,
                self.shown_name(source),
                count.len(),
                common.join("; ")
            ));
        }
        if !searches.is_empty() {
            lines.extend([String::new(), "What people here really typed, and what they then opened:".into()]);
            lines.extend(searches.iter().map(|(typed, opened)| {
                format!("- {} -> {}", text::start(typed, 60), text::start(opened, 90))
            }));
        }
        let said = match model.ask(ASK, lines.join("\n"), &SHAPE).await {
            Ok(said) => said,
            Err(error) if error.is_unusable_reply() => return Ok(Vec::new()),
            Err(error) => return Err(error),
        };
        let rows = said.rows("ways");
        let people = |row: &serde_json::Value| row.number("people").max(0) as f64;
        let total = rows.iter().map(people).sum::<f64>().max(1.0);
        // The first way in the prompt is the main menu, which is no way to add.
        let ways: Vec<Option<&String>> = [None].into_iter().chain(sources.into_iter().map(Some)).collect();
        let judged = numbered(rows, &ways, "way").filter_map(|(row, source)| {
            let title = Some(self.language.tidy(row.text("title"))).filter(|title| !title.is_empty())?;
            let said = Judgement { share: people(row) / total, title, by_name: row.yes("by_name") };
            Some(((*source)?.clone(), said))
        });
        Ok(judged.collect())
    }

    /// What a model gets to see. It is told when the values are the owner's own.
    fn shown_name(&self, source: &str) -> String {
        match source.strip_prefix(FIELD) {
            Some(field) => format!("{}{OWNED}", text::on_one_line(field)),
            None => self.level_name(source),
        }
    }

    fn level_name(&self, source: &str) -> String {
        let level = source.strip_prefix(LEVEL).and_then(|n| n.parse::<usize>().ok());
        let level = level.and_then(|n| self.described?.levels.get(n));
        level.map_or_else(String::new, |level| level.name.clone())
    }

    /// The name as a heading, for when the model gave none that can be used.
    fn own_title(&self, source: &str) -> String {
        let name = source.strip_prefix(FIELD).map_or_else(|| self.level_name(source), str::to_owned);
        let spaced = name.replace('_', " ");
        let words: Vec<String> = text::words(&spaced).map(text::capitalized).collect();
        self.language.tidy(&words.join(" "))
    }
}

/// The values by how many things have them, the most first and equal ones as they came.
fn most_common(values: &Values) -> impl Iterator<Item = (&String, usize)> {
    let mut order: Vec<(&String, usize)> = values.iter().map(|(value, &count)| (value, count)).collect();
    order.sort_by_key(|(_, count)| std::cmp::Reverse(*count));
    order.into_iter()
}

/// The same ways, where those that were given one title go by the names they came with.
fn told_apart(mut ways: Vec<Way>, own: &HashMap<&String, String>) -> Vec<Way> {
    // A name can be the title of yet another way, which then needs its own name too.
    for _ in 0..ways.len() {
        let twice = repeated(ways.iter().map(|way| way.title.as_str()));
        for way in ways.iter_mut().filter(|way| twice.contains(&folded(&way.title))) {
            way.title = own[&way.source].clone();
        }
    }
    let mut seen = HashSet::new();
    ways.retain(|way| seen.insert(folded(&way.title)));
    ways
}

fn headings(values: &Values, by_name: bool) -> Vec<String> {
    let shared = most_common(values).filter(|(_, count)| *count >= MIN_CATEGORY_SIZE);
    // An alphabet can be any length. Other headings must fit in one menu.
    let most = if by_name { usize::MAX } else { LARGEST_MENU };
    let mut kept: Vec<String> = shared.take(most).map(|(value, _)| value.clone()).collect();
    kept.sort_by_cached_key(|value| folded(value));
    kept
}

/// Whether most things have a value, and no single one holds most of them.
fn narrows(values: &Values, size: usize) -> bool {
    let shared: Vec<usize> = values.values().copied().filter(|&n| n >= MIN_CATEGORY_SIZE).collect();
    let largest = shared.iter().max().copied().unwrap_or(0);
    shared.len() >= MIN_CATEGORY_SIZE && 2 * values.values().sum::<usize>() >= size && 2 * largest <= size
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{item, menu, with_model};
    use serde_json::json;

    /// The title and share of each way, when the model says this about the maker of things.
    fn found(reply: Option<(&'static str, i64)>, known: Vec<Way>) -> Vec<(String, f64)> {
        let say = move |prompt: &str| {
            let (title, people) = reply?;
            let line = prompt.lines().find(|line| line.contains(". maker"))?;
            let number: i64 = line.split_once('.')?.0.parse().ok()?;
            // A field with another value for everything narrows nothing down.
            assert!(!prompt.contains(". serial"));
            let row =
                |way, title, people| json!({"way": way, "title": title, "people": people, "by_name": true});
            Some(json!({"ways": [row(1, "Kinds", 100 - people), row(number, title, people)]}))
        };
        with_model(say, move |model| async move {
            let ids: Vec<String> = (0..30).map(|n| format!("t{n}")).collect();
            let made = |(n, id): (usize, &String)| {
                let fields = [("maker", format!("Maker {}", n % 5)), ("serial", format!("s{n}"))];
                Arc::new(Item { fields: fields.map(|(k, v)| (k.to_owned(), v)).into(), ..item(id) })
            };
            let items: Vec<_> = ids.iter().enumerate().map(made).collect();
            let ids: Vec<&str> = ids.iter().map(String::as_str).collect();
            let top = menu(&[("Tools", &ids[..15]), ("Toys", &ids[15..])]);
            let (language, tuning) = (Language::default(), Tuning::default());
            let finder = WayFinder {
                model: Some(&model),
                language: &language,
                tuning: &tuning,
                items: &items,
                described: None,
                aside: &[],
            };
            let ways = finder.find(&top, &known, None, &[]).await?;
            Ok(ways.into_iter().map(|way| (way.title, way.share)).collect())
        })
    }

    fn known() -> Way {
        Way {
            title: "Makers".into(),
            source: "field:maker".into(),
            share: 0.9,
            headings: vec![],
            by_name: true,
            judged: 0.4,
            menus: vec![],
        }
    }

    #[test]
    fn the_model_says_which_ways_people_look() {
        assert_eq!(found(Some(("Brands", 30)), vec![]), [("Brands".to_owned(), 0.3)]);
        assert_eq!(found(Some(("Brands", 1)), vec![]), []);
    }

    #[test]
    fn a_title_that_cannot_be_used_gives_way_to_the_name_of_the_field() {
        assert_eq!(found(Some(("Who made it and where", 30)), vec![])[0].0, "Maker");
        assert_eq!(found(Some(("Tools", 30)), vec![])[0].0, "Maker");
    }

    #[test]
    fn without_an_answer_the_known_ways_stay() {
        assert_eq!(found(None, vec![]), []);
        assert_eq!(found(None, vec![known()]), [("Makers".to_owned(), 0.4)]);
    }
}
