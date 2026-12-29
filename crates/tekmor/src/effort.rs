//! The cost of finding something, counted in options read.

use std::collections::HashMap;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};

use crate::error::{Error, Result};
use crate::menu::{LARGEST_MENU, MIN_CATEGORY_SIZE};

/// This many things are never divided.
const SMALLEST_MENU: usize = 5;

/// What opening a menu, reading a line and going back cost a person.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct EffortModel {
    pub open_cost: f64,
    pub read_cost: f64,
    pub back_in_opens: f64,
}

impl Default for EffortModel {
    fn default() -> Self {
        Self { open_cost: 18.0, read_cost: 1.0, back_in_opens: 2.0 }
    }
}

impl EffortModel {
    pub fn checked(self) -> Result<Self> {
        let costs = [self.open_cost, self.read_cost, self.back_in_opens];
        if costs.iter().all(|cost| (0.0..1e9).contains(cost)) && self.read_cost > 0.0 {
            return Ok(self);
        }
        Err(Error::value(
            "Costs must be from zero to a billion, and reading an option must cost something.",
        ))
    }

    pub fn back_cost(&self) -> f64 {
        self.back_in_opens * self.open_cost
    }

    /// Open one menu and read all of its options.
    pub fn opening(&self, options: usize) -> f64 {
        self.open_cost + self.read_cost * options as f64
    }

    /// Solve `n * (ln n - 1) = open cost / read cost` for the menu size `n`.
    pub fn best_size(&self) -> f64 {
        let target = self.open_cost / self.read_cost;
        let e = std::f64::consts::E;
        let (mut low, mut high) = (e, f64::max(10.0, target + e * e));
        for _ in 0..100 {
            let middle = (low + high) / 2.0;
            if middle * (middle.ln() - 1.0) < target {
                low = middle;
            } else {
                high = middle;
            }
        }
        (low + high) / 2.0
    }

    /// The effort charged for a goal nobody reached: that many openings of a best-size menu.
    pub fn giving_up(&self, moves: usize) -> f64 {
        moves as f64 * self.opening(self.best_whole_size())
    }

    fn best_whole_size(&self) -> usize {
        self.best_size().round_ties_even() as usize
    }
}

/// Chooses how many options a menu should have, from the effort formula alone.
///
/// `miss_rate` is how often a person picks the wrong heading. Whoever does looks around in there, and
/// often in the next one too, so one miss costs `lost` openings with a step back. The more that is,
/// the fewer levels a menu should have. Both were measured on simulated people.
pub struct MenuSizer {
    pub effort: EffortModel,
    miss_rate: f64,
    lost: f64,
    /// The answers so far, because each needs those for smaller lists.
    known: Mutex<HashMap<usize, (f64, usize)>>,
}

impl MenuSizer {
    pub fn new(effort: EffortModel) -> Self {
        Self::with(effort, 0.2, 2.9)
    }

    pub fn with(effort: EffortModel, miss_rate: f64, lost: f64) -> Self {
        Self { effort, miss_rate, lost, known: Mutex::default() }
    }

    /// Expected effort to find one of this many things, starting from the menu that holds them.
    pub fn cost(&self, items: usize) -> f64 {
        self.worked_out(items).0
    }

    /// How many categories to divide this many things into, or 0 to list them all.
    pub fn ways(&self, items: usize) -> usize {
        self.worked_out(items).1
    }

    fn worked_out(&self, items: usize) -> (f64, usize) {
        if let Some(known) = self.known.lock().unwrap().get(&items) {
            return *known;
        }
        let flat = self.effort.opening(items);
        let most = LARGEST_MENU.min(items / MIN_CATEGORY_SIZE);
        let mut found = (flat, 0);
        if most >= 2 && items > SMALLEST_MENU {
            for ways in 2..=most {
                let layered = self.layered(items, ways);
                if layered < found.0 {
                    found = (layered, ways);
                }
            }
        }
        self.known.lock().unwrap().insert(items, found);
        found
    }

    fn layered(&self, items: usize, ways: usize) -> f64 {
        let below = self.cost(items.div_ceil(ways));
        self.effort.opening(ways) + self.miss_rate * self.wasted() + below
    }

    /// Expected effort through a menu whose categories have these sizes and mislead this often.
    pub fn expected(&self, sizes: &[usize], miss_rate: f64) -> f64 {
        let total: usize = sizes.iter().sum();
        let below: f64 = sizes.iter().map(|&size| size as f64 * self.cost(size)).sum();
        self.effort.opening(sizes.len()) + miss_rate * self.wasted() + below / total as f64
    }

    /// Whether a list of this many things should also hold one that this share of the people who want
    /// it look for there first. It spares them a wrong turn, and everyone who opens the list reads
    /// one more line. When all things are wanted alike, that is as many people as there are things.
    pub fn pays(&self, share: f64, size: usize) -> bool {
        share * self.wasted() > (size + 1) as f64 * self.effort.read_cost
    }

    /// What one wrong turn costs.
    pub fn wasted(&self) -> f64 {
        self.lost * (self.effort.opening(self.effort.best_whole_size()) + self.effort.back_cost())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_lists_stay_whole_and_long_ones_are_divided() {
        let sizer = MenuSizer::new(EffortModel::default());
        assert_eq!((sizer.ways(5), sizer.ways(74)), (0, 0));
        assert!(sizer.ways(75) >= 2);
        assert!((3..=LARGEST_MENU).contains(&sizer.ways(5000)));
    }

    #[test]
    fn costs_that_make_no_sense_are_refused() {
        let effort = EffortModel::default();
        assert!(EffortModel { read_cost: 0.0, ..effort }.checked().is_err());
        assert!(EffortModel { open_cost: f64::NAN, ..effort }.checked().is_err());
    }
}
