//! Ask a language model for rows of JSON, and get past the things it will not answer.

use std::future::Future;
use std::hash::Hash;
use std::sync::Arc;

use indexmap::IndexMap;
use serde_json::{json, Value};

use crate::desk::{together, Answer, Desk, Need};
use crate::error::{Error, Kind, Result};
use crate::language::Language;
use crate::text;

/// A shape of JSON, shared because every question about the same thing has the same one.
pub type Shape = std::sync::LazyLock<Arc<Value>>;

/// The text of a prompt that is kept in a file.
macro_rules! prompt {
    ($name:literal) => {
        include_str!(concat!("prompts/", $name, ".txt")).trim_ascii_end()
    };
}
pub(crate) use prompt;

pub fn words() -> Value {
    json!({"type": "string"})
}

pub fn number() -> Value {
    json!({"type": "integer"})
}

pub fn yes_or_no() -> Value {
    json!({"type": "boolean"})
}

pub fn many(shape: Value) -> Value {
    json!({"type": "array", "items": shape})
}

/// An object with exactly these parts.
pub fn parts<const N: usize>(shapes: [(&str, Value); N]) -> Value {
    let names = shapes.each_ref().map(|(name, _)| *name);
    let properties: serde_json::Map<String, Value> =
        shapes.into_iter().map(|(name, shape)| (name.to_owned(), shape)).collect();
    json!({
        "type": "object",
        "properties": properties,
        "required": names.as_slice(),
        "additionalProperties": false,
    })
}

/// A language model that is told what a language needs, each time it is asked.
#[derive(Clone)]
pub struct Model {
    pub desk: Desk,
    pub language: Arc<Language>,
    /// Whether the more thoughtful model is wanted, if the app gave one.
    pub planner: bool,
}

impl Model {
    /// The reply as JSON, checked against the shape. Not every model keeps to the shape it is given.
    pub async fn ask(&self, system: &str, prompt: String, shape: &Shape) -> Result<Value> {
        let shape = Arc::clone(shape);
        let (system, planner) = (self.language.told(system), self.planner);
        let need = Need::Reply { planner, system, prompt, shape: shape.clone() };
        read(self.desk.get(need).await?, &shape)
    }

    /// The same, for someone who is waiting for a screen.
    pub async fn ask_quickly(&self, system: &str, prompt: String, shape: &Shape) -> Result<Value> {
        let shape = Arc::clone(shape);
        let need = Need::QuickReply { system: self.language.told(system), prompt, shape: shape.clone() };
        read(self.desk.get(need).await?, &shape)
    }
}

fn read(answer: Answer, shape: &Value) -> Result<Value> {
    let Answer::Text(reply) = answer else {
        return Err(Error::new(Kind::Type, "A language model must reply with text."));
    };
    let start = || text::quoted(text::start(&reply, 80));
    let value: Value = serde_json::from_str(&without_halves(&reply)).map_err(|_| {
        Error::new(Kind::Garbled, format!("The model did not reply with JSON: {}", start()))
    })?;
    if !fits(&value, shape) {
        let message = format!("The model replied with the wrong JSON: {}", start());
        return Err(Error::new(Kind::Garbled, message));
    }
    Ok(value)
}

/// The JSON without escapes for half an emoji, which some models write and no text can hold.
fn without_halves(reply: &str) -> String {
    let code = |at: usize| {
        let digits = reply.get(at..at + 6)?.strip_prefix("\\u")?;
        u32::from_str_radix(digits, 16).ok()
    };
    let (mut made, mut at) = (String::with_capacity(reply.len()), 0);
    while let Some(next) = reply[at..].find('\\') {
        made.push_str(&reply[at..at + next]);
        at += next;
        let size = match code(at) {
            Some(0xD800..=0xDBFF) if matches!(code(at + 6), Some(0xDC00..=0xDFFF)) => 12,
            Some(0xD800..=0xDFFF) => {
                at += 6;
                continue;
            }
            _ => 1 + reply[at + 1..].chars().next().map_or(0, char::len_utf8),
        };
        made.push_str(&reply[at..at + size]);
        at += size;
    }
    made.push_str(&reply[at..]);
    made
}

fn fits(value: &Value, shape: &Value) -> bool {
    match (shape["type"].as_str(), value) {
        (Some("string"), Value::String(_)) | (Some("boolean"), Value::Bool(_)) => true,
        (Some("integer"), Value::Number(number)) => number.is_i64() || number.is_u64(),
        (Some("array"), Value::Array(items)) => items.iter().all(|item| fits(item, &shape["items"])),
        (Some("object"), Value::Object(found)) => shape["properties"]
            .as_object()
            .is_some_and(|parts| parts.iter().all(|(key, part)| found.get(key).is_some_and(|v| fits(v, part)))),
        _ => false,
    }
}

/// Reads the parts of a reply that has been checked against its shape.
pub trait Row {
    fn text(&self, name: &str) -> &str;
    fn number(&self, name: &str) -> i64;
    fn yes(&self, name: &str) -> bool;
    fn rows(&self, name: &str) -> &[Value];
    fn texts(&self, name: &str) -> impl Iterator<Item = &str>;
    fn numbers(&self, name: &str) -> impl Iterator<Item = i64>;
}

impl Row for Value {
    fn text(&self, name: &str) -> &str {
        self[name].as_str().unwrap_or_default()
    }

