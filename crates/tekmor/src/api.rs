//! What the packages for other languages use: build a menu, ask it things, and keep it going.

use std::collections::{HashSet, VecDeque};
use std::sync::{Arc, Mutex, MutexGuard};

use crate::build::Builder;
use crate::catalog::{check_field, check_variants, checked, grouped};
use crate::changes::{removed, Changes, Filed};
use crate::desk::Desk;
use crate::draft::Draft;
use crate::effort::EffortModel;
use crate::engine::Engine;
use crate::error::{Error, Result};
use crate::items::{Id, Item};
use crate::memory::Memory;
use crate::own::aside;
use crate::retrain::{retrained, Wishes};
use crate::saved::{self, Loaded};
use crate::state::{State, Tools};
use crate::tuning::Tuning;
use crate::visits::Visit;

/// What the type field of an item says.
const TYPE: &str = "what type of thing it is";

/// How a menu is built.
#[derive(Clone, Debug)]
pub struct Plan {
    pub effort: EffortModel,
    pub tuning: Tuning,
    /// Whether an item that many people would look for in other places is in all of them.
    pub multiple_homes: bool,
    /// The field that says what type of thing each item is.
    pub type_field: Option<String>,
    /// The field with the headings of the main menu, for an app that brings its own.
    pub heading_field: Option<String>,
}

impl Default for Plan {
    fn default() -> Self {
        Self {
            effort: EffortModel::default(),
            tuning: Tuning::default(),
            multiple_homes: true,
            type_field: None,
            heading_field: None,
        }
    }
}

/// A layered menu. Only `fit` and an accepted `retrain` create or change its categories.
///
/// It can be read while it changes, and readers never wait. Changes that take a job must not overlap: a
/// second one that began before the first was done is refused when it ends.
pub struct Menu {
    tools: Tools,
    /// The name of the embedder it was built with. One that goes by words alone may open it after that,
    /// and must not take its place in the file.
    made_with: String,
    inside: Mutex<Inside>,
}

struct Inside {
    now: Arc<Engine>,
    earlier: Option<Arc<State>>,
    /// The latest ones, as many as the menu remembers.
    visits: VecDeque<Arc<Visit>>,
    memory: Arc<Memory>,
}

impl Menu {
    /// Builds a menu.
    pub async fn fit(desk: Desk, tools: Tools, items: Vec<Item>, plan: Plan) -> Result<Self> {
        let Plan { effort, tuning, multiple_homes, type_field, heading_field } = plan;
        let effort = effort.checked()?;
        let items = checked(items)?;
        if items.is_empty() {
            return Err(Error::catalog("There are no items to make a menu from."));
        }
        check_variants(&items)?;
        let main = heading_field.as_deref();
        check_field(type_field.as_deref(), TYPE, &items)?;
        check_field(main, "which heading it goes under", &items)?;
        let builder = Builder::new(desk, tools.clone(), tuning.clone());
        let entries = grouped(&items)?;
        let described = builder.describe(&entries).await?.map(Arc::new);
        let wanted = builder.wanted(main, &items);
        let aside = aside(heading_field.as_ref(), type_field.as_ref());
        let top = builder.menu(&entries, described.as_ref(), effort, multiple_homes, wanted.as_ref()).await?;
        let ways = builder.ways(&top, &items, described.as_deref(), &[], &[], false, &aside).await?;
        let state = State {
            items: Arc::new(items),
            top: Arc::new(top),
            described,
            effort,
            tuning,
            added: Default::default(),
            weak: Default::default(),
            generation: 1,
            multiple_homes,
            ways: Arc::new(ways),
            learned: Default::default(),
            type_field,
            heading_field,
        };
        let made_with = tools.embedder.name.clone();
        Ok(Self::new(tools, made_with, state, Vec::new()))
    }

    fn new(tools: Tools, made_with: String, state: State, visits: Vec<Arc<Visit>>) -> Self {
        let mut visits = VecDeque::from(visits);
        visits.drain(..visits.len().saturating_sub(state.tuning.remembered));
        let memory = Arc::new(Memory::new(visits.iter().map(|visit| &**visit), state.tuning.remembered));
        let now = Arc::new(Engine::new(Arc::new(state), tools.clone(), memory.clone(), None));
        Self { tools, made_with, inside: Mutex::new(Inside { now, earlier: None, visits, memory }) }
    }

    /// Opens a menu that was read with `saved::load`. `tuning` takes the place of the settings it was
    /// saved with, and so does `type_field`.
    pub fn open(
        mut loaded: Loaded,
        tools: Tools,
        tuning: Option<Tuning>,
        type_field: Option<String>,
    ) -> Result<Self> {
        let (name, spoken) = (&tools.embedder.name, &tools.language.name);
        // Going by words alone works for any menu, so that one can open where no model fits.
        if loaded.embedder != *name && tools.embedder.knows_meaning() {
            return Err(Error::saved(format!("This menu was made with {}, not {name}.", loaded.embedder)));
        }
        if loaded.language != *spoken {
            return Err(Error::saved(format!(
                "This menu was made with the language {}, not {spoken}. Pass that one.",
                loaded.language
            )));
        }
        if let Some(tuning) = tuning {
            loaded.state.tuning = tuning;
        }
        if type_field.is_some() {
            check_field(type_field.as_deref(), TYPE, &loaded.state.items)?;
            loaded.state.type_field = type_field;
        }
        Ok(Self::new(tools, loaded.embedder, loaded.state, loaded.visits))
    }

