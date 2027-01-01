//! Everything that depends on the language of a catalog. The rest of Tekmor knows nothing about it.

use std::collections::{HashMap, HashSet};
use std::sync::{Arc, Mutex};

use crate::desk::{Answer, Desk, Need};
use crate::error::{Error, Kind, Result};
use crate::text::{self, folded};
use crate::wordsearch::{counted, english_words, plain_words, Counted};

/// How a text is split into the words that count in a search, in the form in which they are compared.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Splitter {
    /// English words without the common ones, cut to their stems.
    English,
    /// Every word as it is, in lower case.
    Plain,
    /// A function of the app's own.
    Host,
}

/// The words, limits and labels of one language. What is not given is as in English.
///
/// The embedder and the model must know the language too, and those are passed in on their own.
#[derive(Debug)]
pub struct Language {
    /// Saved with a menu, because words split in two ways cannot be compared.
    pub name: String,
    pub words: Splitter,
    /// Added to everything the models are told, such as "Write everything in Welsh".
    pub note: String,

    pub heading_words: usize,
    pub heading_letters: usize,
    pub name_words: usize,
    pub name_letters: usize,

    /// Written as "&" in a heading.
    pub joining: HashSet<String>,
    /// No heading may use these.
    pub vague: HashSet<String>,
    /// What a model writes when it has nothing to say. Not worth a heading, and neither is a vague
    /// word alone.
    pub nothing: HashSet<String>,
    /// Words in names that say nothing about a thing. Used for headings made without a model.
    pub small: HashSet<String>,

    /// The heading of things that are close in meaning to the one that is open.
    pub similar: String,
    pub other: String,
    /// A heading when there is nothing better, with its number.
    pub group: String,
    pub everything: String,
    pub closest: String,

    known: Mutex<Known>,
}

/// English words that never say what a list holds, and what is left of "didn't" and the like.
const SMALL: &str = "
and for the with from not other all per but nor yet than then about after before between during into onto
out off over through under until upon via within without you your yours our ours their theirs his her hers
its they them she him who whom whose this that these those there here what when where which while why how
are was were been being has have had does did done can could may might must shall should would get gets
got let lets any both each either every few more most much many neither none only own same several some
such too very also just because since though whether again once
aren couldn didn doesn don hadn hasn haven isn shouldn wasn weren won wouldn
";

/// The same words, one by one.
pub fn small_words() -> impl Iterator<Item = &'static str> {
    SMALL.split_whitespace()
}

fn all(words: &[&str]) -> HashSet<String> {
    words.iter().map(|word| (*word).to_owned()).collect()
}

impl Default for Language {
    fn default() -> Self {
        Self {
            name: "English".into(),
            words: Splitter::English,
            note: String::new(),
            heading_words: 2,
            heading_letters: 24,
            name_words: 4,
            name_letters: 36,
            joining: all(&["and"]),
            vague: all(&[
                "other",
                "others",
                "misc",
                "miscellaneous",
                "various",
                "general",
                "more",
                "stuff",
                "things",
            ]),
            nothing: all(&["none", "n/a", "na", "unknown", "unspecified", "not applicable", "any", "all"]),
            small: small_words().map(str::to_owned).collect(),
            similar: "Similar".into(),
            other: "Other".into(),
            group: "Group {}".into(),
            everything: "Everything, by category".into(),
            closest: "Closest in meaning to: {}".into(),
            known: Mutex::default(),
        }
    }
}

/// The words of the texts that were read, and how many bytes those texts have.
#[derive(Debug, Default)]
struct Known {
    words: HashMap<Arc<str>, Arc<Counted>>,
    size: usize,
}

impl Language {
    /// Texts whose words are remembered.
    const REMEMBERED: usize = 50_000;
    /// Bytes of text remembered. Nothing else limits how much someone may type.
    const LARGEST: usize = 64 << 20;

    pub fn checked(self) -> Result<Self> {
        let limits = [self.heading_words, self.heading_letters, self.name_words, self.name_letters];
        if limits.contains(&0) {
            return Err(Error::value("Headings and names need room for at least one word and one letter."));
        }
        for (name, label) in [("group", &self.group), ("closest", &self.closest)] {
            if label.matches("{}").count() != 1 {
                return Err(Error::value(format!(
                    "The label '{name}' needs one pair of braces for what goes in it."
                )));
            }
        }
        Ok(self)
    }

    /// What a model is told, with the note and with limits that are not the usual ones.
    pub fn told(&self, system: &str) -> String {
        let usual = Self::default();
        let mut made = system.to_owned();
        if !self.note.is_empty() {
            made += &format!("\n\n{}", self.note);
        }
        let limits = [
            ("heading", self.heading_words, self.heading_letters, usual.heading_words, usual.heading_letters),
            ("short name", self.name_words, self.name_letters, usual.name_words, usual.name_letters),
        ];
        for (what, words, letters, usual_words, usual_letters) in limits {
            if (words, letters) != (usual_words, usual_letters) {
                made += &format!(
                    "\n\nHere a {what} has at most {words} words and {letters} letters, whatever is said \
                     above."
                );
            }
        }
        made
    }

