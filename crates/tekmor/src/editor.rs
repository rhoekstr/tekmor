//! Have the main headings say all that is under them, once the menu is finished.
//!
//! While a menu is built, each heading is made short and sharp, so that things can be told apart. By
//! the end "Income" may hold earnings too, and people who want those pass it by. So a language model
//! reads the main menu as a whole and widens the headings that leave out part of what they hold.

use std::sync::Arc;

use indexmap::IndexMap;

use crate::asking::{many, number, numbered, parts, prompt, words, Model, Row, Shape};
use crate::chance::Shuffler;
use crate::error::Result;
use crate::items::Id;
use crate::menu::{Category, Choice};
use crate::text::folded;

const SYSTEM: &str = prompt!("edit");
/// Things shown for each heading.
const SAMPLE: usize = 40;
static SHAPE: Shape =
    Shape::new(|| parts([("headings", many(parts([("number", number()), ("title", words())])))]).into());

/// The same menu, with better main headings where the model has one that keeps the rules.
pub async fn edit(model: &Model, top: Category) -> Result<Category> {
    let inside: Vec<&Arc<Category>> = top.headings().filter(|heading| !heading.is_other()).collect();
    if inside.is_empty() {
        return Ok(top);
    }
    let mut lines = vec!["The menu:".to_owned()];
    for (n, heading) in inside.iter().enumerate() {
        let things = heading.distinct();
        let some = Shuffler::new(n + 1).sample(&things, SAMPLE);
        lines.push(String::new());
        lines.push(format!("{}. {} ({} things)", n + 1, heading.title, things.len()));
        lines.extend(some.iter().map(|entry| format!("- {}", entry.label())));
    }
    let said = match model.ask(SYSTEM, lines.join("\n"), &SHAPE).await {
        Ok(said) => said,
        Err(error) if error.is_unusable_reply() => return Ok(top),
        Err(error) => return Err(error),
    };
    let rows = numbered(said.rows("headings"), &inside, "number");
    let wanted: IndexMap<&Id, String> =
        rows.map(|(row, heading)| (&heading.id, model.language.tidy(row.text("title")))).collect();

    // A new heading that breaks a rule, or that another one has, is left out.
    let mut titles: IndexMap<&Id, String> = top.headings().map(|c| (&c.id, c.title.clone())).collect();
    for (key, title) in wanted {
        let taken = titles.iter().any(|(at, other)| *at != key && folded(other) == folded(&title));
        if !taken && model.language.heading_problem(&title).is_none() {
            titles.insert(key, title);
        }
    }
    let options = top.options.iter().map(|option| match option {
        Choice::Entry(_) => option.clone(),
        Choice::Category(c) => Category { title: titles[&c.id].clone(), ..(**c).clone() }.into(),
    });
    Ok(top.with(options.collect()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::{menu, with_model};
    use serde_json::json;

    fn edited(headings: Option<&'static [(i64, &'static str)]>) -> Vec<String> {
        let reply = |_: &str| {
            let rows: Vec<_> =
                headings?.iter().map(|(n, title)| json!({"number": n, "title": title})).collect();
            Some(json!({"headings": rows}))
        };
        let top = menu(&[("Income", &["1", "2", "3"]), ("Rent", &["4", "5", "6"])]);
        let top = with_model(reply, |model| async move { edit(&model, top).await });
        let titles = top.headings().map(|heading| heading.title.clone()).collect();
        titles
    }

    #[test]
    fn a_heading_is_widened_and_the_rest_stay() {
        assert_eq!(
            edited(Some(&[(1, "Income and earnings"), (7, "Nowhere")])),
            ["Income & earnings", "Rent"]
        );
    }

    #[test]
    fn a_heading_that_breaks_a_rule_or_is_taken_is_left_out() {
        assert_eq!(edited(Some(&[(1, "Rent"), (2, "All that people pay for homes")])), ["Income", "Rent"]);
        assert_eq!(edited(None), ["Income", "Rent"]);
    }
}
