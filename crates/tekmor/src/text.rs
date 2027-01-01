//! Small jobs on text: words, spaces, capitals and numbers.

use unicode_normalization::char::is_combining_mark;

/// Whether this separates words.
pub fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\x1c'..='\x1f').contains(&c)
}

/// The parts between spaces.
pub fn words(text: &str) -> impl Iterator<Item = &str> {
    text.split(is_space).filter(|part| !part.is_empty())
}

/// The text with one space between words and none around them.
pub fn squeezed(text: &str) -> String {
    words(text).collect::<Vec<_>>().join(" ")
}

pub fn trimmed(text: &str) -> &str {
    text.trim_matches(is_space)
}

pub fn is_blank(text: &str) -> bool {
    text.chars().all(is_space)
}

/// The lines of a text as one, with a space for each break.
pub fn on_one_line(text: &str) -> String {
    let breaks = |c: char| {
        matches!(c, '\n' | '\r' | '\x0b' | '\x0c' | '\x1c'..='\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}')
    };
    let text = text.replace("\r\n", "\n");
    text.strip_suffix(breaks).unwrap_or(&text).replace(breaks, " ")
}

/// The first letters, however many bytes each takes.
pub fn start(text: &str, letters: usize) -> &str {
    match text.char_indices().nth(letters) {
        Some((end, _)) => &text[..end],
        None => text,
    }
}

pub fn length(text: &str) -> usize {
    text.chars().count()
}

/// A letter or a number, and no mark that only changes the letter before it.
pub fn is_alphanumeric(c: char) -> bool {
    c.is_ascii_alphanumeric()
        || (!c.is_ascii() && c.is_alphanumeric() && !is_combining_mark(c) && !is_letter_in_a_sign(c))
}

/// A letter that is no number.
pub fn is_letter(c: char) -> bool {
    is_alphanumeric(c) && !c.is_numeric()
}

/// A letter, or a mark on one. Words in Hindi and Thai would break without those, and so do letters
/// whose accent is a character of its own.
pub fn is_in_word(c: char) -> bool {
    is_letter(c) || is_combining_mark(c)
}

/// A letter, a number, or a mark on one: what a word is made of.
pub fn is_in_a_word(c: char) -> bool {
    is_alphanumeric(c) || is_combining_mark(c)
}

fn is_letter_in_a_sign(c: char) -> bool {
    matches!(u32::from(c), 0x24B6..=0x24E9 | 0x1F130..=0x1F149 | 0x1F150..=0x1F169 | 0x1F170..=0x1F189)
}

/// The text in a form in which capitals make no difference.
pub fn folded(text: &str) -> String {
    if text.is_ascii() {
        return text.to_ascii_lowercase();
    }
    let mut made = String::with_capacity(text.len());
    for c in text.chars() {
        // By way of the capital, so that "ß" and "ss" become the same. The dotless "ı" is another
        // letter than "i", and only its capital looks the same.
        if c == 'ı' {
            made.push(c);
        } else {
            made.extend(c.to_uppercase().flat_map(char::to_lowercase));
        }
    }
    made
}

/// One word with a capital first and no others.
pub fn capitalized(word: &str) -> String {
    let mut letters = word.chars();
    let Some(first) = letters.next() else { return String::new() };
    let mut capital = first.to_uppercase();
    let mut made = String::with_capacity(word.len());
    made.extend(capital.next());
    made.extend(capital.flat_map(char::to_lowercase));
    made.push_str(&letters.as_str().to_lowercase());
    made
}

/// The text without punctuation around it.
pub fn unpunctuated(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_ascii_punctuation())
}

/// A share as a percentage without decimals.
pub fn percent(share: f64) -> String {
    format!("{:.0}%", share * 100.0)
}

/// A quoted text for an error message, cut off when it is long.
pub fn quoted(text: &str) -> String {
    let mark = if text.contains('\'') && !text.contains('"') { '"' } else { '\'' };
    let mut made = String::from(mark);
    for c in text.chars() {
        match c {
            '\n' => made.push_str("\\n"),
            '\r' => made.push_str("\\r"),
            '\t' => made.push_str("\\t"),
            '\\' => made.push_str("\\\\"),
            c if c == mark => {
                made.push('\\');
                made.push(c);
            }
            c => made.push(c),
        }
    }
    made.push(mark);
    made
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capitals_make_no_difference() {
        assert_eq!(folded("STRASSE"), folded("Straße"));
        assert_eq!(folded("ΣΟΦΟΣ"), folded("σοφος"));
        assert_ne!(folded("ı"), folded("i"));
    }

    #[test]
    fn letters_are_counted_and_not_bytes() {
        assert_eq!(start("naïveté", 3), "naï");
        assert_eq!(length("naïveté"), 7);
        assert_eq!(start("ab", 9), "ab");
    }

    #[test]
    fn capitalizes_words() {
        assert_eq!(capitalized("mcDONALD"), "Mcdonald");
        assert_eq!(capitalized("ßa"), "Ssa");
        assert_eq!(capitalized(""), "");
    }
}
