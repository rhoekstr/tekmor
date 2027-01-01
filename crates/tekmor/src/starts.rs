//! Find what someone may be typing before the word is complete.

use std::collections::BTreeMap;
use std::sync::Arc;

use unicode_normalization::char::is_combining_mark;

use crate::desk::Desk;
use crate::error::Result;
use crate::items::Entry;
use crate::language::Language;
use crate::spelling::meant;
use crate::text::{folded, is_alphanumeric, length};
use crate::wordsearch::{plain_words, Counted};

/// Every word of every entry in the order of the alphabet, so that the start of one is quick to find.
pub struct Starts {
    size: usize,
    words: Vec<Word>,
    names: Vec<String>,
}

/// A word of the catalog, whole.
pub struct Word {
    pub text: String,
    /// The same in the form in which a search compares words.
    pub compared: Arc<Counted>,
    /// The entries that have it, and whether it is in their name.
    rows: Vec<(usize, bool)>,
}

/// How well what was typed begins something, from 0 to 1 for each entry.
pub struct Begun {
    /// By a word that starts with the last one typed. More of it typed counts more.
    pub words: Vec<f64>,
    /// By a name that starts with everything typed. The whole name counts one.
    pub names: Vec<f64>,
    /// The last word typed, unless the text goes on after it, as with a space.
    pub last: Option<String>,
    /// Whether that word is the start of words here and no word here itself.
    pub is_half: bool,
}

impl Starts {
    /// A word of a description counts this much next to one of a name, which people can see.
    const UNSEEN: f64 = 0.5;

    /// `texts` holds everything that finds each entry by its words.
    /// Words that the language leaves out of a search, such as "the", begin nothing here either.
    pub async fn new(desk: &Desk, language: &Language, entries: Vec<(&Entry, &str)>) -> Result<Self> {
        let size = entries.len();
        let (mut words, mut names) = (BTreeMap::<String, Vec<(usize, bool)>>::new(), Vec::new());
        for (row, (entry, text)) in entries.into_iter().enumerate() {
            let label = entry.label();
            for (text, named) in [(&*label, true), (&*entry.name, true), (text, false)] {
                for word in plain_words(text) {
                    let rows = words.entry(word).or_default();
                    if rows.last().is_none_or(|(last, _)| *last != row) {
                        rows.push((row, named));
                    }
                }
            }
            names.push(folded(&label));
        }
        let counted = language.counted(desk, &words.keys().collect::<Vec<_>>()).await?;
        let words = words.into_iter().zip(counted).filter(|(_, counted)| !counted.is_empty());
        let words = words.map(|((text, rows), compared)| Word { text, compared, rows }).collect();
        Ok(Self { size, words, names })
    }

    /// The word that was most likely meant by one that nothing here has. It may be `half` a word.
    ///
    /// `compared` is that word without its ending, which helps when that is all that differs besides a
    /// slip, as in "hamers" for "hammer".
    pub fn meant(&self, typed: &str, compared: &Counted, half: bool) -> Option<&Word> {
        let words = || self.words.iter().enumerate();
        let whole = || words().map(|(n, word)| (word.text.as_str(), word.rows.len(), n));
        let without_ending = || {
            words().flat_map(|(n, word)| {
                word.compared.keys().map(move |form| (form.as_str(), word.rows.len(), n))
            })
        };
        let found = meant(typed, false, whole())
            .or_else(|| compared.keys().find_map(|typed| meant(typed, false, without_ending())))
            .or_else(|| if half { meant(typed, true, whole()) } else { None });
        found.map(|n| &self.words[n])
    }

    /// What this text begins. Nothing when it ends after a word, as with a space.
    pub fn begun(&self, text: &str) -> Begun {
        let none = vec![0.0; self.size];
        let mut made = Begun { words: none.clone(), names: none, last: last_word(text), is_half: false };
        let typed = folded(text);
        let share = |part: &str, whole: &str| length(part) as f64 / length(whole) as f64;
        if !typed.is_empty() {
            for (score, name) in made.names.iter_mut().zip(&self.names) {
                if name.starts_with(&typed) {
                    *score = share(&typed, name);
                }
            }
        }
        let Some(half) = &made.last else { return made };
        let from = self.words.partition_point(|word| word.text < *half);
        let begun = self.words[from..].iter().take_while(|word| word.text.starts_with(half));
        for word in begun.clone() {
            for &(row, named) in &word.rows {
                let score = share(half, &word.text) * if named { 1.0 } else { Self::UNSEEN };
                made.words[row] = made.words[row].max(score);
            }
        }
        // A word that is complete comes before those that go on.
        made.is_half = begun.clone().next().is_some_and(|word| word.text != *half);
        made
    }
}

fn in_word(c: char) -> bool {
    is_alphanumeric(c) || is_combining_mark(c)
}

/// The text up to its last word, or all of it when it does not end in a word.
pub fn without_last_word(text: &str) -> &str {
    text.trim_end_matches(in_word)
}

/// The word that a text ends in, as it is in the index.
fn last_word(text: &str) -> Option<String> {
    let before = without_last_word(text);
    // What comes after an apostrophe is the end of a word, such as the "s" in "men's".
    if before.ends_with(['\'', '\u{2019}']) {
        return None;
    }
    plain_words(&text[before.len()..]).pop()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::Job;
    use crate::toys::entry;

    fn starts() -> Starts {
        let entries =
            [("Ohio", "The state"), ("Ohio City", "The town"), ("Painter", "Paints houses in Ohio")];
        let work = |desk: Desk| async move {
            let entries: Vec<_> = entries.iter().map(|(name, text)| entry(name, text)).collect();
            let texts = entries.iter().map(|entry| (&**entry, &*entry.text)).collect();
            Starts::new(&desk, &Language::default(), texts).await
        };
        Job::new(1, work).run(|_| unreachable!()).unwrap()
    }

    #[test]
    fn half_a_word_finds_the_words_it_begins() {
        let begun = starts().begun("oh");
        assert_eq!((begun.words, begun.is_half), (vec![0.5, 0.5, 0.25], true));
        assert!(begun.names[0] > begun.names[1] && begun.names[2] == 0.0);
        assert_eq!(starts().begun("houses in O").words, [0.25, 0.25, 0.125]);
    }

    #[test]
    fn a_whole_word_is_not_half_of_one() {
        let begun = starts().begun("Ohio");
        assert_eq!((begun.names[0], begun.is_half), (1.0, false));
        for text in ["ohio ", "men's", "", "xyz", "the"] {
            let begun = starts().begun(text);
            assert!(!begun.is_half && begun.words == [0.0; 3], "{text}");
        }
    }

    #[test]
    fn the_last_word_can_be_taken_off() {
        assert_eq!(without_last_word("hang a pic"), "hang a ");
        assert_eq!(without_last_word("hang a "), "hang a ");
        assert_eq!(without_last_word("oh"), "");
    }
}
