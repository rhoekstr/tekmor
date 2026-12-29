//! Divide items into groups of similar meaning, with limits on how lopsided the groups can be.

use crate::chance::Dice;
use crate::menu::MIN_CATEGORY_SIZE;
use crate::vectors::{largest, ranked, unit, Matrix};

const ROUNDS: usize = 25;

/// Give each row its best column, but no column more than `room` rows.
///
/// Rows with the most to lose from a second choice go first.
pub fn nearest_with_room(scores: &Matrix, room: usize) -> Vec<usize> {
    if scores.width() < 2 {
        return vec![0; scores.len()];
    }
    let order: Vec<Vec<usize>> = scores.rows().map(ranked).collect();
    let regret: Vec<f32> =
        scores.rows().zip(&order).map(|(row, order)| row[order[0]] - row[order[1]]).collect();
    let mut left = vec![room; scores.width()];
    let mut groups = vec![0; scores.len()];
    for row in ranked(&regret) {
        let group = order[row].iter().copied().find(|&group| left[group] > 0).unwrap_or(order[row][0]);
        groups[row] = group;
        left[group] = left[group].saturating_sub(1);
    }
    groups
}

/// Move the members of groups that are too small to their next best group.
pub fn absorb_small(mut groups: Vec<usize>, scores: &Matrix) -> Vec<usize> {
    loop {
        let mut sizes = vec![0; scores.width()];
        groups.iter().for_each(|&group| sizes[group] += 1);
        let used: Vec<usize> = (0..sizes.len()).filter(|&group| sizes[group] > 0).collect();
        let small = used.iter().copied().filter(|&group| sizes[group] < MIN_CATEGORY_SIZE);
        let Some(gone) = small.min_by_key(|&group| sizes[group]).filter(|_| used.len() > 1) else {
            return groups;
        };
        let open: Vec<usize> = used.into_iter().filter(|&group| group != gone).collect();
        for (row, group) in groups.iter_mut().enumerate().filter(|(_, group)| **group == gone) {
            let row = scores.row(row);
            *group = open[largest(&open.iter().map(|&at| row[at]).collect::<Vec<_>>())];
        }
    }
}

pub fn room_for(items: usize, ways: usize, slack: f64) -> usize {
    MIN_CATEGORY_SIZE.max((slack * items as f64 / ways as f64).ceil() as usize)
}

/// K-means on directions, with a size limit of `slack` times an even share.
pub fn split(vectors: &Matrix, ways: usize, slack: f64) -> Vec<usize> {
    let mut dice = Dice::default();
    let mut centers = Matrix::from_rows([vectors.row(dice.below(vectors.len()))]);
    let mut closest = vectors.times(centers.row(0));
    while centers.len() < ways {
        let far: Vec<f32> = closest.iter().map(|close| (1.0 - close).max(0.0).powi(2)).collect();
        let total: f32 = far.iter().sum();
        let next = if total > 0.0 {
            dice.weighted(&far.iter().map(|far| far / total).collect::<Vec<_>>())
        } else {
            dice.below(vectors.len())
        };
        centers.push(vectors.row(next));
        for (best, close) in closest.iter_mut().zip(vectors.times(vectors.row(next))) {
            *best = best.max(close);
        }
    }
    let room = room_for(vectors.len(), ways, slack);
    let mut groups = Vec::new();
    for _ in 0..ROUNDS {
        let new = nearest_with_room(&vectors.closeness(&centers), room);
        if new == groups {
            break;
        }
        groups = new;
        for (group, rows) in rows_of(&groups, ways).into_iter().enumerate() {
            if !rows.is_empty() {
                let mut middle = vectors.mean(rows);
                unit(&mut middle);
                centers.row_mut(group).copy_from_slice(&middle);
            }
        }
    }
    absorb_small(groups, &vectors.closeness(&centers))
}

/// The rows in each of so many groups.
pub fn rows_of(groups: &[usize], count: usize) -> Vec<Vec<usize>> {
    let mut rows = vec![Vec::new(); count];
    for (row, &group) in groups.iter().enumerate() {
        rows[group].push(row);
    }
    rows
}

/// Numbers the groups again without gaps, and says which number each had before.
pub fn renumbered(groups: &[usize]) -> (Vec<usize>, Vec<usize>) {
    let mut used = groups.to_vec();
    used.sort_unstable();
    used.dedup();
    let numbers = groups.iter().map(|group| used.partition_point(|old| old < group)).collect();
    (numbers, used)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn directions(count: usize) -> Matrix {
        let turn = |n: usize| (n % 3) as f32 * 2.0 + (n / 3) as f32 * 0.01;
        Matrix::new(2, (0..count).flat_map(|n| [turn(n).cos(), turn(n).sin()]).collect())
    }

    #[test]
    fn things_that_point_the_same_way_stay_together() {
        let groups = split(&directions(30), 3, 1.6);
        assert!((0..30).all(|n| groups[n] == groups[n % 3]));
        assert_eq!(renumbered(&groups).1.len(), 3);
    }

    #[test]
    fn no_group_gets_more_than_its_room() {
        let scores = Matrix::new(2, vec![0.9, 0.1, 0.8, 0.2, 0.7, 0.6, 0.9, 0.0]);
        assert_eq!(nearest_with_room(&scores, 2), [0, 1, 1, 0]);
    }

    #[test]
    fn small_groups_join_their_next_best() {
        let scores = Matrix::new(
            3,
            [[0.9, 0.1, 0.0]; 3]
                .iter()
                .chain(&[[0.0, 0.9, 0.5]; 3])
                .chain(&[[0.1, 0.2, 0.9]])
                .flatten()
                .copied()
                .collect(),
        );
        assert_eq!(absorb_small(vec![0, 0, 0, 1, 1, 1, 2], &scores), [0, 0, 0, 1, 1, 1, 1]);
        assert_eq!(absorb_small(vec![0, 0], &scores), [0, 0]);
    }
}
