//! Tekmor's core for its Python package, which adds what is Python's own: models, files and threads.

mod errors;
mod job;
mod menu;

use std::collections::HashSet;
use std::sync::Arc;

use pyo3::prelude::*;
use pyo3::types::PyTuple;
use tekmor::api::{self, Plan};
use tekmor::desk::Desk;
use tekmor::embed;
use tekmor::engine::{self, Confidence, Layers};
use tekmor::error::{Error, Kind};
use tekmor::items::{group, Id, Item};
use tekmor::language::{self, Splitter};
use tekmor::layout::Layout;
use tekmor::likes::Likes;
use tekmor::retrain::Wishes;
use tekmor::state::Tools;
use tekmor::tuning;
use tekmor::visits::Visit;
use tekmor::{draft, saved, wordsearch};

use errors::raised;
use job::Job;
use menu::{categories, entries, texts, Category, EffortModel, Entry};

/// The ID, text, name, fields and lead of an item.
type ItemParts = (String, String, String, Vec<(String, String)>, Option<String>);
/// What was chosen, found and typed on a visit.
type VisitParts = (Vec<String>, Option<String>, Option<String>);
/// A recommender's scores, or none and whether there is a function to ask for them.
type LikesParts = (Option<Vec<(String, f64)>>, bool);

fn item((id, text, name, fields, variant_of): ItemParts) -> Item {
    let fields = fields.into_iter().collect();
    Item { id: id.into(), text, name, fields, variant_of: variant_of.map(Id::from) }
}

fn visit((chosen, found, context): VisitParts) -> Visit {
    Visit::new(chosen.into_iter().map(Id::from).collect(), found.map(Id::from), context)
}

fn likes((scores, ask): LikesParts) -> Likes {
    match scores {
        Some(scores) => Likes::Scores(scores.into_iter().map(|(id, score)| (id.into(), score)).collect()),
        None if ask => Likes::Ask,
        None => Likes::None,
    }
}

#[pyclass(frozen, module = "tekmor._core")]
struct Embedder(Arc<embed::Embedder>);

#[pymethods]
impl Embedder {
    #[staticmethod]
    fn host(name: String) -> Self {
        Self(Arc::new(embed::Embedder::host(name, embed::Embedder::REMEMBERED)))
    }

    #[staticmethod]
    fn small(py: Python<'_>, tokenizer: &[u8], weights: &[u8]) -> PyResult<Self> {
        let made = embed::Embedder::small(tokenizer, weights).map_err(|error| raised(py, error))?;
        Ok(Self(Arc::new(made)))
    }

    #[staticmethod]
    fn words() -> Self {
        Self(Arc::new(embed::Embedder::words()))
    }

    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// The width of the vectors, and all of their numbers as bytes.
    fn vectors(&self, texts: Vec<String>) -> Job {
        let embedder = self.0.clone();
        let work = |desk: Desk| async move { embedder.vectors(&desk, &texts).await };
        Job::new(1, work, |py, made| {
            let numbers: Vec<u8> = made.rows().flatten().flat_map(|number| number.to_ne_bytes()).collect();
            Ok((made.width(), pyo3::types::PyBytes::new(py, &numbers)).into_pyobject(py)?.into_any().unbind())
        })
    }
}

#[pyclass(frozen, module = "tekmor._core")]
struct Language(Arc<language::Language>);

#[pymethods]
impl Language {
    #[new]
    #[pyo3(signature = (name, words, note, limits, joining, vague, nothing, small, labels))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        name: String,
        words: &str,
        note: String,
        limits: (usize, usize, usize, usize),
        joining: HashSet<String>,
        vague: HashSet<String>,
        nothing: HashSet<String>,
        small: HashSet<String>,
        labels: (String, String, String, String, String),
    ) -> PyResult<Self> {
        let words = match words {
            "english" => Splitter::English,
            "plain" => Splitter::Plain,
            _ => Splitter::Host,
        };
        let (heading_words, heading_letters, name_words, name_letters) = limits;
        let (similar, other, group, everything, closest) = labels;
        let mut made = language::Language::default();
        made.name = name;
        made.words = words;
        made.note = note;
        made.heading_words = heading_words;
        made.heading_letters = heading_letters;
        made.name_words = name_words;
        made.name_letters = name_letters;
        made.joining = joining;
        made.vague = vague;
        made.nothing = nothing;
        made.small = small;
        made.similar = similar;
        made.other = other;
        made.group = group;
        made.everything = everything;
        made.closest = closest;
        made.checked().map(|made| Self(Arc::new(made))).map_err(|error| raised(py, error))
    }
}

#[pyclass(frozen, module = "tekmor._core", from_py_object)]
#[derive(Clone)]
struct Tuning(tuning::Tuning);

