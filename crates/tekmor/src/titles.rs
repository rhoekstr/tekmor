//! Write the headings of a menu. Every titler sees all the siblings at once.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{many, number, parts, path_above, prompt, words, Model, Row, Shape};
use crate::chance::Shuffler;
use crate::embed::Embedder;
use crate::error::Result;
use crate::items::{Entry, Id};
use crate::language::{repeated, Language};
use crate::text::{self, capitalized, folded};
use crate::vectors::ranked;

type Groups = [Vec<Arc<Entry>>];

/// An entry, the category that holds it, and the category its title made someone open.
pub type Stray = (Arc<Entry>, usize, usize);

/// Headings without a language model: the two words that best set each category apart.
///
/// They come from the names, or from the descriptions when names say little about what things are, as
/// with films. `drafts` that are not empty are kept, and no other heading repeats them.
pub fn titles_from_examples(language: &Language, siblings: &Groups, drafts: &[String]) -> Vec<String> {
    let mut titles = if drafts.is_empty() { vec![String::new(); siblings.len()] } else { drafts.to_vec() };
    let mut used: HashSet<String> =
        titles.iter().filter(|title| !title.is_empty()).map(|title| folded(title)).collect();
    for (number, (group, telling)) in siblings.iter().zip(telling_words(siblings, language)).enumerate() {
        if !titles[number].is_empty() {
            continue;
        }
        let telling: Vec<String> = telling.iter().map(|word| capitalized(word)).collect();
        let pairs = telling
            .iter()
            .enumerate()
            .flat_map(|(n, b)| telling[..n].iter().map(move |a| format!("{a} & {b}")));
        let choices = pairs.chain(telling.iter().cloned());
        let mut free = choices
            .filter(|title| !used.contains(&folded(title)) && language.heading_problem(title).is_none());
        let title =
            free.next().or_else(|| own_name(language, &group[0]).filter(|own| !used.contains(&folded(own))));
        let title = title.unwrap_or_else(|| {
            let numbers = (number + 1..).map(|n| language.group.replace("{}", &n.to_string()));
            numbers.into_iter().find(|title| !used.contains(&folded(title))).unwrap_or_default()
        });
        used.insert(folded(&title));
        titles[number] = title;
    }
    titles
}

/// The start of a thing's name as a heading. One such as "Li, Bo" is no list, and says more than a
/// number would.
fn own_name(language: &Language, entry: &Entry) -> Option<String> {
    let some: Vec<&str> = text::words(&entry.name).take(language.heading_words).collect();
    let own = text::start(&some.join(" "), language.heading_letters).trim_matches([' ', ',']).to_owned();
    let problem = language.heading_problem(&own);
    problem.is_none_or(|problem| problem == "is a list").then_some(own)
}

/// Words common in one group and rare in the others, the best five first.
///
/// In descriptions, names of people and places are left out.
fn telling_words(siblings: &Groups, language: &Language) -> Vec<Vec<String>> {
    let described = siblings.iter().flatten().any(|entry| !entry.hint.is_empty());
    let mut everywhere: HashMap<String, usize> = HashMap::new();
    let uses: Vec<HashMap<String, usize>> = siblings
        .iter()
        .map(|group| {
            let mut uses = HashMap::new();
            for entry in group {
                let found = if described {
                    common_words(&entry.text, language)
                } else {
                    name_words(&entry.name, language)
                };
                for word in found {
                    *everywhere.entry(word.clone()).or_default() += 1;
                    *uses.entry(word).or_default() += 1;
                }
            }
            uses
        })
        .collect();
    let total: usize = siblings.iter().map(Vec::len).sum();
    let telling = |(group, uses): (&Vec<Arc<Entry>>, HashMap<String, usize>)| {
        let size = group.len();
        let weight = |word: &str, count: usize| {
            let here = count as f64 / size as f64;
            let elsewhere = (everywhere[word] - count + 1) as f64 / (total - size + 1) as f64;
            here * (here / elsewhere).max(1e-9).ln()
        };
        let mut words: Vec<(f64, String)> =
            uses.into_iter().map(|(word, count)| (weight(&word, count), word)).collect();
        words.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        words.into_iter().take(5).map(|(_, word)| word).collect()
    };
    siblings.iter().zip(uses).map(telling).collect()
}

