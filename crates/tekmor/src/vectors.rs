//! Texts as vectors, which are close together when the texts mean much the same.

use std::cmp::Ordering;

/// Rows of numbers, one for each text.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Matrix {
    width: usize,
    numbers: Vec<f32>,
}

/// Below this much work, sharing it between threads costs more than it saves.
const WORTH_SHARING: usize = 4_000_000;

impl Matrix {
    pub fn new(width: usize, numbers: Vec<f32>) -> Self {
        debug_assert!(width == 0 || numbers.len() % width == 0);
        Self { width, numbers }
    }

    pub fn from_rows<'a>(rows: impl IntoIterator<Item = &'a [f32]>) -> Self {
        let mut made = Self::default();
        for row in rows {
            made.push(row);
        }
        made
    }

    pub fn push(&mut self, row: &[f32]) {
        debug_assert!(self.numbers.is_empty() || self.width == row.len());
        self.width = row.len();
        self.numbers.extend_from_slice(row);
    }

    pub fn width(&self) -> usize {
        self.width
    }

    pub fn len(&self) -> usize {
        self.numbers.len().checked_div(self.width).unwrap_or(0)
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    pub fn row(&self, n: usize) -> &[f32] {
        &self.numbers[n * self.width..(n + 1) * self.width]
    }

    pub fn row_mut(&mut self, n: usize) -> &mut [f32] {
        &mut self.numbers[n * self.width..(n + 1) * self.width]
    }

    pub fn rows(&self) -> impl Iterator<Item = &[f32]> {
        self.numbers.chunks_exact(self.width.max(1))
    }

    /// How close each row is to this vector.
    pub fn times(&self, vector: &[f32]) -> Vec<f32> {
        self.rows().map(|row| dot(row, vector)).collect()
    }

    /// How close each row is to each row of the other, a row for each row here.
    pub fn closeness(&self, other: &Self) -> Self {
        let columns = other.len();
        let mut numbers = vec![0.0; self.len() * columns];
        in_shares(&mut numbers, columns, self.numbers.len() * columns, |at, made| {
            for (column, b) in other.rows().enumerate() {
                made[column] = dot(self.row(at), b);
            }
        });
        Self { width: columns, numbers }
    }

    /// The middle of some rows.
    pub fn mean(&self, rows: impl IntoIterator<Item = usize>) -> Vec<f32> {
        let (mut sum, mut count) = (vec![0.0f32; self.width], 0);
        for row in rows {
            for (total, value) in sum.iter_mut().zip(self.row(row)) {
                *total += value;
            }
            count += 1;
        }
        for value in &mut sum {
            *value /= count as f32;
        }
        sum
    }
}

/// Fills rows of `made`, each `width` long, on several threads when there is enough to do.
fn in_shares<T: Send>(made: &mut [T], width: usize, work: usize, fill: impl Fn(usize, &mut [T]) + Sync) {
    if width == 0 {
        return;
    }
    let threads = threads_for(work);
    if threads < 2 {
        made.chunks_exact_mut(width).enumerate().for_each(|(at, row)| fill(at, row));
        return;
    }
    let share = (made.len() / width).div_ceil(threads);
    std::thread::scope(|scope| {
        for (part, rows) in made.chunks_mut(share * width).enumerate() {
            let fill = &fill;
            scope.spawn(move || {
                for (n, row) in rows.chunks_exact_mut(width).enumerate() {
                    fill(part * share + n, row);
                }
            });
        }
    });
}

fn threads_for(work: usize) -> usize {
    if cfg!(target_family = "wasm") || work < WORTH_SHARING {
        return 1;
    }
    std::thread::available_parallelism().map_or(1, |n| n.get().min(8))
}

