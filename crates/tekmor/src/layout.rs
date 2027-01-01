//! A screen in parts: search results, what the app's own search adds, and the menus around both.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use indexmap::IndexMap;

use crate::desk::{Answer, Desk, Need, Scored};
use crate::error::{Error, Result};
use crate::items::{Entry, Id};
use crate::menu::Category;
use crate::place::{Asked, Placer, Weighed};
use crate::signposts::{Signposts, Weights};
use crate::state::Tools;

/// How many lines each part of a screen gets. Zero leaves a part out.
#[derive(Clone, Debug, PartialEq)]
pub struct Layout {
    /// At most this many from Tekmor's own search, which joins meaning and words.
    pub results: usize,
    /// This many results are always shown. The rest only when they are close behind the first.
    pub fewest: usize,
    /// What the app's own search found that Tekmor's did not. Unless told otherwise, 2 lines when there
    /// is such a search.
    pub more: Option<usize>,
    /// Headings that hold what the results do not show.
    pub menus: usize,
    /// How far up to look from each place a result stands in: 1 is only the heading it is under.
    pub above: usize,
    /// What "close behind" means: at least this much as likely as the first result. 0 shows them all.
    pub close: f64,
}

impl Default for Layout {
    fn default() -> Self {
        Self { results: 5, fewest: 3, more: None, menus: 3, above: 1, close: 0.1 }
    }
}

impl Layout {
    pub fn checked(self) -> Result<Self> {
        if self.above < 1 {
            return Err(Error::value("In a layout, above must be one or more."));
        }
        if !(0.0..=1.0).contains(&self.close) {
            return Err(Error::value("In a layout, close must be from 0 to 1."));
        }
        Ok(self)
    }
}

/// What to show, in parts, so that an app can lay them out its own way.
#[derive(Clone, Debug)]
pub struct Screen {
    pub results: Vec<Arc<Entry>>,
    pub more: Vec<Arc<Entry>>,
    pub menus: Vec<Arc<Category>>,
    /// Whether anything here fits. If not, the results are only the least bad guesses, which an app may
    /// want to leave out when nobody typed anything.
    pub matched: bool,
    /// The results that are there only because a screen always has a few: nothing that was typed is in
    /// them, and they are far behind the first. All of them when nothing fits.
    pub guesses: Vec<Id>,
    /// Each word typed that nothing here has, with the one that was searched for in its place.
    pub corrected: Vec<(String, String)>,
}

/// Fills a layout. Works with Tekmor's search alone, or with an app's own search beside it.
pub struct Arranger {
    tools: Tools,
    placer: Arc<Placer>,
    signposts: Signposts,
    entry_of: IndexMap<Id, Arc<Entry>>,
}

impl Arranger {
    /// Lines for the app's own search when the layout does not say.
    const EXTRA: usize = 2;
    /// How many of the likeliest entries say which headings to show.
    const BEYOND: usize = 50;
    /// What a result still counts for when choosing headings. It is on the screen already, so what is
    /// not there counts for more.
    const SEEN: f64 = 0.1;

    pub async fn new(
        desk: &Desk,
        tools: Tools,
        top: &Category,
        placer: Arc<Placer>,
        shares: HashMap<Id, f64>,
    ) -> Result<Self> {
        let signposts = Signposts::new(desk, &tools.language, top, shares).await?;
        Ok(Self { tools, placer, signposts, entry_of: top.by_item() })
    }

