//! Ask a language model what a person probably wants from a menu.

use std::sync::Arc;

use crate::asking::{many, number, parts, place, prompt, words, Model, Row, Shape};
use crate::error::Result;
use crate::items::Id;
use crate::menu::Category;
use crate::text::{is_blank, trimmed};

const SYSTEM: &str = prompt!("read");
/// Headings the model gets to see.
const LONGEST_OUTLINE: usize = 250;
static SHAPE: Shape = Shape::new(|| {
    let guess = parts([("words", words()), ("weight", number()), ("branches", many(number()))]);
    parts([("guesses", many(guess)), ("reason", words())]).into()
});

/// One thing the person may want, how likely it is, and the branches that would hold it.
pub struct Guess {
    pub words: String,
    pub weight: f64,
    pub branches: Vec<Id>,
}

pub struct Reading {
    pub guesses: Vec<Guess>,
    pub reason: String,
}

/// Asks a language model what a person probably wants, given the name and words of each layer of what is
/// known.
pub async fn read(model: &Model, top: &Category, layers: &[(String, String)]) -> Result<Reading> {
    let (branches, outline) = outline(top, LONGEST_OUTLINE);
    let mut lines = vec!["Known:".to_owned()];
    lines.extend(layers.iter().map(|(name, words)| format!("{name}: {words}")));
    lines.extend([String::new(), "Menu outline:".into()]);
    lines.extend(outline);
    let said = model.ask_quickly(SYSTEM, lines.join("\n"), &SHAPE).await?;
    let rows = said.rows("guesses").iter();
    let useful = rows.filter(|row| !is_blank(row.text("words")) && row.number("weight") > 0);
    let guess = |row: &serde_json::Value| Guess {
        words: row.text("words").to_owned(),
        weight: row.number("weight").min(100) as f64,
        branches: row
            .numbers("branches")
            .filter_map(|n| Some(branches[place(n, branches.len())?].id.clone()))
            .collect(),
    };
    Ok(Reading { guesses: useful.map(guess).collect(), reason: trimmed(said.text("reason")).to_owned() })
}

/// Numbered titles, as many whole levels as fit. The first level always does.
fn outline(top: &Category, longest: usize) -> (Vec<Arc<Category>>, Vec<String>) {
    fn count(category: &Category, depth: usize) -> usize {
        category.headings().map(|inside| 1 + if depth > 1 { count(inside, depth - 1) } else { 0 }).sum()
    }
    fn add(
        category: &Category,
        level: usize,
        depth: usize,
        branches: &mut Vec<Arc<Category>>,
        lines: &mut Vec<String>,
    ) {
        for option in category.headings() {
            branches.push(option.clone());
            lines.push(format!("{}{}. {}", "  ".repeat(level - 1), branches.len(), option.title));
            if level < depth {
                add(option, level + 1, depth, branches, lines);
            }
        }
    }
    let mut depth = 1;
    while count(top, depth) < count(top, depth + 1) && count(top, depth + 1) <= longest {
        depth += 1;
    }
    let (mut branches, mut lines) = (Vec::new(), Vec::new());
    add(top, 1, depth, &mut branches, &mut lines);
    (branches, lines)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::menu;

    #[test]
    fn an_outline_has_whole_levels_only() {
        let inner = menu(&[("a", &["1"]), ("b", &["2"])]);
        let named = Category::new("menu:x", "X", inner.options);
        let top = Category::new("menu:", "Top", vec![named.into()]);
        assert_eq!(outline(&top, 9).1, ["1. X", "  2. a", "  3. b"]);
        assert_eq!(outline(&top, 2).1, ["1. X"]);
    }
}