#[pymethods]
impl Tuning {
    /// Settings by name, as JSON.
    #[new]
    fn new(py: Python<'_>, settings: &str) -> PyResult<Self> {
        let settings = serde_json::from_str(settings)
            .map_err(|error| Error::new(Kind::Type, format!("These are not settings: {error}")));
        settings
            .and_then(|settings| tuning::Tuning::from_settings(&settings))
            .map(Self)
            .map_err(|error| raised(py, error))
    }

    fn settings(&self, only_changed: bool) -> String {
        serde_json::Value::Object(self.0.settings(only_changed)).to_string()
    }
}

/// A menu at one moment, to ask things of.
#[pyclass(frozen, module = "tekmor._core")]
struct Engine(Arc<engine::Engine>);

#[pymethods]
impl Engine {
    fn is_same(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0)
    }

    fn seen_by(&self, py: Python<'_>, seen: HashSet<String>) -> PyResult<Self> {
        let made = py.detach(|| self.0.seen_by(|id| seen.contains(&**id)));
        made.map(Self).map_err(|error| raised(py, error))
    }

    fn item_ids<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.0.state.items.iter().map(|item| &*item.id))
    }

    fn items(&self) -> Vec<ItemParts> {
        let parts = |item: &Arc<Item>| {
            let Item { id, text, name, fields, variant_of } = &**item;
            let fields = fields.iter().map(|(name, value)| (name.clone(), value.clone())).collect();
            (id.to_string(), text.clone(), name.clone(), fields, variant_of.as_ref().map(ToString::to_string))
        };
        self.0.state.items.iter().map(parts).collect()
    }

    fn tuning(&self) -> Tuning {
        Tuning(self.0.state.tuning.clone())
    }

    fn path<'py>(&self, py: Python<'py>, item: &str) -> PyResult<Bound<'py, PyTuple>> {
        texts(py, &self.0.path(item).map_err(|error| raised(py, error))?)
    }

    fn top(&self) -> Job {
        let engine = self.0.clone();
        let work = |desk: Desk| async move { engine.top(&desk).await };
        Job::new(1, work, |py, top| Ok(Category(top).into_pyobject(py)?.into_any().unbind()))
    }

    fn trail(&self, category: String) -> Job {
        let engine = self.0.clone();
        let work = |desk: Desk| async move { engine.trail(&desk, &category).await };
        Job::new(1, work, |py, path| Ok(categories(path).into_pyobject(py)?.into_any().unbind()))
    }

    fn place(&self, layers: Layers, ask_model: bool, liked: LikesParts) -> Job {
        let engine = self.0.clone();
        let work =
            move |desk: Desk| async move { engine.place(&desk, layers, ask_model, likes(liked)).await };
        Job::new(1, work, |py, start| {
            let confidence = match start.confidence {
                Confidence::High => "high",
                Confidence::Medium => "medium",
                Confidence::Low => "low",
            };
            let paths = pyo3::types::PyDict::new(py);
            for (id, path) in &start.paths {
                paths.set_item(&**id, texts(py, path)?)?;
            }
            let (menu, related) = (Category(Arc::new(start.menu)), entries(start.related));
            let made = (menu, paths, confidence, start.reason, start.guessed, related);
            Ok(made.into_pyobject(py)?.into_any().unbind())
        })
    }

    #[pyo3(signature = (layers, typing, layout, also, liked))]
    fn screen(
        &self,
        layers: Layers,
        typing: bool,
        layout: (usize, usize, Option<usize>, usize, usize, f64),
        also: Option<Vec<String>>,
        liked: LikesParts,
    ) -> Job {
        let engine = self.0.clone();
        let (results, fewest, more, menus, above, close) = layout;
        let layout = Layout { results, fewest, more, menus, above, close };
        let also = also.map(|ids| ids.into_iter().map(Id::from).collect());
        let work = move |desk: Desk| async move {
            engine.screen(&desk, layers, typing, &layout.checked()?, also, likes(liked)).await
        };
        Job::new(1, work, |py, made| {
            let guesses = texts(py, &made.guesses)?;
            let (results, more) = (entries(made.results), entries(made.more));
            let made = (results, more, categories(made.menus), made.matched, guesses, made.corrected);
            Ok(made.into_pyobject(py)?.into_any().unbind())
        })
    }

    #[pyo3(signature = (category, layers, limit, liked))]
    fn open(&self, category: String, layers: Layers, limit: Option<usize>, liked: LikesParts) -> Job {
        let engine = self.0.clone();
        let work =
            move |desk: Desk| async move { engine.open(&desk, &category, layers, limit, likes(liked)).await };
        Job::new(1, work, |py, made| {
            let (items, rest) = (entries(made.items), entries(made.rest));
            let made = (Category(made.category), items, categories(made.headings), rest);
            Ok(made.into_pyobject(py)?.into_any().unbind())
        })
    }

    fn beside(&self, item: String, limit: usize) -> Job {
        let engine = self.0.clone();
        let work = move |desk: Desk| async move { engine.beside(&desk, &item, limit).await };
        Job::new(1, work, |py, found| {
            let found = categories(found.into_iter().map(Arc::new).collect());
            Ok(found.into_pyobject(py)?.into_any().unbind())
        })
    }

    fn search(&self, text: String, typing: bool, limit: usize, liked: LikesParts) -> Job {
        let engine = self.0.clone();
        let work =
            move |desk: Desk| async move { engine.search(&desk, &text, typing, limit, likes(liked)).await };
        Job::new(1, work, |py, found| Ok(entries(found).into_pyobject(py)?.into_any().unbind()))
    }

    fn health(&self) -> Job {
        let engine = self.0.clone();
        let work = |desk: Desk| async move { engine.health(&desk).await };
        Job::new(1, work, |py, health| {
            let counts = (health.items, health.categories, health.levels, health.added, health.repeated);
            let lists = [&health.weak, &health.crowded, &health.thin, &health.unclear, &health.moved];
            let lists = lists.iter().map(|ids| texts(py, ids)).collect::<PyResult<Vec<_>>>()?;
            Ok((counts, lists, health.retrain(), texts(py, &health.same)?, texts(py, &health.unplaced)?)
                .into_pyobject(py)?
                .into_any()
                .unbind())
        })
    }
}