    /// How often each word is used in each of these texts.
    pub async fn counted<T: AsRef<str>>(&self, desk: &Desk, texts: &[T]) -> Result<Vec<Arc<Counted>>> {
        let mut found: Vec<Option<Arc<Counted>>> = {
            let known = self.known.lock().unwrap();
            texts.iter().map(|text| known.words.get(text.as_ref()).cloned()).collect()
        };
        let missing: Vec<usize> = (0..texts.len()).filter(|&n| found[n].is_none()).collect();
        if !missing.is_empty() {
            let new: Vec<Arc<str>> = missing.iter().map(|&n| texts[n].as_ref().into()).collect();
            let split: Vec<Vec<String>> = match self.words {
                Splitter::English => new.iter().map(|text| english_words(text)).collect(),
                Splitter::Plain => new.iter().map(|text| plain_words(text)).collect(),
                Splitter::Host => match desk.get(Need::Words(new.clone())).await? {
                    Answer::Words(words) if words.len() == new.len() => words,
                    _ => return Err(Error::new(Kind::Type, "words must give the words of each text.")),
                },
            };
            let mut known = self.known.lock().unwrap();
            if known.words.len() + new.len() > Self::REMEMBERED || known.size > Self::LARGEST {
                *known = Known::default();
            }
            for ((n, text), words) in missing.into_iter().zip(new).zip(split) {
                let words = Arc::new(counted(words));
                known.size += text.len();
                known.words.insert(text, words.clone());
                found[n] = Some(words);
            }
        }
        Ok(found.into_iter().flatten().collect())
    }

    /// Whether an official name is short enough to stand in a menu as it is.
    pub fn fits_a_menu(&self, name: &str) -> bool {
        count_words(name) <= self.name_words && text::length(name) <= self.name_letters
    }

    /// One space between words, "&" for "and", and no full stop.
    pub fn tidy(&self, text: &str) -> String {
        let parts: Vec<&str> = text::words(text)
            .map(|part| if self.joining.contains(&part.to_lowercase()) { "&" } else { part })
            .collect();
        parts.join(" ").trim_matches([' ', '.']).to_owned()
    }

    /// Why a heading cannot be used, or nothing when it can.
    pub fn heading_problem(&self, text: &str) -> Option<String> {
        if let Some(problem) = problem(text, self.heading_words, self.heading_letters) {
            return Some(problem);
        }
        if text.contains([',', '/']) {
            return Some("is a list".into());
        }
        let lower = text.to_lowercase();
        let vague = text::words(&lower).any(|word| self.vague.contains(text::unpunctuated(word)));
        // The label for what fits nowhere is one too, in any language.
        (vague || folded(text) == folded(&self.other)).then(|| "is vague".into())
    }

    /// Why a short name cannot be used, or nothing when it can.
    pub fn name_problem(&self, text: &str) -> Option<String> {
        problem(text, self.name_words, self.name_letters)
    }

    pub fn says_nothing(&self, value: &str) -> bool {
        let value = folded(value);
        self.nothing.contains(&value) || self.vague.contains(&value)
    }
}

/// Words as they are read. A lone "&" does not count.
pub fn count_words(text: &str) -> usize {
    text::words(text).filter(|part| *part != "&").count()
}

/// Texts used more than once, whatever their capitals.
pub fn repeated<'a>(texts: impl IntoIterator<Item = &'a str>) -> HashSet<String> {
    let mut seen = HashSet::new();
    let mut twice = HashSet::new();
    for text in texts.into_iter().filter(|text| !text.is_empty()).map(folded) {
        if !seen.insert(text.clone()) {
            twice.insert(text);
        }
    }
    twice
}

fn problem(text: &str, words: usize, letters: usize) -> Option<String> {
    if text.is_empty() {
        Some("is missing".into())
    } else if !text.chars().any(text::is_alphanumeric) {
        Some("has no words".into())
    } else if count_words(text) > words {
        Some(format!("has more than {words} words"))
    } else if text::length(text) > letters {
        Some(format!("has more than {letters} letters"))
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn headings_keep_the_rules() {
        let english = Language::default();
        assert_eq!(english.heading_problem("Food & Drink"), None);
        for (text, problem) in [
            ("", "is missing"),
            ("&", "has no words"),
            ("Food and Drink", "has more than 2 words"),
            ("Counterrevolutionaries Abroad", "has more than 24 letters"),
            ("Cats/Dogs", "is a list"),
            ("(Other)", "is vague"),
        ] {
            assert_eq!(english.heading_problem(text).as_deref(), Some(problem));
        }
        let dutch = Language { other: "Overig".into(), ..Language::default() };
        assert_eq!(dutch.heading_problem("overig").as_deref(), Some("is vague"));
    }

    #[test]
    fn tidying_joins_with_an_ampersand() {
        assert_eq!(Language::default().tidy("  Food  And drink. "), "Food & drink");
    }

    #[test]
    fn a_model_hears_about_other_limits() {
        let language = Language { name_words: 5, note: "Write Welsh.".into(), ..Language::default() };
        assert_eq!(
            language.told("Do it."),
            "Do it.\n\nWrite Welsh.\n\nHere a short name has at most 5 words and 36 letters, whatever is \
             said above."
        );
    }

    #[test]
    fn labels_need_their_braces() {
        assert!(Language { group: "Group".into(), ..Language::default() }.checked().is_err());
    }
}
