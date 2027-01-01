//! Find the word that was meant when one is misspelled.

use std::cmp::Reverse;

use crate::text::{is_in_a_word, is_in_word, length};

/// A word this long may have one slip.
const ONE: usize = 4;
/// And one this long two.
const TWO: usize = 8;
/// Half a word, or one without its ending, must be this long, because a shorter one is close to too many.
const PART: usize = 5;

/// What is compared with the words that are known.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Typed {
    Whole,
    /// It may go on, so it is compared with the start of each word.
    Half,
    /// Both are without their endings. Those are a part of the word, so one slip is all it may have.
    Cut,
}

impl Typed {
    fn slips(self, letters: usize) -> usize {
        match letters {
            TWO.. if self != Self::Cut => 2,
            PART.. => 1,
            ONE.. if self == Self::Whole => 1,
            _ => 0,
        }
    }
}

/// The known word closest to this one, if any is close enough. Each comes with how many texts have it,
/// and with what to give back for it.
///
/// People rarely get the first letter wrong, so that one must be right. Of words equally close, the one
/// that most texts have wins.
pub fn meant<'a, T: Ord>(
    typed: &str,
    form: Typed,
    known: impl Iterator<Item = (&'a str, usize, T)>,
) -> Option<T> {
    let slips = form.slips(length(typed));
    // One number is as good as another, and says something else.
    if slips == 0 || !typed.chars().all(is_in_word) {
        return None;
    }
    let typed: Vec<char> = typed.chars().collect();
    let half = form == Typed::Half;
    let near = known.filter_map(|(word, texts, given)| {
        if !word.starts_with(typed[0]) {
            return None;
        }
        // What comes after this makes no difference, and a word can be very long.
        let letters: Vec<char> = word.chars().take(typed.len() + slips + 1).collect();
        let fits = letters.len() + slips >= typed.len() && (half || letters.len() <= typed.len() + slips);
        let apart = if fits { slips_between(&typed, &letters, half) } else { return None };
        (apart <= slips).then_some((apart, Reverse(texts), word, given))
    });
    near.min().map(|(.., given)| given)
}

/// The text with these words in place of those that were misspelled.
pub fn respelled(text: &str, corrected: &[(String, String)]) -> String {
    let mut made = String::with_capacity(text.len());
    for part in text.split_inclusive(|c| !is_in_a_word(c)) {
        let word = part.trim_end_matches(|c| !is_in_a_word(c));
        let lower = word.to_lowercase();
        let right = corrected.iter().find(|(wrong, _)| *wrong == lower).map_or(word, |(_, right)| right);
        made.push_str(right);
        made.push_str(&part[word.len()..]);
    }
    made
}

/// How many letters were left out, added, changed, or swapped with the next one. For `half` a word, what
/// is still to come does not count.
fn slips_between(typed: &[char], word: &[char], half: bool) -> usize {
    let mut earlier = Vec::new();
    let mut last: Vec<usize> = (0..=word.len()).collect();
    for (i, letter) in typed.iter().enumerate() {
        let mut row = vec![i + 1];
        for (j, other) in word.iter().enumerate() {
            let changed = last[j] + usize::from(letter != other);
            let mut least = changed.min(last[j + 1] + 1).min(row[j] + 1);
            if i > 0 && j > 0 && *letter == word[j - 1] && typed[i - 1] == *other {
                least = least.min(earlier[j - 1] + 1);
            }
            row.push(least);
        }
        earlier = std::mem::replace(&mut last, row);
    }
    let end = if half { last.iter().min() } else { last.last() };
    end.copied().unwrap_or(typed.len())
}

#[cfg(test)]
mod tests {
    use super::Typed::{Cut, Half, Whole};
    use super::*;

    const WORDS: [(&str, usize); 7] =
        [("satellite", 1), ("lake", 1), ("kindling", 1), ("lamp", 1), ("lamb", 2), ("2019", 1), ("crème", 1)];

    fn found(typed: &str, form: Typed) -> Option<&'static str> {
        meant(typed, form, WORDS.into_iter().map(|(word, texts)| (word, texts, word)))
    }

    #[test]
    fn a_slip_is_forgiven() {
        for typed in ["satelite", "sattellite", "satellit", "sateliet", "satellife"] {
            assert_eq!(found(typed, Whole), Some("satellite"), "{typed}");
        }
        assert_eq!(found("kindeling", Whole), Some("kindling"));
        assert_eq!(found("kidnling", Whole), Some("kindling"));
        assert_eq!(found("crème", Whole), Some("crème"));
        assert_eq!(found("créme", Whole), Some("crème"));
    }

    #[test]
    fn another_word_is_left_alone() {
        for typed in ["cake", "lak", "2018", "kindness", "satin", "", "xyz"] {
            assert_eq!(found(typed, Whole), None, "{typed}");
        }
    }

    #[test]
    fn of_two_as_close_the_common_one_wins() {
        assert_eq!(found("lams", Whole), Some("lamb"));
    }

    #[test]
    fn half_a_word_may_have_a_slip() {
        assert_eq!(found("sattel", Half), Some("satellite"));
        assert_eq!(found("sattel", Whole), None);
        assert_eq!(found("kidn", Half), None);
    }

    #[test]
    fn a_word_without_its_ending_must_be_closer() {
        assert_eq!(found("satelit", Cut), None);
        assert_eq!(found("satellit", Cut), Some("satellite"));
        assert_eq!((found("lams", Whole), found("lams", Cut)), (Some("lamb"), None));
    }

    #[test]
    fn a_text_is_respelled_around_its_other_words() {
        let corrected = [("satelite".into(), "satellite".into()), ("mpas".into(), "maps".into())];
        assert_eq!(respelled("Old Satelite-mpas, of  Mars", &corrected), "Old satellite-maps, of  Mars");
        assert_eq!(respelled("", &corrected), "");
    }

    #[test]
    fn very_long_words_take_no_time() {
        let long = "s".repeat(1_000_000);
        assert_eq!(meant(&long, Half, [("satellite", 1, ())].into_iter()), None);
        assert_eq!(meant("satellite", Whole, [(long.as_str(), 1, ())].into_iter()), None);
    }
}