/// What is in a saved file.
#[pyclass(frozen, module = "tekmor._core")]
struct Saved(saved::Loaded);

#[pymethods]
impl Saved {
    /// `place` is what to call the text when something is wrong with it.
    #[new]
    fn new(py: Python<'_>, text: String, place: &str) -> PyResult<Self> {
        py.detach(|| saved::load(&text, place)).map(Self).map_err(|error| raised(py, error))
    }

    #[getter]
    fn embedder(&self) -> &str {
        &self.0.embedder
    }
}

#[pyclass(frozen, module = "tekmor._core")]
struct Menu(Arc<api::Menu>);

fn tools(embedder: &Embedder, language: &Language, has_model: bool, has_search: bool) -> Tools {
    Tools { embedder: embedder.0.clone(), language: language.0.clone(), has_model, has_search }
}

#[pymethods]
impl Menu {
    /// Builds a menu. The job gives it.
    #[staticmethod]
    #[pyo3(signature = (items, embedder, language, has_model, has_search, effort, tuning, multiple_homes, type_field, heading_field, workers))]
    #[allow(clippy::too_many_arguments)]
    fn fit(
        items: Vec<ItemParts>,
        embedder: &Embedder,
        language: &Language,
        has_model: bool,
        has_search: bool,
        effort: Option<&EffortModel>,
        tuning: Option<Tuning>,
        multiple_homes: bool,
        type_field: Option<String>,
        heading_field: Option<String>,
        workers: usize,
    ) -> Job {
        let tools = tools(embedder, language, has_model, has_search);
        let plan = Plan {
            effort: effort.map_or_else(Default::default, |effort| effort.0),
            tuning: tuning.map_or_else(Default::default, |tuning| tuning.0),
            multiple_homes,
            type_field,
            heading_field,
        };
        let items = items.into_iter().map(item).collect();
        Job::new(
            workers,
            |desk| api::Menu::fit(desk, tools, items, plan),
            |py, menu| Ok(Self(Arc::new(menu)).into_pyobject(py)?.into_any().unbind()),
        )
    }

    #[staticmethod]
    #[pyo3(signature = (saved, embedder, language, has_model, has_search, tuning, type_field))]
    #[allow(clippy::too_many_arguments)]
    fn open(
        py: Python<'_>,
        saved: &Saved,
        embedder: &Embedder,
        language: &Language,
        has_model: bool,
        has_search: bool,
        tuning: Option<Tuning>,
        type_field: Option<String>,
    ) -> PyResult<Self> {
        let tools = tools(embedder, language, has_model, has_search);
        let made = api::Menu::open(saved.0.clone(), tools, tuning.map(|tuning| tuning.0), type_field);
        made.map(|menu| Self(Arc::new(menu))).map_err(|error| raised(py, error))
    }

    fn save(&self, py: Python<'_>) -> PyResult<String> {
        py.detach(|| self.0.save()).map_err(|error| raised(py, error))
    }

    fn now(&self) -> Engine {
        Engine(self.0.now())
    }

    fn visits(&self) -> Vec<VisitParts> {
        let parts = |visit: &Arc<Visit>| {
            let chosen = visit.chosen.iter().map(ToString::to_string).collect();
            (chosen, visit.found.as_ref().map(ToString::to_string), visit.context.clone())
        };
        self.0.visits().iter().map(parts).collect()
    }

