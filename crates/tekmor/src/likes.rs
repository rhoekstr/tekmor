//! What a recommender says about one person, turned into something every ranking can use.

use std::collections::HashMap;
use std::sync::Arc;

use crate::desk::{Answer, Desk, Need, Scored, Spot};
use crate::error::{Error, Result};
use crate::items::Id;
use crate::text::quoted;

/// Where the scores for one question come from.
#[derive(Clone, Debug, Default)]
pub enum Likes {
    #[default]
    None,
    Scores(Scored),
    /// A function of the app's own, which gives them for one spot in the menu.
    Ask,
}

impl Likes {
    /// The scores for this spot. A recommender that fails is left out, as the menu works without.
    pub async fn at(
        self,
        desk: &Desk,
        texts: &[String],
        path: Vec<Id>,
        items: Arc<Vec<Id>>,
    ) -> Result<Scored> {
        match self {
            Self::None => Ok(Scored::new()),
            Self::Scores(scores) => match scores.iter().find(|(_, score)| score.is_nan()) {
                Some((id, _)) => {
                    Err(Error::value(format!("The score of item {} is not a number.", quoted(id))))
                }
                None => Ok(scores),
            },
            Self::Ask => {
                let spot = Spot { texts: texts.to_vec(), path, items };
                Ok(match desk.get(Need::Likes(spot)).await {
                    Ok(Answer::Scores(scores)) if !scores.values().any(|score| score.is_nan()) => scores,
                    _ => Scored::new(),
                })
            }
        }
    }
}

/// How much each entry is liked: the share of the menu that scores lower.
///
/// So only the order counts. Every recommender has a scale of its own, and many give numbers that mean
/// nothing outside it. An item without a score is below every other, as is one that was ruled out with
/// minus infinity.
pub fn strengths(scores: &Scored, row_of: &HashMap<Id, usize>, size: usize) -> Vec<f64> {
    let mut best = vec![f64::NEG_INFINITY; size];
    for (id, &score) in scores {
        if let Some(&row) = row_of.get(id) {
            best[row] = best[row].max(score);
        }
    }
    let mut order = best.clone();
    order.sort_by(f64::total_cmp);
    let lower = |score: &f64| order.partition_point(|other| other < score);
    best.iter().map(|score| lower(score) as f64 / size as f64).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_order_counts() {
        let rows = HashMap::from([("a".into(), 0), ("b".into(), 1), ("b2".into(), 1)]);
        let scores = [("a", 5.0), ("b", -1e9), ("b2", 900.0), ("gone", 1.0)];
        let scores = scores.iter().map(|(id, score)| ((*id).into(), *score)).collect();
        assert_eq!(strengths(&scores, &rows, 4), [0.5, 0.75, 0.0, 0.0]);
        assert_eq!(strengths(&Scored::new(), &rows, 2), [0.0, 0.0]);
    }
}