/// The sum of the products. In lanes, so that a processor can do several at once.
pub fn dot(a: &[f32], b: &[f32]) -> f32 {
    const LANES: usize = 16;
    let (heads, others) = (a.chunks_exact(LANES), b.chunks_exact(LANES));
    let rest: f32 = heads.remainder().iter().zip(others.remainder()).map(|(x, y)| x * y).sum();
    let mut sums = [0.0f32; LANES];
    for (x, y) in heads.zip(others) {
        for lane in 0..LANES {
            sums[lane] += x[lane] * y[lane];
        }
    }
    sums.iter().sum::<f32>() + rest
}

/// Moves this direction toward another, by this share of the way.
pub fn toward(vector: &mut [f32], other: &[f32], share: f64) {
    let share = share as f32;
    vector.iter_mut().zip(other).for_each(|(one, other)| *one += share * (other - *one));
    unit(vector);
}

/// Makes a vector one long. One of only zeros stays as it is.
pub fn unit(vector: &mut [f32]) {
    let length = dot(vector, vector).sqrt().max(1e-12);
    for value in vector {
        *value /= length;
    }
}

/// The largest first, and of equal ones the one that came first.
pub fn largest_first<T: PartialOrd>(a: &T, b: &T) -> Ordering {
    b.partial_cmp(a).unwrap_or(Ordering::Equal)
}

/// The places of the values, the largest first and equal ones in order.
pub fn ranked<T: PartialOrd>(values: &[T]) -> Vec<usize> {
    let mut order: Vec<usize> = (0..values.len()).collect();
    order.sort_by(|&a, &b| largest_first(&values[a], &values[b]));
    order
}

/// The place of the largest value, the first when several are equal.
pub fn largest<T: PartialOrd + Copy>(values: &[T]) -> usize {
    let mut best = 0;
    for (at, value) in values.iter().enumerate().skip(1) {
        if *value > values[best] {
            best = at;
        }
    }
    best
}

/// The closest other rows for each of `rows`, closest first and equal ones in order.
pub fn nearest(vectors: &Matrix, rows: &[usize], count: usize) -> Vec<Vec<usize>> {
    let count = count.min(vectors.len().saturating_sub(1));
    if count == 0 {
        return vec![Vec::new(); rows.len()];
    }
    let mut made = vec![0usize; rows.len() * count];
    let work = rows.len() * vectors.len() * vectors.width();
    in_shares(&mut made, count, work, |at, found| {
        let own = rows[at];
        let mut best: Vec<(f32, usize)> = Vec::with_capacity(count + 1);
        for (other, vector) in vectors.rows().enumerate() {
            if other == own {
                continue;
            }
            let close = dot(vectors.row(own), vector);
            if best.len() == count && close <= best[count - 1].0 {
                continue;
            }
            best.insert(best.partition_point(|(value, _)| *value >= close), (close, other));
            best.truncate(count);
        }
        for (place, (_, other)) in found.iter_mut().zip(best) {
            *place = other;
        }
    });
    made.chunks_exact(count).map(<[usize]>::to_vec).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nearest_are_closest_first_and_equal_ones_in_order() {
        let vectors = Matrix::new(2, vec![1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.8, 0.6, 1.0, 0.0]);
        assert_eq!(nearest(&vectors, &[0, 1], 3), [vec![2, 4, 3], vec![3, 0, 2]]);
        assert_eq!(nearest(&vectors, &[0], 99)[0].len(), 4);
        assert_eq!(nearest(&Matrix::new(2, vec![1.0, 0.0]), &[0], 5), [Vec::<usize>::new()]);
    }

    #[test]
    fn a_long_product_is_the_sum_of_its_parts() {
        let a: Vec<f32> = (0..37).map(|n| n as f32).collect();
        assert_eq!(dot(&a, &a), (0..37).map(|n| (n * n) as f32).sum::<f32>());
    }

    #[test]
    fn sharing_the_work_changes_nothing() {
        let numbers = (0..3000 * 64).map(|n| ((n * 7919) % 101) as f32 / 101.0).collect();
        let vectors = Matrix::new(64, numbers);
        let close = vectors.closeness(&vectors);
        assert_eq!(close.row(1234)[77], dot(vectors.row(1234), vectors.row(77)));
    }
}