/// Words of four letters or more in lower case, once each, without the words that say nothing.
fn common_words(text: &str, language: &Language) -> HashSet<String> {
    let in_word = |c: char| text::is_alphanumeric(c) || text::is_in_word(c) || c == '_';
    let mut found = HashSet::new();
    let mut before = ' ';
    for piece in text.split_inclusive(|c| !in_word(c)) {
        let word = piece.trim_end_matches(|c| !in_word(c));
        let plain = word.chars().all(text::is_in_word) && text::length(word) >= 4;
        if plain && before != '.' && word.to_lowercase() == word && !language.small.contains(word) {
            found.insert(word.to_owned());
        }
        before = piece.chars().next_back().unwrap_or(' ');
    }
    found
}

/// Runs of three letters or more, once each, without the words that say nothing.
fn name_words(name: &str, language: &Language) -> HashSet<String> {
    let lower = name.to_lowercase();
    let runs = lower.split(|c| !text::is_in_word(c)).filter(|run| text::length(run) >= 3);
    runs.filter(|run| !language.small.contains(*run)).map(str::to_owned).collect()
}

const SYSTEM: &str = prompt!("titles");
const TRIES: usize = 3;
const MOST_STRAYS: usize = 60;
/// Things shown for each category.
const SAMPLE: usize = 25;
/// Things from other categories shown with it, because they are easily confused.
const NEAR: usize = 5;
static SHAPE: Shape =
    Shape::new(|| parts([("titles", many(parts([("category", number()), ("title", words())])))]).into());

/// Headings from a language model, which reads a whole menu at a time.
#[derive(Clone)]
pub struct ModelTitler {
    pub model: Model,
    pub embedder: Arc<Embedder>,
    /// Each entry's descriptors.
    pub levels: Arc<HashMap<Id, Vec<String>>>,
}

impl ModelTitler {
    /// One title for each group of entries, in the same order.
    ///
    /// `drafts` are earlier titles, and `strays` the entries that those titles sent astray. `above`
    /// holds the headings that lead to this menu.
    pub async fn titles(
        &self,
        siblings: &Groups,
        drafts: &[String],
        strays: &[Stray],
        above: &[String],
    ) -> Result<Vec<String>> {
        let mut lines = path_above(above);
        let near = self.confusable(siblings).await?;
        for (n, (group, near)) in siblings.iter().zip(near).enumerate() {
            lines.push(format!("Category {} ({} things):", n + 1, group.len()));
            if let Some(draft) = drafts.get(n) {
                lines.push(format!("Earlier heading: {draft}"));
            }
            let telling = self.telling(group, siblings);
            if !telling.is_empty() {
                lines.push(format!("Described as: {telling}"));
            }
            let shown =
                if group.len() > SAMPLE { Shuffler::new(n + 1).sample(group, SAMPLE) } else { group.clone() };
            lines.extend(shown.iter().map(|entry| format!("- {}", entry.full())));
            if !near.is_empty() {
                lines.push(format!("Easily confused, but in a neighbor: {near}"));
            }
            lines.push(String::new());
        }
        if !strays.is_empty() {
            lines.push("Sent to the wrong category by the earlier headings:".into());
            lines.extend(strays.iter().take(MOST_STRAYS).map(|(entry, home, went)| {
                format!("- {}: is in {}, people opened {}", entry.full(), home + 1, went + 1)
            }));
        }
        let language = &self.model.language;
        Ok(match self.write(&lines, siblings.len()).await? {
            None if !drafts.is_empty() => drafts.to_vec(),
            Some(titles) if titles.iter().all(|title| !title.is_empty()) => titles,
            titles => titles_from_examples(language, siblings, &titles.unwrap_or_default()),
        })
    }

