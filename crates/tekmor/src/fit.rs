//! Build a menu from a catalog: split, title and repair one menu at a time, from the top down.

use std::collections::HashMap;
use std::future::Future;
use std::pin::Pin;
use std::sync::Arc;

use crate::desk::{together, Desk};
use crate::effort::MenuSizer;
use crate::embed::Embedder;
use crate::error::{Error, Result};
use crate::filing::Filed;
use crate::items::{Entry, Id};
use crate::language::Language;
use crate::mend::{Mended, Mender};
use crate::menu::{rule_break, Category, Choice, MIN_CATEGORY_SIZE, ODD, ROOT};
use crate::split::{absorb_small, nearest_with_room, renumbered, room_for, rows_of, split};
use crate::titles::{titles_from_examples, ModelTitler, Stray};
use crate::tree::TreeFiler;
use crate::vectors::{largest, unit, Matrix};

/// When titles send more of the items elsewhere than this, they are written again.
const STRAYS_ALLOWED: f64 = 0.05;
/// How much larger than an even share a category may be, before the filer sees it.
const SLACK: f64 = 1.6;
/// How much an item's place depends on the titles, against how much on the items around it.
const PULL: f32 = 0.5;
/// How often titles and places are reconsidered without a model.
const ROUNDS: usize = 3;
/// Levels below the top. A poor model could go on for so long that the menu cannot be read back.
pub const DEEPEST: usize = 12;

type Members = Vec<Vec<Arc<Entry>>>;

/// What a language model does in a build. The filer decides where each item goes, and the split only
/// gives it a rough first look. Afterwards, headings that do not cover what is under them are mended.
pub struct Planned {
    pub titler: ModelTitler,
    pub filer: TreeFiler,
}

/// Without a model, items move towards the titles that people will read.
pub struct Fitter {
    pub desk: Desk,
    pub embedder: Arc<Embedder>,
    pub language: Arc<Language>,
    pub sizer: Arc<MenuSizer>,
    pub model: Option<Planned>,
}

type Boxed<'a, T> = Pin<Box<dyn Future<Output = Result<T>> + Send + 'a>>;

impl Fitter {
    pub async fn fit(&self, entries: &[Arc<Entry>]) -> Result<Category> {
        self.vectors(entries).await?; // All at once is quicker.
        let top = Category::new(ROOT, "Top", self.options(ROOT.into(), entries.to_vec(), vec![]).await?);
        match rule_break(&top, entries) {
            Some(broken) => Err(Error::other(format!("The menu breaks its own rules: {broken}."))),
            None => Ok(top),
        }
    }

    async fn vectors(&self, entries: &[Arc<Entry>]) -> Result<Matrix> {
        let texts: Vec<String> = entries.iter().map(|entry| entry.embedded()).collect();
        self.embedder.vectors(&self.desk, &texts).await
    }

    fn options(&self, place: String, entries: Vec<Arc<Entry>>, above: Vec<String>) -> Boxed<'_, Vec<Choice>> {
        Box::pin(async move {
            let first = place == ROOT;
            let mut ways = self.sizer.ways(entries.len());
            if ways < 2 && first {
                // Search shows headings beside its results, so a small catalog needs them too.
                ways = MenuSizer::with(self.sizer.effort, 0.2, 1.0).ways(entries.len());
            }
            let flat = |entries: Vec<Arc<Entry>>| entries.into_iter().map(Choice::from).collect();
            if ways < 2 || above.len() >= DEEPEST {
                return Ok(flat(entries));
            }
            let divided = self.divide(&entries, ways, &above).await?;
            if divided.members.len() < if first { 2 } else { MIN_CATEGORY_SIZE } {
                return Ok(flat(entries));
            }
            let branch = |name: String, title: String, inside: Vec<Arc<Entry>>| {
                let key = if first { format!("{place}{name}") } else { format!("{place}.{name}") };
                let above = [&above[..], std::slice::from_ref(&title)].concat();
                async move { Ok(Category::new(key.clone(), title, self.options(key, inside, above).await?)) }
            };
            // A model's answers take time, so the branches need not wait for each other.
            let numbered = divided.titles.into_iter().zip(divided.members).enumerate();
            let branches = numbered.map(|(n, (title, inside))| branch((n + 1).to_string(), title, inside));
            let made = together(branches).await?;
            let mut options: Vec<Choice> = made.into_iter().map(Choice::from).collect();
            // Whatever fits under no heading is shown by its own name, or under "Other" when there is more.
            if divided.odd.len() < MIN_CATEGORY_SIZE {
                options.extend(divided.odd.into_iter().map(Choice::from));
            } else {
                options.push(branch(ODD.into(), self.language.other.clone(), divided.odd).await?.into());
            }
            Ok(options)
        })
    }

    /// What goes under each heading, the headings, and the entries that fit under none.
    async fn divide(&self, entries: &[Arc<Entry>], ways: usize, above: &[String]) -> Result<Mended> {
        let vectors = self.vectors(entries).await?;
        let groups = split(&vectors, ways, SLACK);
        let Some(model) = &self.model else {
            let (members, titles) = self.draw_to_titles(entries, groups, &vectors).await?;
            return Ok(Mended { titles, members, odd: Vec::new() });
        };
        let members = refile(model, entries, &groups, &vectors, above).await?;
        let (mut members, mut titles, mut drawn) =
            follow_titles(model, entries, members, &vectors, above).await?;
        if members.len() < MIN_CATEGORY_SIZE {
            // Too few categories to make a menu, so keep the rough split and title that.
            members = members_of(entries, &groups);
            titles = model.titler.titles(&members, &[], &[], above).await?;
            drawn = None;
        }
        let mender = Mender { model: &model.titler.model, filer: &model.filer, above };
        mender.mend(titles, members, drawn).await
    }

    /// Move items to where the titles draw them, because titles are what a person follows.
    async fn draw_to_titles(
        &self,
        entries: &[Arc<Entry>],
        mut groups: Vec<usize>,
        vectors: &Matrix,
    ) -> Result<(Members, Vec<String>)> {
        let mut members = members_of(entries, &groups);
        let mut titles = titles_from_examples(&self.language, &members, &[]);
        for _ in 0..ROUNDS {
            let (numbers, used) = renumbered(&groups);
            let mut scores = vectors.closeness(&middles(vectors, &numbers, used.len()));
            let drawn = vectors.closeness(&self.embedder.vectors(&self.desk, &titles).await?);
            for row in 0..scores.len() {
                for (score, pull) in scores.row_mut(row).iter_mut().zip(drawn.row(row)) {
                    *score = (1.0 - PULL) * *score + PULL * pull;
                }
            }
            // Things that are much alike can leave fewer groups than planned, so each needs more room.
            let room = room_for(entries.len(), members.len(), SLACK);
            let moved = absorb_small(nearest_with_room(&scores, room), &scores);
            if moved == numbers {
                break;
            }
            groups = moved;
            members = members_of(entries, &groups);
            titles = titles_from_examples(&self.language, &members, &[]);
        }
        Ok((members, titles))
    }
}

