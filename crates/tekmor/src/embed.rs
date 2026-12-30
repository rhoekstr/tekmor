//! Turns texts into vectors, and remembers them.

use std::collections::{HashMap, HashSet, VecDeque};
use std::sync::{Arc, Mutex};

use serde_json::Value;

use crate::desk::{Answer, Desk, Need};
use crate::error::{Error, Result};
use crate::pieces::Pieces;
use crate::text;
use crate::vectors::{unit, Matrix};
use crate::wordsearch::plain_words;

/// The name of the embedder that needs no model.
pub const WORDS: &str = "words";
/// The name of the small model.
pub const SMALL: &str = "potion-base-8M";

enum Kind {
    /// An embedder of the app's own.
    Host,
    /// A table of pieces of words, each with its vector.
    Small(SmallModel),
    /// Only the words themselves.
    Words,
}

/// An embedding model, with the vectors it made most recently.
pub struct Embedder {
    /// Saved with a menu, because vectors from two models cannot be compared.
    pub name: String,
    kind: Kind,
    remember: usize,
    known: Mutex<Known>,
}

#[derive(Default)]
struct Known {
    vectors: HashMap<Arc<str>, Arc<[f32]>>,
    /// The oldest first.
    order: VecDeque<Arc<str>>,
    /// Bytes of text in them.
    size: usize,
    /// How many numbers a vector of this embedder has.
    width: Option<usize>,
}

impl Embedder {
    /// Vectors remembered unless the app says otherwise.
    pub const REMEMBERED: usize = 100_000;
    /// Bytes of text remembered. Nothing else limits how much someone may type.
    const LARGEST: usize = 64 << 20;

    pub fn host(name: impl Into<String>, remember: usize) -> Self {
        Self::new(name.into(), Kind::Host, remember)
    }

    /// The small model, from the two files it is published as.
    pub fn small(tokenizer: &[u8], weights: &[u8]) -> Result<Self> {
        let model = SmallModel::read(tokenizer, weights)
            .ok_or_else(|| Error::other("These are not the files of the embedding model."))?;
        Ok(Self::new(SMALL.into(), Kind::Small(model), Self::REMEMBERED))
    }

    /// Goes by shared words alone, so it needs no model and nothing to download.
    pub fn words() -> Self {
        Self::new(WORDS.into(), Kind::Words, Self::REMEMBERED)
    }

    fn new(name: String, kind: Kind, remember: usize) -> Self {
        Self { name, kind, remember, known: Mutex::default() }
    }

    /// Whether its vectors say more than which words two texts share.
    pub fn knows_meaning(&self) -> bool {
        !matches!(self.kind, Kind::Words)
    }

    /// One unit vector for each text.
    pub async fn vectors<T: AsRef<str>>(&self, desk: &Desk, texts: &[T]) -> Result<Matrix> {
        let mut found: Vec<Option<Arc<[f32]>>> = {
            let known = self.known.lock().unwrap();
            texts.iter().map(|text| known.vectors.get(text.as_ref()).cloned()).collect()
        };
        let missing: Vec<usize> = (0..texts.len()).filter(|&n| found[n].is_none()).collect();
        if !missing.is_empty() {
            let mut seen = HashSet::new();
            let new: Vec<Arc<str>> = missing
                .iter()
                .map(|&n| texts[n].as_ref())
                .filter(|text| seen.insert(*text))
                .map(Arc::from)
                .collect();
            let made = self.make(desk, new).await?;
            self.keep(&made)?;
            for n in missing {
                found[n] = made.get(texts[n].as_ref()).cloned();
            }
        }
        let found: Vec<Arc<[f32]>> = found.into_iter().flatten().collect();
        Ok(Matrix::from_rows(found.iter().map(|row| &**row)))
    }

