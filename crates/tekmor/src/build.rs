//! Everything that making a menu takes, from a list of entries to finished categories.

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use crate::asking::Model;
use crate::catalog::by_id;
use crate::describe::Describer;
use crate::described::Described;
use crate::desk::Desk;
use crate::editor::edit;
use crate::effort::{EffortModel, MenuSizer};
use crate::error::Result;
use crate::evidence::{searches_of, Evidence};
use crate::filing::ModelFiler;
use crate::fit::{Fitter, Planned};
use crate::homes::MoreHomes;
use crate::items::{Entry, Id, Item};
use crate::lookalikes::Neighborhood;
use crate::menu::Category;
use crate::own::{self, Wanted};
use crate::settle::settle;
use crate::state::Tools;
use crate::titles::ModelTitler;
use crate::tree::TreeFiler;
use crate::tuning::Tuning;
use crate::visits::Visit;
use crate::wayfinder::WayFinder;
use crate::ways::{headings_of, planned, Way};

/// Searches a model gets to read, when the app allows that.
const SEARCHES: usize = 40;

/// Describes entries, divides them into categories, and finds the other ways people look.
///
/// Without a language model nothing is described, and the embeddings do the rest.
pub struct Builder {
    desk: Desk,
    tools: Tools,
    tuning: Tuning,
    describer: Option<Describer>,
}

impl Builder {
    pub fn new(desk: Desk, tools: Tools, tuning: Tuning) -> Self {
        let model = |planner| Model { desk: desk.clone(), language: tools.language.clone(), planner };
        let describer = tools.has_model.then(|| Describer {
            write: model(false),
            plan: model(true),
            embedder: tools.embedder.clone(),
        });
        Self { desk, tools, tuning, describer }
    }

    pub fn has_model(&self) -> bool {
        self.describer.is_some()
    }

    /// Where the things should stand, when `field` has the headings of the main menu.
    pub fn wanted(&self, field: Option<&str>, items: &[Arc<Item>]) -> Option<Wanted> {
        field.map(|field| own::wanted(field, items, &self.tools.language))
    }

    /// What a model says about a whole catalog.
    pub async fn describe(&self, entries: &[Arc<Entry>]) -> Result<Option<Described>> {
        let Some(describer) = &self.describer else { return Ok(None) };
        let described = describer.describe(entries, None, &[]).await?;
        let everything = entries.iter().map(|entry| entry.id.clone()).collect();
        Ok(Some(self.noted(entries, &described, everything).await?))
    }

    /// Describe `entries` as well, told apart from those that are `there` already.
    ///
    /// Without a model, or when it fails, they are left without a description.
    pub async fn describe_more(
        &self,
        described: &Described,
        entries: &[Arc<Entry>],
        there: &[Arc<Entry>],
    ) -> Result<Described> {
        let new: HashSet<&Id> = entries.iter().map(|entry| &entry.id).collect();
        // What was said about an earlier version of these entries may no longer be true.
        let described = described.only(|key| !new.contains(key));
        let Some(describer) = self.describer.as_ref().filter(|_| !entries.is_empty()) else {
            return Ok(described);
        };
        let others: Vec<Arc<Entry>> =
            there.iter().filter(|entry| !new.contains(&entry.id)).cloned().collect();
        let more = match describer.describe(entries, Some(&described), &others).await {
            Ok(more) => more,
            Err(error) if error.is_model() => return Ok(described),
            Err(error) => return Err(error),
        };
        let mut together = described.by_id.clone();
        together.extend(more.by_id.clone());
        let everyone = [others, more.enrich(entries)].concat();
        let near = Neighborhood::new(&self.desk, &self.tools.embedder, &everyone).await?;
        Ok(near.remember(&described.with(together), new.into_iter().cloned()))
    }

