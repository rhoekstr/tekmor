//! Numbers by chance that are the same on every machine, so that a build can be repeated.
//!
//! `Shuffler` gives the same samples as Python's `random`, and `Dice` the same draws as NumPy's
//! default generator with seed zero. Model replies are kept by their exact prompt, and samples are
//! part of prompts, so replies kept by earlier versions still count.

const SIZE: usize = 624;

/// The Mersenne Twister, for samples and shuffles.
pub struct Shuffler {
    state: [u32; SIZE],
    next: usize,
}

impl Shuffler {
    pub fn new(seed: usize) -> Self {
        let seed = seed as u64;
        let (low, high) = (seed as u32, (seed >> 32) as u32);
        let key = if high == 0 { vec![low] } else { vec![low, high] };
        let mut state = [0u32; SIZE];
        state[0] = 19_650_218;
        for i in 1..SIZE {
            state[i] = mixed(state[i - 1], 1_812_433_253).wrapping_add(i as u32);
        }
        let (mut i, mut j) = (1, 0);
        for _ in 0..SIZE.max(key.len()) {
            state[i] =
                (state[i] ^ mixed(state[i - 1], 1_664_525)).wrapping_add(key[j]).wrapping_add(j as u32);
            (i, j) = (i + 1, (j + 1) % key.len());
            if i == SIZE {
                (state[0], i) = (state[SIZE - 1], 1);
            }
        }
        for _ in 1..SIZE {
            state[i] = (state[i] ^ mixed(state[i - 1], 1_566_083_941)).wrapping_sub(i as u32);
            i += 1;
            if i == SIZE {
                (state[0], i) = (state[SIZE - 1], 1);
            }
        }
        state[0] = 0x8000_0000;
        Self { state, next: SIZE }
    }

    fn draw(&mut self) -> u32 {
        if self.next == SIZE {
            for i in 0..SIZE {
                let y = (self.state[i] & 0x8000_0000) | (self.state[(i + 1) % SIZE] & 0x7fff_ffff);
                let odd = if y & 1 == 1 { 0x9908_b0df } else { 0 };
                self.state[i] = self.state[(i + 397) % SIZE] ^ (y >> 1) ^ odd;
            }
            self.next = 0;
        }
        let mut y = self.state[self.next];
        self.next += 1;
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c_5680;
        y ^= (y << 15) & 0xefc6_0000;
        y ^ (y >> 18)
    }

    /// A number below this one, which is at least one.
    fn below(&mut self, limit: usize) -> usize {
        let bits = usize::BITS - limit.leading_zeros();
        loop {
            let found = (self.draw() >> (32 - bits)) as usize;
            if found < limit {
                return found;
            }
        }
    }

    pub fn shuffle<T>(&mut self, things: &mut [T]) {
        for last in (1..things.len()).rev() {
            let other = self.below(last + 1);
            things.swap(last, other);
        }
    }

    /// This many of the things, or all of them when there are fewer, in a mixed order.
    pub fn sample<T: Clone>(&mut self, things: &[T], count: usize) -> Vec<T> {
        let (size, count) = (things.len(), count.min(things.len()));
        let mut pool_is_smaller = 21;
        if count > 5 {
            pool_is_smaller += 4usize.pow(((count * 3) as f64).log(4.0).ceil() as u32);
        }
        if size <= pool_is_smaller {
            let mut pool = things.to_vec();
            return (0..count)
                .map(|taken| {
                    let at = self.below(size - taken);
                    let picked = pool[at].clone();
                    pool[at] = pool[size - taken - 1].clone();
                    picked
                })
                .collect();
        }
        let mut used = std::collections::HashSet::new();
        (0..count)
            .map(|_| loop {
                let at = self.below(size);
                if used.insert(at) {
                    return things[at].clone();
                }
            })
            .collect()
    }
}

fn mixed(before: u32, by: u32) -> u32 {
    (before ^ (before >> 30)).wrapping_mul(by)
}

/// A PCG64 generator that always starts from the same place, for the first look at groups.
pub struct Dice {
    state: u128,
    half: Option<u32>,
}

impl Default for Dice {
    fn default() -> Self {
        Self { state: 35_399_562_948_360_463_058_890_781_895_381_311_971, half: None }
    }
}

impl Dice {
    const STEP: u128 = 0x2360_ed05_1fc6_5da4_4385_df64_9fcc_f645;
    const ADD: u128 = 87_136_372_517_582_989_555_478_159_403_783_844_777;

    fn draw(&mut self) -> u64 {
        self.state = self.state.wrapping_mul(Self::STEP).wrapping_add(Self::ADD);
        let folded = (self.state >> 64) as u64 ^ self.state as u64;
        folded.rotate_right((self.state >> 122) as u32)
    }

    fn draw_half(&mut self) -> u32 {
        if let Some(half) = self.half.take() {
            return half;
        }
        let both = self.draw();
        self.half = Some((both >> 32) as u32);
        both as u32
    }

    /// From zero up to, but not including, one.
    fn fraction(&mut self) -> f64 {
        (self.draw() >> 11) as f64 / (1u64 << 53) as f64
    }

    pub fn below(&mut self, limit: usize) -> usize {
        if limit < 2 {
            return 0;
        }
        let limit = limit as u32;
        let mut wide = u64::from(self.draw_half()) * u64::from(limit);
        if (wide as u32) < limit {
            let least = limit.wrapping_neg() % limit;
            while (wide as u32) < least {
                wide = u64::from(self.draw_half()) * u64::from(limit);
            }
        }
        (wide >> 32) as usize
    }

    /// One of the rows, by these chances. They need not add up to one.
    pub fn weighted(&mut self, chances: &[f32]) -> usize {
        let mut total = 0.0;
        let sums: Vec<f64> = chances
            .iter()
            .map(|&chance| {
                total += f64::from(chance);
                total
            })
            .collect();
        let at = self.fraction();
        sums.partition_point(|sum| sum / total <= at).min(chances.len() - 1)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn samples_are_those_of_python() {
        let few: Vec<usize> = (0..100).collect();
        assert_eq!(Shuffler::new(7).sample(&few, 5), [41, 19, 50, 83, 6]);
        let many: Vec<usize> = (0..2000).collect();
        let picked = Shuffler::new(500).sample(&many, 40);
        assert_eq!(picked[..8], [1632, 945, 1944, 1078, 1184, 959, 523, 1301]);
        assert_eq!(picked[36..], [998, 238, 1730, 1822]);
        let mut ten: Vec<usize> = (0..10).collect();
        Shuffler::new(10).shuffle(&mut ten);
        assert_eq!(ten, [5, 2, 7, 1, 8, 4, 3, 6, 0, 9]);
    }

    #[test]
    fn draws_are_those_of_numpy() {
        let mut dice = Dice::default();
        assert_eq!([dice.below(1000), dice.below(1000), dice.below(1000)], [850, 636, 511]);
        assert!((dice.fraction() - 0.040_973_523_936_194_69).abs() < 1e-15);
        let mut dice = Dice::default();
        assert_eq!(dice.below(77), 65);
        let drawn: Vec<usize> = (0..12).map(|_| dice.weighted(&[0.1, 0.2, 0.3, 0.4])).collect();
        assert_eq!(drawn, [1, 0, 0, 3, 3, 3, 3, 2, 3, 3, 0, 3]);
        assert_eq!((dice.below(1_000_000), dice.below(3)), (636_961, 1));
    }
}