    /// Ask until every heading is short, plain and used once. Those that never are stay empty.
    async fn write(&self, lines: &[String], count: usize) -> Result<Option<Vec<String>>> {
        let language = &self.model.language;
        let mut kept = vec![String::new(); count];
        let mut bad: Vec<String> = Vec::new();
        for attempt in 0..TRIES {
            let mut lines = lines.to_vec();
            if !bad.is_empty() {
                let again = "These headings cannot be used. Write new ones for these categories only:";
                lines.push(again.into());
                lines.append(&mut bad);
                let used: Vec<&str> =
                    kept.iter().map(String::as_str).filter(|title| !title.is_empty()).collect();
                lines.push(format!("Already used in this menu: {}", used.join("; ")));
            }
            let said = match self.model.ask(SYSTEM, lines.join("\n"), &SHAPE).await {
                Ok(said) => said,
                Err(error) if error.is_unusable_reply() => return Ok((attempt > 0).then_some(kept)),
                Err(error) => return Err(error),
            };
            let mut drafts: HashMap<usize, String> = HashMap::new();
            for row in said.rows("titles") {
                let place = crate::asking::place(row.number("category"), count);
                if let Some(place) = place.filter(|&place| kept[place].is_empty()) {
                    drafts.insert(place, language.tidy(row.text("title")));
                }
            }
            let twice = repeated(kept.iter().chain(drafts.values()).map(String::as_str));
            for (number, title) in kept.iter_mut().enumerate().filter(|(_, title)| title.is_empty()) {
                let draft = drafts.remove(&number).unwrap_or_default();
                let problem = language.heading_problem(&draft);
                let problem =
                    problem.or_else(|| twice.contains(&folded(&draft)).then(|| "is used twice".into()));
                match problem {
                    Some(problem) => bad.push(format!("- Category {}: \"{draft}\" {problem}", number + 1)),
                    None => *title = draft,
                }
            }
            if bad.is_empty() {
                break;
            }
        }
        Ok(Some(kept))
    }