    /// Vectors for texts that are not known yet.
    async fn make(&self, desk: &Desk, texts: Vec<Arc<str>>) -> Result<HashMap<Arc<str>, Arc<[f32]>>> {
        let mut made = match &self.kind {
            Kind::Small(model) => model.vectors(&texts),
            Kind::Words => Matrix::new(WIDTH, texts.iter().flat_map(|text| by_words(text)).collect()),
            Kind::Host => match desk.get(Need::Vectors(texts.clone())).await? {
                Answer::Vectors(made) if made.len() == texts.len() => made,
                Answer::Vectors(made) => {
                    return Err(Error::other(format!(
                        "The embedder returned {} rows for {} texts. It must return one row for each text.",
                        made.len(),
                        texts.len()
                    )))
                }
                _ => return Err(Error::other("The embedder must return rows of numbers.")),
            },
        };
        for row in 0..made.len() {
            let row = made.row_mut(row);
            // A model may give no numbers for a text without known words. All zeros is close to
            // nothing, where the other would spoil every comparison.
            if row.iter().any(|value| !value.is_finite()) {
                row.fill(0.0);
            }
            unit(row);
        }
        Ok(texts.into_iter().zip(made.rows().map(Arc::from)).collect())
    }

    fn keep(&self, made: &HashMap<Arc<str>, Arc<[f32]>>) -> Result<()> {
        let mut known = self.known.lock().unwrap();
        let Known { vectors, order, size, width } = &mut *known;
        for vector in made.values() {
            // An app's own embedder may move to another model without a new name.
            if *width.get_or_insert(vector.len()) != vector.len() {
                return Err(Error::other(format!(
                    "Not all vectors by {} have the same length. Were some kept in a file by another model \
                     with that name?",
                    self.name
                )));
            }
        }
        for (text, vector) in made {
            if vectors.insert(text.clone(), vector.clone()).is_none() {
                *size += text.len();
                order.push_back(text.clone());
            }
        }
        while order.len() > self.remember || *size > Self::LARGEST {
            let oldest = order.pop_front().expect("there is more than nothing");
            *size -= oldest.len();
            vectors.remove(&oldest);
        }
        Ok(())
    }
}

/// How many numbers say which words a text has.
const WIDTH: usize = 512;

/// A vector that is close to those of texts with the same words, and in part to those with words that
/// begin the same.
fn by_words(text: &str) -> Vec<f32> {
    let mut row = vec![0.0; WIDTH];
    for word in plain_words(text) {
        for part in [text::start(&word, 5), &word] {
            let hash = mixed(part);
            row[hash as usize % WIDTH] += if hash >> 63 == 0 { 1.0 } else { -1.0 };
        }
    }
    row
}

/// A number for a text that is the same on every machine: FNV-1a, with its bits mixed once more.
fn mixed(text: &str) -> u64 {
    let step = |hash: u64, byte: u8| (hash ^ u64::from(byte)).wrapping_mul(0x100_0000_01b3);
    let hash = text.bytes().fold(0xcbf2_9ce4_8422_2325, step);
    let hash = (hash ^ (hash >> 33)).wrapping_mul(0xff51_afd7_ed55_8ccd);
    hash ^ (hash >> 33)
}

/// A model that is a table: the vector of a text is the middle of those of its pieces.
struct SmallModel {
    pieces: Pieces,
    table: Matrix,
}

impl SmallModel {
    /// Pieces of a text that are read.
    const LONGEST: usize = 512;