/// Let the filer decide. Items it finds no home for join the category closest in meaning.
async fn refile(
    model: &Planned,
    entries: &[Arc<Entry>],
    groups: &[usize],
    vectors: &Matrix,
    above: &[String],
) -> Result<Members> {
    let rough = members_of(entries, groups);
    let filed = model.filer.file(&rough, above).await?;
    let chosen: Vec<Option<usize>> = entries.iter().map(|entry| filed[&entry.id]).collect();
    let (_, used) = renumbered(&chosen.iter().flatten().copied().collect::<Vec<_>>());
    if used.len() < 2 {
        return Ok(rough);
    }
    let number = |old: usize| used.partition_point(|&n| n < old);
    let mut centers = Matrix::default();
    for &old in &used {
        let mut middle = vectors.mean((0..entries.len()).filter(|&row| chosen[row] == Some(old)));
        unit(&mut middle);
        centers.push(&middle);
    }
    let scores = vectors.closeness(&centers);
    let refiled = chosen.iter().enumerate().map(|(row, home)| match home {
        Some(old) => number(*old),
        None => largest(scores.row(row)),
    });
    Ok(members_of(entries, &absorb_small(refiled.collect(), &scores)))
}

/// Test titles by filing every item from the titles alone, and rewrite those that mislead.
///
/// Items that still go elsewhere are moved there, because that is where people will look. Where the
/// titles that are kept draw each entry comes back too, unless it was not tested.
async fn follow_titles(
    model: &Planned,
    entries: &[Arc<Entry>],
    members: Members,
    vectors: &Matrix,
    above: &[String],
) -> Result<(Members, Vec<String>, Option<Filed>)> {
    let mut titles = model.titler.titles(&members, &[], &[], above).await?;
    if members.len() < 2 {
        return Ok((members, titles, None));
    }
    let home: HashMap<&Id, usize> = (members.iter().enumerate())
        .flat_map(|(n, group)| group.iter().map(move |entry| (&entry.id, n)))
        .collect();
    let strays = |drawn: &Filed| -> Vec<Stray> {
        let astray = |entry: &Arc<Entry>| {
            let (was, went) = (home[&entry.id], drawn[&entry.id]?);
            (went != was).then(|| (entry.clone(), was, went))
        };
        entries.iter().filter_map(astray).collect()
    };
    let mut drawn = model.filer.follow(&titles, entries, above).await?;
    let lost = strays(&drawn);
    if lost.len() as f64 > STRAYS_ALLOWED * entries.len() as f64 {
        let again = model.titler.titles(&members, &titles, &lost, above).await?;
        let drawn_again = model.filer.follow(&again, entries, above).await?;
        if strays(&drawn_again).len() < lost.len() {
            (titles, drawn) = (again, drawn_again);
        }
    }
    let groups: Vec<usize> =
        entries.iter().map(|entry| drawn[&entry.id].unwrap_or_else(|| home[&entry.id])).collect();
    let row_of: HashMap<&Id, usize> =
        entries.iter().enumerate().map(|(row, entry)| (&entry.id, row)).collect();
    let mut centers = Matrix::default();
    for group in &members {
        centers.push(&vectors.mean(group.iter().map(|entry| row_of[&entry.id])));
    }
    let groups = absorb_small(groups, &vectors.closeness(&centers));
    let (_, used) = renumbered(&groups);
    if used.len() < 2 {
        return Ok((members, titles, Some(drawn)));
    }
    let number = |old: usize| used.binary_search(&old).ok();
    let drawn = drawn.into_iter().map(|(key, old)| (key, old.and_then(number))).collect();
    let titles = used.iter().map(|&old| titles[old].clone()).collect();
    Ok((members_of(entries, &groups), titles, Some(drawn)))
}

/// The middle of each group, as a unit vector.
fn middles(vectors: &Matrix, groups: &[usize], count: usize) -> Matrix {
    let mut middles = Matrix::default();
    for rows in rows_of(groups, count) {
        let mut middle = vectors.mean(rows);
        unit(&mut middle);
        middles.push(&middle);
    }
    middles
}

fn members_of(entries: &[Arc<Entry>], groups: &[usize]) -> Members {
    let (numbers, used) = renumbered(groups);
    let rows = rows_of(&numbers, used.len());
    rows.into_iter().map(|rows| rows.into_iter().map(|row| entries[row].clone()).collect()).collect()
}