    pub fn save(&self) -> Result<String> {
        let (state, visits) = {
            let inside = self.lock();
            (inside.now.state.clone(), inside.visits.iter().cloned().collect::<Vec<_>>())
        };
        saved::save(&state, &self.made_with, &self.tools.language.name, &visits)
    }

    fn lock(&self) -> MutexGuard<'_, Inside> {
        self.inside.lock().unwrap()
    }

    /// The menu as it is now, to ask things of. It stays the same when the menu changes.
    pub fn now(&self) -> Arc<Engine> {
        self.lock().now.clone()
    }

    pub fn visits(&self) -> Vec<Arc<Visit>> {
        self.lock().visits.iter().cloned().collect()
    }

    fn builder(&self, desk: &Desk, state: &State) -> Builder {
        Builder::new(desk.clone(), self.tools.clone(), state.tuning.clone())
    }

    /// Files new items into the categories that suit them best. Categories never change.
    pub async fn add(&self, desk: &Desk, items: Vec<Item>) -> Result<Vec<Filed>> {
        let engine = self.now();
        let builder = self.builder(desk, &engine.state);
        let (after, filed) = Changes { desk, engine: &engine, builder: &builder }.add(items).await?;
        self.change(&engine.state, after)?;
        Ok(filed)
    }

    /// Takes in new versions of items that are here already, and says which entries changed. Everything
    /// stays where it is in the menu.
    pub async fn update(&self, desk: &Desk, items: Vec<Item>) -> Result<Vec<Id>> {
        let engine = self.now();
        let builder = self.builder(desk, &engine.state);
        let (after, changed) = Changes { desk, engine: &engine, builder: &builder }.update(items).await?;
        self.change(&engine.state, after)?;
        Ok(changed)
    }

    /// Takes items out. A category may be left short, and `health` will say so.
    pub fn remove(&self, ids: &HashSet<Id>) -> Result<()> {
        let before = self.now().state.clone();
        self.change(&before, removed(&before, ids)?)
    }

    /// Ranks, opens and learns by these settings from now on. The menu itself stays as it is.
    pub fn tune(&self, tuning: Tuning) {
        let mut inside = self.lock();
        if tuning.remembered != inside.memory.keep {
            let extra = inside.visits.len().saturating_sub(tuning.remembered);
            inside.visits.drain(..extra);
            let visits = inside.visits.iter().map(|visit| &**visit);
            inside.memory = Arc::new(Memory::new(visits, tuning.remembered));
        }
        let state = State { tuning, ..(*inside.now.state).clone() };
        self.put(&mut inside, Arc::new(state));
    }

    /// Remembers one person's path. It counts from the next search on.
    pub fn record(&self, visit: Visit) {
        let mut inside = self.lock();
        inside.memory.add(&visit);
        inside.visits.push_back(Arc::new(visit));
        if inside.visits.len() > inside.memory.keep {
            inside.visits.pop_front();
        }
    }

    /// Builds the menu again from the items it holds now. Nothing changes until that is accepted.
    pub async fn retrain(&self, desk: &Desk, wishes: Wishes) -> Result<Draft> {
        if wishes.refresh_lookalikes && !self.tools.has_model {
            return Err(Error::other("Refreshing lookalikes needs a language model."));
        }
        let (before, visits) = (self.now().state.clone(), self.visits());
        let after = retrained(&before, &self.builder(desk, &before), &visits, wishes).await?;
        Ok(Draft { before, after: Arc::new(after), language: self.tools.language.clone() })
    }

    pub fn accept(&self, draft: &Draft) -> Result<()> {
        let mut inside = self.lock();
        if !Arc::ptr_eq(&inside.now.state, &draft.before) {
            return Err(Error::other("The menu has changed since this draft was made. Retrain again."));
        }
        self.put(&mut inside, draft.after.clone());
        inside.earlier = Some(draft.before.clone());
        Ok(())
    }

    /// Goes back to the menu as it was before the last accepted retrain.
    pub fn undo(&self) -> Result<()> {
        let mut inside = self.lock();
        let earlier = inside.earlier.take();
        let earlier = earlier.ok_or_else(|| Error::other("There is no earlier version to go back to."))?;
        let now = inside.now.state.clone();
        // The count goes on, so that the IDs of the menu that is dropped are never given again.
        let state = State { generation: now.generation, tuning: now.tuning.clone(), ..(*earlier).clone() };
        self.put(&mut inside, Arc::new(state));
        Ok(())
    }

    fn change(&self, before: &Arc<State>, after: State) -> Result<()> {
        let mut inside = self.lock();
        if !Arc::ptr_eq(&inside.now.state, before) {
            return Err(Error::other("The menu changed while this was worked out. Do it again."));
        }
        if after.items == before.items && Arc::ptr_eq(&after.top, &before.top) {
            return Ok(());
        }
        inside.earlier = None;
        self.put(&mut inside, Arc::new(after));
        Ok(())
    }

    fn put(&self, inside: &mut Inside, state: Arc<State>) {
        let engine = Engine::new(state, self.tools.clone(), inside.memory.clone(), Some(&inside.now));
        inside.now = Arc::new(engine);
    }
}