    /// The descriptors that are common here and rarer in the rest of the menu.
    fn telling(&self, group: &[Arc<Entry>], siblings: &Groups) -> String {
        if self.levels.is_empty() {
            return String::new();
        }
        fn count<'a>(
            levels: &'a HashMap<Id, Vec<String>>,
            entries: impl Iterator<Item = &'a Arc<Entry>>,
        ) -> IndexMap<&'a str, usize> {
            let mut found = IndexMap::new();
            for value in entries.flat_map(|entry| &levels[&entry.id]).filter(|value| !value.is_empty()) {
                *found.entry(value.as_str()).or_insert(0) += 1;
            }
            found
        }
        let here = count(&self.levels, group.iter());
        let everywhere = count(&self.levels, siblings.iter().flatten());
        let total: usize = siblings.iter().map(Vec::len).sum();
        let share = |count: usize| count as f64 / group.len() as f64;
        let weight = |value: &str, count: usize| {
            count as f64 * (share(count) * total as f64 / everywhere[value] as f64).ln()
        };
        let mut best: Vec<(f64, &str, usize)> =
            here.iter().map(|(value, &count)| (weight(value, count), *value, count)).collect();
        best.sort_by(|a, b| b.0.total_cmp(&a.0));
        let best = best.into_iter().take(8).filter(|(weight, ..)| *weight > 0.0);
        let shown = best.map(|(_, value, count)| format!("{value} ({})", text::percent(share(count))));
        shown.collect::<Vec<_>>().join("; ")
    }

    /// For each category, the closest things that sit in another one.
    async fn confusable(&self, siblings: &Groups) -> Result<Vec<String>> {
        if siblings.len() < 2 {
            return Ok(vec![String::new(); siblings.len()]);
        }
        let entries = siblings.concat();
        let homes: Vec<usize> =
            siblings.iter().enumerate().flat_map(|(n, group)| vec![n; group.len()]).collect();
        let texts: Vec<String> = entries.iter().map(|entry| entry.name_and_text()).collect();
        let vectors = self.embedder.vectors(&self.model.desk, &texts).await?;
        let near = |number: usize| {
            let own = (0..entries.len()).filter(|&row| homes[row] == number);
            let mut scores = vectors.times(&vectors.mean(own));
            for (score, home) in scores.iter_mut().zip(&homes) {
                if *home == number {
                    *score = f32::NEG_INFINITY;
                }
            }
            let elsewhere = entries.len() - siblings[number].len();
            let closest = ranked(&scores).into_iter().take(NEAR.min(elsewhere));
            let shown = closest.map(|row| format!("{} (in {})", entries[row].name, homes[row] + 1));
            shown.collect::<Vec<_>>().join("; ")
        };
        Ok((0..siblings.len()).map(near).collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::entries;
    use crate::toys::with_model;
    use serde_json::json;

    #[test]
    fn headings_from_examples_use_the_words_that_tell_groups_apart() {
        let siblings = [
            entries(&["Oak Table", "Pine Table", "Round Table"]),
            entries(&["Desk Lamp", "Floor Lamp", "Wall Lamp"]),
        ];
        let titles = titles_from_examples(&Language::default(), &siblings, &[]);
        assert!(titles[0].contains("Table") && titles[1].contains("Lamp"), "{titles:?}");
        let kept = titles_from_examples(&Language::default(), &siblings, &["Lamps".into(), "".into()]);
        assert_eq!(kept[0], "Lamps");
    }

    #[test]
    fn a_group_without_words_gets_a_number() {
        let siblings = [entries(&["1", "2", "3"]), entries(&["?", "!", "%"])];
        assert_eq!(titles_from_examples(&Language::default(), &siblings, &[]), ["1", "Group 2"]);
    }

    #[test]
    fn little_words_make_no_heading() {
        let siblings = [
            entries(&["Get in touch", "Get your touch", "You get touch"]),
            entries(&["Jam", "Jam tin", "Jam jar"]),
        ];
        assert_eq!(titles_from_examples(&Language::default(), &siblings, &[]), ["Touch", "Jam & Jar"]);
    }

    #[test]
    fn descriptions_give_plain_words_and_no_names() {
        let words = common_words(
            "A sailor hunts Moby whales with tekmor.lab files and rope_ends",
            &Language::default(),
        );
        let expected = ["sailor", "hunts", "whales", "tekmor", "files"].map(str::to_owned);
        assert_eq!(words, expected.into());
    }

    /// The titles from a model that gives these replies in turn, and what it was asked.
    fn written(replies: Vec<&'static [(i64, &'static str)]>) -> (Vec<String>, Vec<String>) {
        let (mut asked, mut replies) = (Vec::new(), replies.into_iter());
        let reply = |prompt: &str| {
            asked.push(prompt.to_owned());
            let rows = replies.next()?.iter().map(|(n, title)| json!({"category": n, "title": title}));
            Some(json!({"titles": rows.collect::<Vec<_>>()}))
        };
        let titles = with_model(reply, |model| async move {
            let embedder = Arc::new(Embedder::words());
            let titler = ModelTitler { model, embedder, levels: Arc::default() };
            let siblings = [
                entries(&["red whale", "blue whale", "old whale"]),
                entries(&["rye bread", "bread roll", "flat bread"]),
            ];
            titler.titles(&siblings, &[], &[], &[]).await
        });
        (titles, asked)
    }

    #[test]
    fn a_titler_is_asked_again_only_for_the_headings_that_broke_a_rule() {
        let (titles, asked) =
            written(vec![&[(1, "Whales"), (2, "All sorts of bread")], &[(1, "Fish"), (2, "Bread")]]);
        assert_eq!(titles, ["Whales", "Bread"]);
        assert!(
            asked[1].contains("- Category 2: \"All sorts of bread\"") && !asked[1].contains("- Category 1:")
        );
        assert!(asked[1].contains("Already used in this menu: Whales"));
    }

    #[test]
    fn a_model_that_never_keeps_the_rules_still_gives_good_headings() {
        for replies in
            [vec![], vec![&[(1, "Other"), (2, "Other")][..]; TRIES], vec![&[(2, "Whale")][..]; TRIES]]
        {
            let (titles, _) = written(replies);
            assert!(
                titles.iter().all(|title| Language::default().heading_problem(title).is_none()),
                "{titles:?}"
            );
            assert!(repeated(titles.iter().map(String::as_str)).is_empty(), "{titles:?}");
        }
    }

    #[test]
    fn what_is_easily_confused_comes_from_another_category() {
        let (_, asked) = written(vec![&[(1, "Whales"), (2, "Bread")]]);
        let near: Vec<&str> = asked[0].lines().filter(|line| line.starts_with("Easily")).collect();
        assert!(!near[0].contains("whale (") && near[0].contains("(in 2)"));
        assert!(near[1].contains("(in 1)") && !near[1].contains("(in 2)"));
    }
}