    /// Write again what sets entries apart, for those whose lookalikes are no longer the same.
    pub async fn refresh(&self, described: Described, entries: &[Arc<Entry>]) -> Result<Described> {
        let Some(describer) = &self.describer else { return Ok(described) };
        let enriched = described.enrich(entries);
        let near = Neighborhood::new(&self.desk, &self.tools.embedder, &enriched).await?;
        let moved = near.moved(&described);
        let by_id = by_id(entries);
        let names = |ids: Vec<Id>| ids.iter().map(|id| by_id[id].name.clone()).collect();
        let beside: HashMap<Id, Vec<String>> =
            near.lookalikes(&moved).into_iter().map(|(key, ids)| (key, names(ids))).collect();
        let entries_moved: Vec<Arc<Entry>> = moved.iter().map(|key| by_id[key].clone()).collect();
        let fresh = describer.refresh(&described, &entries_moved, &beside).await?;
        // What the model gave nothing for is still out of date, so it stays on the list.
        let done = fresh.differing(Some(&described));
        self.noted(entries, &fresh, done).await
    }

    async fn noted(&self, entries: &[Arc<Entry>], described: &Described, done: Vec<Id>) -> Result<Described> {
        let enriched = described.enrich(entries);
        let near = Neighborhood::new(&self.desk, &self.tools.embedder, &enriched).await?;
        Ok(near.remember(described, done))
    }

    /// The categories. Without a model every entry gets one home, because closeness is no sign that
    /// people would look in a second place. Headings that came with the catalog are taken as they are.
    pub async fn menu(
        &self,
        entries: &[Arc<Entry>],
        described: Option<&Arc<Described>>,
        effort: EffortModel,
        multiple_homes: bool,
        wanted: Option<&Wanted>,
    ) -> Result<Category> {
        let Tools { embedder, language, .. } = &self.tools;
        let sizer = Arc::new(MenuSizer::new(effort));
        let fitter = |model| Fitter {
            desk: self.desk.clone(),
            embedder: embedder.clone(),
            language: language.clone(),
            sizer: sizer.clone(),
            model,
        };
        let entries = &described.map_or_else(|| entries.to_vec(), |all| all.enrich(entries));
        if let Some(wanted) = wanted {
            return Ok(own::menu(entries, wanted, multiple_homes, language));
        }
        let (Some(Describer { write, plan, .. }), Some(described)) = (&self.describer, described) else {
            return fitter(None).fit(entries).await;
        };
        let levels = |entry: &Arc<Entry>| (entry.id.clone(), described.about(&entry.id).levels.clone());
        let titler = ModelTitler {
            model: plan.clone(),
            embedder: embedder.clone(),
            levels: Arc::new(entries.iter().map(levels).collect()),
        };
        let filer = ModelFiler { write: write.clone(), plan: plan.clone() };
        let tree = TreeFiler {
            described: described.clone(),
            filer: filer.clone(),
            embedder: embedder.clone(),
            sizer: sizer.clone(),
        };
        let top = fitter(Some(Planned { titler, filer: tree })).fit(entries).await?;
        let top = edit(plan, settle(plan, embedder, top).await?).await?;
        if !multiple_homes {
            return Ok(top);
        }
        MoreHomes { write, plan, filer: &filer, sizer: &sizer, described }.add(&top).await
    }

    /// The other ways people look, judged by the model and corrected by what `visits` show. The fields in
    /// `aside` are none of those.
    #[allow(clippy::too_many_arguments)]
    pub async fn ways(
        &self,
        top: &Category,
        items: &[Arc<Item>],
        described: Option<&Described>,
        known: &[Way],
        visits: &[Arc<Visit>],
        show_searches: bool,
        aside: &[String],
    ) -> Result<Vec<Way>> {
        let (desk, Tools { embedder, language, .. }) = (&self.desk, &self.tools);
        let finder = WayFinder {
            model: self.describer.as_ref().map(|describer| &describer.plan),
            language,
            tuning: &self.tuning,
            items,
            described,
            aside,
        };
        let evidence = match visits {
            [] => None,
            _ => Some(Evidence::of(desk, language, visits, top, items, described, aside).await?),
        };
        let searches = if show_searches { searches_of(visits, top, SEARCHES) } else { Vec::new() };
        let mut made = Vec::new();
        for way in finder.find(top, known, evidence.as_ref(), &searches).await? {
            let headings = headings_of(desk, embedder, language, &way, items, described).await?;
            made.push(planned(way, &headings, top));
        }
        Ok(made)
    }
}