    fn add(&self, items: Vec<ItemParts>, workers: usize) -> Job {
        let menu = self.0.clone();
        let items = items.into_iter().map(item).collect();
        let work = |desk: Desk| async move { menu.add(&desk, items).await };
        Job::new(workers, work, |py, filed| {
            let parts = filed.iter().map(|one| Ok((&*one.item, texts(py, &one.path)?, one.weak)));
            Ok(parts.collect::<PyResult<Vec<_>>>()?.into_pyobject(py)?.into_any().unbind())
        })
    }

    fn update(&self, items: Vec<ItemParts>, workers: usize) -> Job {
        let menu = self.0.clone();
        let items = items.into_iter().map(item).collect();
        let work = |desk: Desk| async move { menu.update(&desk, items).await };
        Job::new(workers, work, |py, changed| Ok(texts(py, &changed)?.into_any().unbind()))
    }

    fn remove(&self, py: Python<'_>, ids: Vec<String>) -> PyResult<()> {
        let ids = ids.into_iter().map(Id::from).collect();
        py.detach(|| self.0.remove(&ids)).map_err(|error| raised(py, error))
    }

    fn tune(&self, tuning: Tuning) {
        self.0.tune(tuning.0);
    }

    fn record(&self, parts: VisitParts) {
        self.0.record(visit(parts));
    }

    fn retrain(&self, refresh_lookalikes: bool, show_searches: bool, workers: usize) -> Job {
        let menu = self.0.clone();
        let wishes = Wishes { refresh_lookalikes, show_searches };
        let work = move |desk: Desk| async move { menu.retrain(&desk, wishes).await };
        Job::new(workers, work, |py, draft| Ok(Draft(draft).into_pyobject(py)?.into_any().unbind()))
    }

    fn accept(&self, py: Python<'_>, draft: &Draft) -> PyResult<()> {
        self.0.accept(&draft.0).map_err(|error| raised(py, error))
    }

    fn undo(&self, py: Python<'_>) -> PyResult<()> {
        self.0.undo().map_err(|error| raised(py, error))
    }
}

/// A retrained copy of a menu.
#[pyclass(frozen, module = "tekmor._core")]
struct Draft(draft::Draft);

#[pymethods]
impl Draft {
    fn top(&self) -> Category {
        Category(self.0.top())
    }

    fn diff<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let diff = self.0.diff();
        let moved = diff.moved.iter().map(|(id, old, new)| Ok((&**id, texts(py, old)?, texts(py, new)?)));
        let learned = diff.learned.iter().map(|(id, path)| Ok((&**id, texts(py, path)?)));
        (
            texts(py, &diff.added)?,
            texts(py, &diff.removed)?,
            PyTuple::new(py, diff.renamed)?,
            PyTuple::new(py, moved.collect::<PyResult<Vec<_>>>()?)?,
            texts(py, &diff.described)?,
            PyTuple::new(py, learned.collect::<PyResult<Vec<_>>>()?)?,
        )
            .into_pyobject(py)
    }
}

/// The lines that these items make in a menu, with variants together.
#[pyfunction]
fn group_variants(py: Python<'_>, items: Vec<ItemParts>) -> PyResult<Vec<Entry>> {
    let items: Vec<Item> = items.into_iter().map(item).collect();
    let made = group(&items).map_err(|error| raised(py, error))?;
    Ok(made.into_iter().map(|entry| Entry(Arc::new(entry))).collect())
}

/// English words without the common ones, cut to their stems.
#[pyfunction]
fn english_words(text: &str) -> Vec<String> {
    wordsearch::english_words(text)
}

/// Every word in lower case and nothing more, for any language that puts spaces between words.
#[pyfunction]
fn plain_words(text: &str) -> Vec<String> {
    wordsearch::plain_words(text)
}

#[pymodule]
fn _core(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Category>()?;
    module.add_class::<Draft>()?;
    module.add_class::<EffortModel>()?;
    module.add_class::<Embedder>()?;
    module.add_class::<Engine>()?;
    module.add_class::<Entry>()?;
    module.add_class::<Job>()?;
    module.add_class::<Language>()?;
    module.add_class::<Menu>()?;
    module.add_class::<Saved>()?;
    module.add_class::<Tuning>()?;
    module.add_function(wrap_pyfunction!(group_variants, module)?)?;
    module.add_function(wrap_pyfunction!(english_words, module)?)?;
    module.add_function(wrap_pyfunction!(plain_words, module)?)?;
    module.add("LARGEST_MENU", tekmor::menu::LARGEST_MENU)?;
    module.add("MIN_CATEGORY_SIZE", tekmor::menu::MIN_CATEGORY_SIZE)?;
    module.add("ROOT", tekmor::menu::ROOT)?;
    module.add("SMALL_WORDS", tekmor::language::small_words().collect::<Vec<_>>())?;
    module.add("__version__", env!("CARGO_PKG_VERSION"))
}