    fn number(&self, name: &str) -> i64 {
        whole_number(&self[name])
    }

    fn yes(&self, name: &str) -> bool {
        self[name].as_bool().unwrap_or_default()
    }

    fn rows(&self, name: &str) -> &[Value] {
        self[name].as_array().map(Vec::as_slice).unwrap_or_default()
    }

    fn texts(&self, name: &str) -> impl Iterator<Item = &str> {
        self.rows(name).iter().filter_map(Value::as_str)
    }

    fn numbers(&self, name: &str) -> impl Iterator<Item = i64> {
        self.rows(name).iter().map(whole_number)
    }
}

fn whole_number(value: &Value) -> i64 {
    value.as_i64().unwrap_or(i64::MAX)
}

/// The place of this number in a list of so many that is counted from one, if there is one.
pub fn place(number: i64, size: usize) -> Option<usize> {
    let at = usize::try_from(number).ok()?.checked_sub(1)?;
    (at < size).then_some(at)
}

/// Each row of a reply with the thing it is about. Rows about things that do not exist are dropped.
pub fn numbered<'a, T>(
    rows: &'a [Value],
    things: &'a [T],
    number: &'a str,
) -> impl Iterator<Item = (&'a Value, &'a T)> {
    rows.iter().filter_map(move |row| Some((row, &things[place(row.number(number), things.len())?])))
}

/// The first lines of a prompt about a menu that is not the first one.
pub fn path_above(titles: &[String]) -> Vec<String> {
    if titles.is_empty() {
        return Vec::new();
    }
    vec![format!("Path above this menu: {}", titles.join(" > ")), String::new()]
}

/// Lines with their number before each, counted from one.
pub fn listed<T: std::fmt::Display>(lines: impl IntoIterator<Item = T>) -> Vec<String> {
    lines.into_iter().enumerate().map(|(n, line)| format!("{}. {line}", n + 1)).collect()
}

/// Answers for all things, a batch at a time and side by side.
///
/// A batch the model will not answer is halved until only the things it objects to are left out. A
/// model that cannot be reached is another matter, and that error is passed on.
pub async fn in_batches<T, K, V, F, Found>(
    things: &[T],
    size: usize,
    answer: F,
) -> Result<IndexMap<K, V>>
where
    T: Clone,
    K: Hash + Eq,
    F: Fn(Vec<T>) -> Found,
    Found: Future<Output = Result<IndexMap<K, V>>>,
{
    let answer = &answer;
    let settled = things.chunks(size).map(|batch| async move {
        let mut found = IndexMap::new();
        let mut waiting = vec![batch.to_vec()];
        while let Some(batch) = waiting.pop() {
            let (first, second) = batch.split_at(batch.len() / 2);
            let halves = (first.to_vec(), second.to_vec());
            match answer(batch).await {
                Ok(answers) => found.extend(answers),
                Err(error) if !error.is_unusable_reply() => return Err(error),
                Err(_) if halves.0.is_empty() => {}
                Err(_) => waiting.extend([halves.1, halves.0]),
            }
        }
        Ok(found)
    });
    Ok(together(settled).await?.into_iter().flatten().collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::Job;

    #[test]
    fn half_an_emoji_is_dropped_and_a_whole_one_is_kept() {
        let reply = r#"{"a": "x\ud83dy", "b": "\ud83d\ude00", "c": "\\ud83d", "d": "\ude00é"}"#;
        let value: Value = serde_json::from_str(&without_halves(reply)).unwrap();
        assert_eq!(value, json!({"a": "xy", "b": "😀", "c": "\\ud83d", "d": "é"}));
    }

    #[test]
    fn replies_of_another_shape_do_not_fit() {
        let shape = parts([("things", many(parts([("thing", number()), ("also", many(words()))])))]);
        assert!(fits(&json!({"things": [{"thing": 1, "also": ["a"], "more": 2}]}), &shape));
        assert!(!fits(&json!({"things": [{"thing": 1.5, "also": []}]}), &shape));
        assert!(!fits(&json!({"things": [{"thing": true, "also": []}]}), &shape));
        assert!(!fits(&json!({"things": [{"thing": 1}]}), &shape));
        assert!(!fits(&json!([]), &shape));
    }

    #[test]
    fn only_what_a_model_objects_to_is_left_out() {
        let things: Vec<u32> = (0..10).collect();
        let job = Job::new(1, |_| async move {
            let answer = |batch: Vec<u32>| async move {
                if batch.contains(&7) {
                    return Err(Error::new(Kind::Refusal, "no"));
                }
                Ok(batch.into_iter().map(|n| (n, n * n)).collect::<IndexMap<_, _>>())
            };
            in_batches(&things, 4, answer).await
        });
        let found = job.run(|_| unreachable!()).unwrap();
        assert_eq!(found.keys().copied().collect::<Vec<_>>(), [0, 1, 2, 3, 4, 5, 6, 8, 9]);
    }

    #[test]
    fn a_model_that_is_away_ends_it() {
        let job = Job::new(1, |_| async move {
            let answer = |_: Vec<u32>| async { Err(Error::new(Kind::Model, "away")) };
            in_batches::<_, u32, u32, _, _>(&[1, 2], 2, answer).await
        });
        assert_eq!(job.run(|_| unreachable!()).unwrap_err().kind, Kind::Model);
    }
}
