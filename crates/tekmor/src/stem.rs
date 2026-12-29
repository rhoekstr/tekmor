//! English word stems by Porter's 1980 method, so that "renting" finds "rent".

const STEP_2: [(&str, &str); 20] = [
    ("ational", "ate"),
    ("ization", "ize"),
    ("iveness", "ive"),
    ("fulness", "ful"),
    ("ousness", "ous"),
    ("tional", "tion"),
    ("biliti", "ble"),
    ("entli", "ent"),
    ("ousli", "ous"),
    ("ation", "ate"),
    ("alism", "al"),
    ("aliti", "al"),
    ("iviti", "ive"),
    ("enci", "ence"),
    ("anci", "ance"),
    ("izer", "ize"),
    ("abli", "able"),
    ("alli", "al"),
    ("ator", "ate"),
    ("eli", "e"),
];
const STEP_3: [(&str, &str); 7] = [
    ("icate", "ic"),
    ("ative", ""),
    ("alize", "al"),
    ("iciti", "ic"),
    ("ical", "ic"),
    ("ness", ""),
    ("ful", ""),
];
const STEP_4: [&str; 19] = [
    "ement", "ance", "ence", "able", "ible", "ment", "ant", "ent", "ion", "ism", "ate", "iti", "ous",
    "ive", "ize", "al", "er", "ic", "ou",
];

/// Which letters are vowels. A "y" after a consonant is one.
fn vowels(word: &str) -> Vec<bool> {
    let mut found: Vec<bool> = Vec::with_capacity(word.len());
    for letter in word.bytes() {
        let after_consonant = found.last() == Some(&false);
        found.push(matches!(letter, b'a' | b'e' | b'i' | b'o' | b'u') || letter == b'y' && after_consonant);
    }
    found
}

/// How many times vowels are followed by consonants.
fn measure(stem: &str) -> usize {
    vowels(stem).windows(2).filter(|pair| pair[0] && !pair[1]).count()
}

fn has_vowel(stem: &str) -> bool {
    vowels(stem).contains(&true)
}

fn ends_double(word: &str) -> bool {
    let letters = word.as_bytes();
    let size = letters.len();
    size > 1 && letters[size - 1] == letters[size - 2] && vowels(word)[size - 1] == false
}

/// Whether it ends as "hop" does: consonant, vowel, consonant.
fn ends_short(word: &str) -> bool {
    vowels(word).ends_with(&[false, true, false]) && !word.ends_with(['w', 'x', 'y'])
}

fn swapped(word: String, endings: &[(&str, &str)]) -> String {
    for (ending, other) in endings {
        if let Some(stem) = word.strip_suffix(ending) {
            return if measure(stem) > 0 { format!("{stem}{other}") } else { word };
        }
    }
    word
}

/// The stem of an English word in lower case. Anything else stays as it is.
pub fn stem(word: &str) -> String {
    if word.len() < 3 || !word.bytes().all(|b| b.is_ascii_alphabetic()) {
        return word.to_owned();
    }
    let mut word = word.to_owned();
    if word.ends_with("sses") || word.ends_with("ies") {
        word.truncate(word.len() - 2);
    } else if word.ends_with('s') && !word.ends_with("ss") {
        word.pop();
    }
    if let Some(base) = word.strip_suffix("eed") {
        if measure(base) > 0 {
            word.pop();
        }
    } else if let Some(base) =
        ["ed", "ing"].iter().find_map(|ending| word.strip_suffix(ending).filter(|base| has_vowel(base)))
    {
        word = base.to_owned();
        if ["at", "bl", "iz"].iter().any(|ending| word.ends_with(ending)) {
            word.push('e');
        } else if ends_double(&word) && !word.ends_with(['l', 's', 'z']) {
            word.pop();
        } else if measure(&word) == 1 && ends_short(&word) {
            word.push('e');
        }
    }
    if word.strip_suffix('y').is_some_and(has_vowel) {
        word.pop();
        word.push('i');
    }
    word = swapped(swapped(word, &STEP_2), &STEP_3);
    if let Some(ending) = STEP_4.iter().find(|ending| word.ends_with(**ending)) {
        let base = &word[..word.len() - ending.len()];
        if measure(base) > 1 && (*ending != "ion" || base.ends_with(['s', 't'])) {
            word = base.to_owned();
        }
    }
    if let Some(base) = word.strip_suffix('e') {
        if measure(base) > 1 || (measure(base) == 1 && !ends_short(base)) {
            word.pop();
        }
    }
    if word.ends_with("ll") && measure(&word) > 1 {
        word.pop();
    }
    word
}

#[cfg(test)]
mod tests {
    use super::stem;

    #[test]
    fn stems_as_porter_does() {
        for (word, short) in [
            ("renting", "rent"),
            ("caresses", "caress"),
            ("ponies", "poni"),
            ("agreed", "agre"),
            ("hopping", "hop"),
            ("filing", "file"),
            ("happy", "happi"),
            ("relational", "relat"),
            ("electricity", "electr"),
            ("adoption", "adopt"),
            ("controlling", "control"),
            ("sky", "sky"),
            ("sing", "sing"),
            ("café", "café"),
            ("as", "as"),
        ] {
            assert_eq!(stem(word), short, "{word}");
        }
    }
}
