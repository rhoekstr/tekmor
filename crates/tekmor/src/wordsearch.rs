//! Search by words, with the ranking formula that Elasticsearch uses unless told otherwise.
//!
//! That is BM25: rare words count more, repeated words count less each time, and long texts get no
//! advantage. How a text is split into words is up to the language. English words are prepared as
//! Elasticsearch's "english" analyzer does: lower case, without common words, and cut to their stems.

use std::collections::HashMap;
use std::sync::Arc;

use indexmap::IndexMap;
use unicode_normalization::char::is_combining_mark;

use crate::stem::stem;
use crate::text;

/// The words Elasticsearch leaves out of English text.
const COMMON: [&str; 33] = [
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "if", "in", "into", "is", "it", "no",
    "not", "of", "on", "or", "such", "that", "the", "their", "then", "there", "these", "they", "this", "to",
    "was", "will", "with",
];

/// How often each word is used in a text, in the order in which they come.
pub type Counted = IndexMap<String, u32>;

pub fn english_words(text: &str) -> Vec<String> {
    let lower = text.to_lowercase();
    let letters: Vec<char> = lower.chars().collect();
    let joins = |at: usize| {
        matches!(letters.get(at), Some('\'' | '\u{2019}' | '.'))
            && letters.get(at + 1).is_some_and(|&c| text::is_alphanumeric(c))
    };
    let (mut found, mut at) = (Vec::new(), 0);
    while at < letters.len() {
        if !text::is_alphanumeric(letters[at]) {
            at += 1;
            continue;
        }
        let begin = at;
        while at < letters.len() && (text::is_alphanumeric(letters[at]) || joins(at)) {
            at += 1;
        }
        let word: String = letters[begin..at].iter().collect();
        let plain = word.strip_suffix("'s").or(word.strip_suffix("\u{2019}s")).unwrap_or(&word);
        if !COMMON.contains(&plain) {
            found.push(stem(plain));
        }
    }
    found
}

/// Every word in lower case and nothing more, for any language that puts spaces between words.
pub fn plain_words(text: &str) -> Vec<String> {
    let lower = text.to_lowercase();
    lower
        .split(|c: char| !(text::is_alphanumeric(c) || is_combining_mark(c)))
        .filter(|word| !word.is_empty())
        .map(str::to_owned)
        .collect()
}

pub fn counted(words: impl IntoIterator<Item = String>) -> Counted {
    summed(words.into_iter().map(|word| (word, 1)))
}

/// These words with their uses. Those that are there twice count together.
pub fn summed(words: impl IntoIterator<Item = (String, u32)>) -> Counted {
    let mut found = Counted::new();
    for (word, uses) in words {
        *found.entry(word).or_insert(0) += uses;
    }
    found
}

/// Scores every text against a search. Zero means that no word is shared.
pub struct WordIndex {
    size: usize,
    /// For each word, the texts that have it and how much it counts in each.
    texts: HashMap<String, Vec<(usize, f64)>>,
}

impl WordIndex {
    /// How soon more uses of a word stop counting. BM25's k1.
    const REPEATS: f64 = 1.2;
    /// How much long texts are held back. BM25's b.
    const LENGTH: f64 = 0.75;

    /// Whether any text has one of these words.
    pub fn knows(&self, words: &Counted) -> bool {
        words.keys().any(|word| self.has(word))
    }

    pub fn has(&self, word: &str) -> bool {
        self.texts.contains_key(word)
    }

    pub fn new(texts: &[Arc<Counted>]) -> Self {
        let sizes: Vec<f64> = texts.iter().map(|text| text.values().sum::<u32>().into()).collect();
        let total: f64 = sizes.iter().sum();
        let average = if total > 0.0 { total / sizes.len() as f64 } else { 1.0 };
        let mut found: HashMap<String, Vec<(usize, f64)>> = HashMap::new();
        for (row, text) in texts.iter().enumerate() {
            for (word, &uses) in text.iter() {
                found.entry(word.clone()).or_default().push((row, uses.into()));
            }
        }
        for rows in found.values_mut() {
            let having = rows.len() as f64;
            let rarity = (1.0 + (texts.len() as f64 - having + 0.5) / (having + 0.5)).ln();
            for (row, weight) in rows {
                let long = Self::REPEATS * (1.0 - Self::LENGTH + Self::LENGTH * sizes[*row] / average);
                *weight = *weight / (*weight + long) * rarity;
            }
        }
        Self { size: texts.len(), texts: found }
    }

    pub fn scores(&self, search: &Counted) -> Vec<f64> {
        let mut total = vec![0.0; self.size];
        for (word, &uses) in search {
            for (row, weight) in self.texts.get(word).into_iter().flatten() {
                for _ in 0..uses {
                    total[*row] += weight;
                }
            }
        }
        total
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn english_words_are_cut_to_their_stems() {
        assert_eq!(
            english_words("The Miner's lamps, U.S. and 3.5 cats_dogs"),
            ["miner", "lamp", "u.s", "3.5", "cat", "dog"]
        );
    }

    #[test]
    fn plain_words_keep_every_word() {
        assert_eq!(plain_words("L'eau à 3 €"), ["l", "eau", "à", "3"]);
        assert_eq!(plain_words("हिन्दी में"), ["हिन्दी", "में"]);
    }

    #[test]
    fn rare_words_count_more() {
        let texts = ["red apple", "red brick", "red red barn"];
        let index = WordIndex::new(&texts.map(|t| Arc::new(counted(english_words(t)))));
        let scores = index.scores(&counted(english_words("red apples")));
        assert!(scores[0] > scores[2] && scores[2] > scores[1] && scores[1] > 0.0);
        assert_eq!(index.scores(&counted(english_words("nothing"))), [0.0; 3]);
    }
}
