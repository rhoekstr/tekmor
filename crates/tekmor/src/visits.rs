//! What an app reports about the people who used a menu.

use serde::{Deserialize, Serialize};

use crate::items::Id;

/// One person's path: what they chose, in order, and the item they ended up opening, if any.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Visit {
    pub chosen: Vec<Id>,
    pub found: Option<Id>,
    /// What they typed. Kept only when the app passes it, because it can describe a person.
    pub context: Option<String>,
}

impl Visit {
    /// The same, where a text with nothing in it counts as none.
    pub fn new(chosen: Vec<Id>, found: Option<Id>, context: Option<String>) -> Self {
        let context = context.filter(|text| !text.is_empty());
        Self { chosen, found: found.filter(|id| !id.is_empty()), context }
    }
}