    /// The screen for what was typed, or for facts about someone, the most important first.
    ///
    /// That first text alone goes to the app's own search, and can name a heading. `also` are the IDs
    /// that a search of the app's own has found already, and `likes` a recommender's scores for this
    /// person.
    pub async fn arrange(
        &self,
        desk: &Desk,
        asked: Asked<'_>,
        layout: &Layout,
        also: Option<Vec<Id>>,
        likes: &Scored,
    ) -> Result<Screen> {
        let texts = asked.texts;
        let weighed = self.placer.weighed(desk, asked, likes).await?;
        let chances = &weighed.chances;
        let liked = self.placer.likes_any(likes);
        if texts.is_empty() && !liked {
            // Nothing is known: the main headings, or the first things in a list too short to have any.
            let menus = self.placer.branches(chances, layout.menus);
            let first = if menus.is_empty() { layout.results } else { 0 };
            let results = self.placer.closest(chances, first).into_iter().map(|(entry, _)| entry);
            let results: Vec<Arc<Entry>> = results.collect();
            let more = self.others(desk, "", layout, also, &results).await?;
            let guesses = results.iter().map(|entry| entry.id.clone()).collect();
            let corrected = Vec::new();
            return Ok(Screen { results, matched: !more.is_empty(), more, menus, guesses, corrected });
        }
        let text = texts.first().map_or("", String::as_str);
        let likely = self.placer.closest(chances, Self::BEYOND);
        let knows = liked || weighed.finds_any();
        let results = Self::results(&likely, layout, knows);
        let guesses = self.guesses(&likely[..results.len()], layout, knows, &weighed);
        let more = self.others(desk, text, layout, also, &results).await?;
        let matched = knows || !more.is_empty();
        let menus = if matched && !text.is_empty() && !likely.is_empty() {
            let weights: Weights = likely.iter().map(|(entry, chance)| (entry.id.clone(), *chance)).collect();
            let seen = |chance: f64| Self::SEEN * chance;
            let mut shown: Weights =
                results.iter().map(|entry| (entry.id.clone(), seen(weights[&entry.id]))).collect();
            let found = more.iter().enumerate();
            shown.extend(found.map(|(n, entry)| (entry.id.clone(), seen(likely[0].1 / (n + 1) as f64))));
            let typed = self.tools.language.counted(desk, &[text]).await?.remove(0);
            self.signposts.around(&weights, layout.menus, layout.above, &shown, &typed)
        } else {
            // Nothing really matches, so what surrounds the least bad matches is no guide either. And
            // with nothing typed, someone may be after anything, not only more of what they like.
            self.placer.branches(chances, layout.menus)
        };
        Ok(Screen { results, more, menus, matched, guesses, corrected: weighed.corrected })
    }

    /// The first few always, then the others as long as they are close behind the first.
    fn results(likely: &[(Arc<Entry>, f64)], layout: &Layout, knows: bool) -> Vec<Arc<Entry>> {
        let always = layout.fewest.min(layout.results);
        let close = |chance: f64| knows && chance >= layout.close * likely[0].1;
        let shown = likely.iter().take(layout.results).enumerate();
        let shown = shown.take_while(|(n, (_, chance))| *n < always || close(*chance));
        shown.map(|(_, (entry, _))| entry.clone()).collect()
    }

    /// The results that would not be there if a screen did not always have a few.
    fn guesses(
        &self,
        shown: &[(Arc<Entry>, f64)],
        layout: &Layout,
        knows: bool,
        weighed: &Weighed,
    ) -> Vec<Id> {
        let fits = |entry: &Entry, chance: f64| {
            knows && (chance >= layout.close * shown[0].1 || self.placer.is_found(&entry.id, weighed))
        };
        let guesses = shown.iter().filter(|(entry, chance)| !fits(entry, *chance));
        guesses.map(|(entry, _)| entry.id.clone()).collect()
    }

    /// What the other search found that is not shown yet.
    ///
    /// IDs that are not in the menu are skipped, because another index may be ahead or behind. A search
    /// that fails is left out, because the screen must still open.
    async fn others(
        &self,
        desk: &Desk,
        text: &str,
        layout: &Layout,
        also: Option<Vec<Id>>,
        shown: &[Arc<Entry>],
    ) -> Result<Vec<Arc<Entry>>> {
        let count = layout.more.unwrap_or(Self::EXTRA);
        if count == 0 {
            return Ok(Vec::new());
        }
        let ids = match also {
            Some(ids) => ids,
            None if self.tools.has_search && !text.is_empty() => {
                let need = Need::Search { text: text.to_owned(), count: shown.len() + count };
                match desk.get(need).await {
                    Ok(Answer::Ids(ids)) => ids,
                    _ => Vec::new(),
                }
            }
            None => Vec::new(),
        };
        let mut have: HashSet<&Id> = shown.iter().map(|entry| &entry.id).collect();
        let found = ids.iter().filter_map(|id| self.entry_of.get(id));
        Ok(found.filter(|entry| have.insert(&entry.id)).take(count).cloned().collect())
    }
}