    fn read(tokenizer: &[u8], weights: &[u8]) -> Option<Self> {
        let tokenizer: Value = serde_json::from_slice(tokenizer).ok()?;
        let model = &tokenizer["model"];
        let unknown = model["unk_token"].as_str()?;
        let known: HashMap<String, u32> = model["vocab"]
            .as_object()?
            .iter()
            .filter(|(piece, _)| *piece != unknown)
            .map(|(piece, number)| Some((piece.clone(), u32::try_from(number.as_u64()?).ok()?)))
            .collect::<Option<_>>()?;

        // A length, a description in JSON, and then the numbers themselves.
        let size = usize::try_from(u64::from_le_bytes(weights.get(..8)?.try_into().ok()?)).ok()?;
        let body = weights.get(8..)?;
        let header: Value = serde_json::from_slice(body.get(..size)?).ok()?;
        let entry = &header["embeddings"];
        let at = |list: &str, n: usize| usize::try_from(entry[list][n].as_u64()?).ok();
        let (rows, width) = (at("shape", 0)?, at("shape", 1)?);
        let numbers = body[size..].get(at("data_offsets", 0)?..at("data_offsets", 1)?)?;
        if entry["dtype"] != "F32" || width == 0 || numbers.len() != rows.checked_mul(width)? * 4 {
            return None;
        }
        if known.values().any(|&number| number as usize >= rows) {
            return None;
        }
        let numbers = numbers.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]]));
        Some(Self { pieces: Pieces::new(known), table: Matrix::new(width, numbers.collect()) })
    }

    fn vectors(&self, texts: &[Arc<str>]) -> Matrix {
        let mut made = Matrix::default();
        for text in texts {
            let pieces = self.pieces.of(text, Self::LONGEST);
            if pieces.is_empty() {
                made.push(&vec![0.0; self.table.width()]);
            } else {
                made.push(&self.table.mean(pieces.into_iter().map(|n| n as usize)));
            }
        }
        made
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desk::Job;
    use crate::vectors::dot;

    fn made(embedder: Embedder, texts: &'static [&'static str]) -> Matrix {
        Job::new(1, |desk| async move { embedder.vectors(&desk, texts).await })
            .run(|need| {
                let Need::Vectors(texts) = need else { panic!() };
                Ok(Answer::Vectors(Matrix::new(
                    2,
                    texts
                        .iter()
                        .flat_map(|t| [t.len() as f32, f32::NAN * (t.len() as f32 - 1.0)])
                        .map(|n| if n.is_nan() && texts.len() == 1 { 0.0 } else { n })
                        .collect(),
                )))
            })
            .unwrap()
    }

    #[test]
    fn a_vector_with_numbers_that_are_none_becomes_zeros() {
        assert_eq!(
            made(Embedder::host("own", 9), &["a", "bcd", "a"]).rows().map(|r| r.to_vec()).collect::<Vec<_>>(),
            vec![vec![0.0, 0.0]; 3]
        );
        assert_eq!(made(Embedder::host("own", 9), &["bcd"]).row(0), [1.0, 0.0]);
    }

    #[test]
    fn texts_with_the_same_words_are_close() {
        let rows = made(Embedder::words(), &["red apple", "apples, red", "blue car"]);
        assert!(dot(rows.row(0), rows.row(1)) > 0.5);
        assert!(dot(rows.row(0), rows.row(2)) < 0.3);
    }

    #[test]
    fn the_oldest_vectors_are_forgotten() {
        let embedder = Embedder::words();
        let embedder = Arc::new(Embedder { remember: 2, ..embedder });
        let own = embedder.clone();
        let texts = ["a", "b", "c"];
        Job::new(1, |desk| async move { own.vectors(&desk, &texts).await }).run(|_| unreachable!()).unwrap();
        assert_eq!(embedder.known.lock().unwrap().vectors.len(), 2);
    }

    #[test]
    fn what_is_remembered_has_a_limit_in_size_too() {
        let embedder = Embedder::words();
        let long = |letter: &str| Arc::<str>::from(letter.repeat(Embedder::LARGEST / 2));
        for letter in ["a", "b", "c"] {
            embedder.keep(&HashMap::from([(long(letter), Arc::from([1.0f32]))])).unwrap();
        }
        assert_eq!(embedder.known.lock().unwrap().order.len(), 2);
    }

    #[test]
    fn an_embedder_may_not_change_the_length_of_its_vectors() {
        let embedder = Embedder::host("own", 9);
        embedder.keep(&HashMap::from([("a".into(), Arc::from([1.0f32]))])).unwrap();
        let other = HashMap::from([("b".into(), Arc::from([1.0f32, 0.0]))]);
        assert!(embedder.keep(&other).unwrap_err().message.contains("the same length"));
    }
}
