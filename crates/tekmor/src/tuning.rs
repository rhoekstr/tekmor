//! What an app may set its own way. Everything has a default that did well in our tests.

use serde_json::{Map, Value};

use crate::error::{Error, Kind, Result};

macro_rules! tuning {
    ($($(#[$doc:meta])* $name:ident: $kind:ident = $usual:expr, $least:expr, $most:expr;)*) => {
        /// How a menu ranks things, opens, and learns.
        ///
        /// The weights count next to each other, so doubling all of them only makes a menu surer of
        /// itself.
        #[derive(Clone, Debug, PartialEq)]
        pub struct Tuning { $($(#[$doc])* pub $name: $kind,)* }

        impl Default for Tuning {
            fn default() -> Self {
                Self { $($name: $usual,)* }
            }
        }

        impl Tuning {
            /// Every setting by name, with the least and the most it may be.
            pub const RANGES: &'static [(&'static str, f64, f64)] =
                &[$((stringify!($name), $least as f64, $most as f64),)*];

            /// Settings by name. Those that are left out keep their default.
            pub fn from_settings(settings: &Map<String, Value>) -> Result<Self> {
                let mut made = Self::default();
                for (name, value) in settings {
                    match name.as_str() {
                        $(stringify!($name) => {
                            made.$name = $kind::read(name, value, $least as f64, $most as f64)?;
                        })*
                        _ => return Err(Error::new(Kind::Type, format!("There is no setting {name}."))),
                    }
                }
                if made.shortest > made.longest {
                    return Err(Error::value("shortest cannot be more than longest."));
                }
                Ok(made)
            }

            /// Only what differs from the default, or everything.
            pub fn settings(&self, only_changed: bool) -> Map<String, Value> {
                let usual = Self::default();
                let mut found = Map::new();
                $(if !only_changed || self.$name != usual.$name {
                    found.insert(stringify!($name).to_owned(), self.$name.into());
                })*
                found
            }
        }
    };
}

/// Reads one setting, and says what is wrong when it cannot be used.
trait Read: Sized {
    fn read(name: &str, value: &Value, least: f64, most: f64) -> Result<Self>;
}

impl Read for f64 {
    fn read(name: &str, value: &Value, least: f64, most: f64) -> Result<Self> {
        let Some(number) = value.as_f64() else {
            return Err(Error::new(Kind::Type, format!("{name} must be a number.")));
        };
        if (least..=most).contains(&number) {
            return Ok(number);
        }
        Err(Error::value(format!("{name} must be from {least} to {most}, not {number}.")))
    }
}

impl Read for usize {
    fn read(name: &str, value: &Value, least: f64, most: f64) -> Result<Self> {
        let number = f64::read(name, value, least, most)?;
        if value.is_f64() && number.fract() != 0.0 {
            return Err(Error::new(Kind::Type, format!("{name} must be a whole number.")));
        }
        Ok(number as Self)
    }
}

/// No weight may be larger than this.
const MOST: f64 = 1000.0;

tuning! {
    // What decides the order of things

    /// Weight of closeness in meaning to what was typed.
    meaning: f64 = 15.0, 0, MOST;
    /// Weight of the words it shares with what was typed.
    words: f64 = 3.0, 0, MOST;
    /// Weight of what others opened after typing something like it. 0 leaves earlier visits out.
    visits: f64 = 8.0, 0, MOST;
    /// Weight of what a recommender says this person likes.
    likes: f64 = 2.0, 0, MOST;
    /// How much each layer of a context counts, next to the one before it.
    fade: f64 = 0.4, 0, 1;
    /// How far to distrust closeness in meaning when what was typed shares no word with anything. In
    /// tests the right thing was then among the 20 closest one time in five.
    doubt: f64 = 0.8, 0, 1;

    // What earlier visits say

    /// What happens when people who typed the same opened different things. At 0 those things divide
    /// the weight of `visits`, so each gets little. At 1 every one that is opened as often as the
    /// first gets all of it. More helps things with visits, and holds back those nobody has opened yet.
    split: f64 = 0.5, 0, 1;
    /// How many visits that opened nothing to add, so that one or two do not decide. In tests 0.5
    /// helped a little more, but pushed down things that nobody had opened yet.
    caution: f64 = 2.0, 0, MOST;
    /// Words less close in meaning than this have nothing to do with each other.
    alike: f64 = 0.3, 0, 0.99;
    /// The latest visits count. Older ones make room for them.
    remembered: usize = 20_000, 1, 10_000_000;

    // The start screen of `place`

    /// It has at least this many lines, with the last one, which opens the whole menu.
    shortest: usize = 5, 1, 1_000_000;
    /// And at most this many.
    longest: usize = 20, 1, 1_000_000;
    /// Things against headings: 0 shows headings only, and 1 things only. It is how often people are
    /// taken to pick the wrong heading.
    things: f64 = 0.5, 0, 1;
    /// How much a language model's guess counts, against going by meaning alone.
    trust: f64 = 0.5, 0, 1;
    /// At most this many things that serve the same need, but were not asked for.
    suggestions: usize = 5, 0, 1_000_000;
    /// A suggestion must serve a need at least this close to what was typed.
    related: f64 = 0.35, -1, 1;
    /// Of suggestions closer to each other than this, only one shows.
    copies: f64 = 0.85, -1, 1;

    // How the menu changes at a retrain

    /// This many must have browsed to a thing before visits can give it another home.
    people: usize = 20, 1, 1_000_000;
    /// And this share of them, beyond luck, must have looked there first.
    share: f64 = 0.1, 0, 1;
    /// Another way to look, such as by author, needs this share of people to get a branch. This
    /// counts when a menu is first built, too.
    way: f64 = 0.1, 0, 1;
    /// The model's guess at that share counts as much as this many visits.
    guess: f64 = 50.0, 1, 1_000_000;
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn from(value: Value) -> Result<Tuning> {
        Tuning::from_settings(value.as_object().unwrap())
    }

    #[test]
    fn only_what_differs_is_kept() {
        let tuning = from(json!({"visits": 4, "longest": 9})).unwrap();
        assert_eq!(Value::Object(tuning.settings(true)), json!({"visits": 4.0, "longest": 9}));
        assert_eq!(from(Value::Object(tuning.settings(false))).unwrap(), tuning);
    }

    #[test]
    fn values_that_make_no_sense_are_refused() {
        assert_eq!(from(json!({"fade": 2})).unwrap_err().kind, Kind::Value);
        assert_eq!(from(json!({"fade": "much"})).unwrap_err().kind, Kind::Type);
        assert_eq!(from(json!({"people": 2.5})).unwrap_err().kind, Kind::Type);
        assert_eq!(from(json!({"shortest": 30})).unwrap_err().kind, Kind::Value);
        assert_eq!(from(json!({"color": 1})).unwrap_err().kind, Kind::Type);
    }
}
