//! The parts of a menu as Python objects. Each points into the menu, so none is a copy.

use std::hash::{DefaultHasher, Hash, Hasher};
use std::sync::Arc;

use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use tekmor::effort;
use tekmor::items::{self, Id};
use tekmor::menu::{self, Choice};

use crate::errors::raised;

fn hash(id: &Id) -> u64 {
    let mut hasher = DefaultHasher::new();
    id.hash(&mut hasher);
    hasher.finish()
}

/// One line in a menu: a single item, or a group of variants behind a picker.
#[pyclass(frozen, eq, module = "tekmor", name = "Entry")]
#[derive(PartialEq)]
pub struct Entry(pub Arc<items::Entry>);

#[pymethods]
impl Entry {
    #[new]
    #[pyo3(signature = (id, name, text, item_ids, hint=String::new(), short=String::new(), category=String::new(), r#type=String::new(), detail=String::new()))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        id: String,
        name: String,
        text: String,
        item_ids: Vec<String>,
        hint: String,
        short: String,
        category: String,
        r#type: String,
        detail: String,
    ) -> Self {
        let item_ids = item_ids.into_iter().map(Id::from).collect();
        let of_type = r#type;
        let id = id.into();
        Self(Arc::new(items::Entry { id, name, text, item_ids, hint, short, category, of_type, detail }))
    }

    #[getter]
    fn id(&self) -> &str {
        &self.0.id
    }

    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    #[getter]
    fn text(&self) -> &str {
        &self.0.text
    }

    #[getter]
    fn item_ids<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        texts(py, &self.0.item_ids)
    }

    #[getter]
    fn hint(&self) -> &str {
        &self.0.hint
    }

    #[getter]
    fn short(&self) -> &str {
        &self.0.short
    }

    #[getter]
    fn category(&self) -> &str {
        &self.0.category
    }

    #[getter(r#type)]
    fn of_type(&self) -> &str {
        &self.0.of_type
    }

    #[getter]
    fn detail(&self) -> &str {
        &self.0.detail
    }

    #[getter]
    fn label(&self) -> String {
        self.0.label()
    }

    #[getter]
    fn full(&self) -> String {
        self.0.full()
    }

    #[getter]
    fn embedded(&self) -> String {
        self.0.embedded()
    }

    fn __hash__(&self) -> u64 {
        hash(&self.0.id)
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        Ok(format!("Entry(id={}, label={})", repr(py, &self.0.id)?, repr(py, &self.0.label())?))
    }

    /// So that a screen can be copied, and kept in an app's own cache.
    fn __getnewargs__<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let items::Entry { id, name, text, hint, short, category, of_type, detail, .. } = &*self.0;
        let ids = self.item_ids(py)?;
        (&**id, name, text, ids, hint, short, category, of_type, detail).into_pyobject(py)
    }
}

/// An option that opens another menu. The top of a menu is a category too.
#[pyclass(frozen, eq, module = "tekmor", name = "Category")]
#[derive(PartialEq)]
pub struct Category(pub Arc<menu::Category>);

#[pymethods]
impl Category {
    #[new]
    #[pyo3(signature = (id, title, options, under=String::new(), step=false))]
    fn new(
        id: String,
        title: String,
        options: &Bound<'_, PyAny>,
        under: String,
        step: bool,
    ) -> PyResult<Self> {
        let options = options.try_iter()?.map(|option| choice(&option?)).collect::<PyResult<_>>()?;
        Ok(Self(Arc::new(menu::Category { id: id.into(), title, options, under, step })))
    }

    #[getter]
    fn id(&self) -> &str {
        &self.0.id
    }

    #[getter]
    fn title(&self) -> &str {
        &self.0.title
    }

    #[getter]
    fn options<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        options(py, &self.0.options)
    }

    #[getter]
    fn under(&self) -> &str {
        &self.0.under
    }

    #[getter]
    fn step(&self) -> bool {
        self.0.step
    }

    #[getter]
    fn label(&self) -> String {
        let menu::Category { title, under, .. } = &*self.0;
        if under.is_empty() {
            title.clone()
        } else {
            format!("{under} › {title}")
        }
    }

    fn categories(&self) -> Vec<Self> {
        fn walk(category: &Arc<menu::Category>, found: &mut Vec<Category>) {
            found.push(Category(category.clone()));
            category.headings().for_each(|inside| walk(inside, found));
        }
        let mut found = Vec::new();
        walk(&self.0, &mut found);
        found
    }

    fn entries(&self) -> Vec<Entry> {
        self.0.entries().into_iter().map(|entry| Entry(entry.clone())).collect()
    }

    fn distinct(&self) -> Vec<Entry> {
        entries(self.0.distinct())
    }

    fn by_item<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let found = PyDict::new(py);
        for (id, entry) in self.0.by_item() {
            found.set_item(&*id, Entry(entry))?;
        }
        Ok(found)
    }

    fn __hash__(&self) -> u64 {
        hash(&self.0.id)
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let (id, label) = (repr(py, &self.0.id)?, repr(py, &self.label())?);
        Ok(format!("Category(id={id}, label={label}, options={})", self.0.options.len()))
    }

    fn __getnewargs__<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let menu::Category { id, title, under, step, .. } = &*self.0;
        (&**id, title, self.options(py)?, under, step).into_pyobject(py)
    }
}

/// What opening a menu, reading a line and going back cost a person, counted in lines read.
#[pyclass(frozen, eq, module = "tekmor", name = "EffortModel")]
#[derive(PartialEq)]
pub struct EffortModel(pub effort::EffortModel);

#[pymethods]
impl EffortModel {
    #[new]
    #[pyo3(signature = (open_cost=18.0, read_cost=1.0, back_in_opens=2.0))]
    fn new(py: Python<'_>, open_cost: f64, read_cost: f64, back_in_opens: f64) -> PyResult<Self> {
        let made = effort::EffortModel { open_cost, read_cost, back_in_opens }.checked();
        made.map(Self).map_err(|error| raised(py, error))
    }

    #[getter]
    fn open_cost(&self) -> f64 {
        self.0.open_cost
    }

    #[getter]
    fn read_cost(&self) -> f64 {
        self.0.read_cost
    }

    #[getter]
    fn back_in_opens(&self) -> f64 {
        self.0.back_in_opens
    }

    #[getter]
    fn back_cost(&self) -> f64 {
        self.0.back_cost()
    }

    fn opening(&self, options: usize) -> f64 {
        self.0.opening(options)
    }

    fn best_size(&self) -> f64 {
        self.0.best_size()
    }

    fn giving_up(&self, moves: usize) -> f64 {
        self.0.giving_up(moves)
    }

    fn __hash__(&self) -> u64 {
        let mut hasher = DefaultHasher::new();
        [self.0.open_cost, self.0.read_cost, self.0.back_in_opens].map(f64::to_bits).hash(&mut hasher);
        hasher.finish()
    }

    fn __repr__(&self) -> String {
        let effort::EffortModel { open_cost, read_cost, back_in_opens } = self.0;
        format!(
            "EffortModel(open_cost={open_cost:?}, read_cost={read_cost:?}, back_in_opens={back_in_opens:?})"
        )
    }

    fn __getnewargs__(&self) -> (f64, f64, f64) {
        (self.0.open_cost, self.0.read_cost, self.0.back_in_opens)
    }
}

fn repr(py: Python<'_>, text: &str) -> PyResult<String> {
    text.into_pyobject(py)?.repr()?.extract()
}

fn choice(option: &Bound<'_, PyAny>) -> PyResult<Choice> {
    if let Ok(category) = option.cast::<Category>() {
        return Ok(category.get().0.clone().into());
    }
    match option.cast::<Entry>() {
        Ok(entry) => Ok(entry.get().0.clone().into()),
        Err(_) => Err(PyTypeError::new_err("The options of a category are categories and entries.")),
    }
}

/// A tuple of texts, from anything that holds some.
pub fn texts<'py, T: AsRef<str>>(py: Python<'py>, texts: &[T]) -> PyResult<Bound<'py, PyTuple>> {
    PyTuple::new(py, texts.iter().map(AsRef::as_ref))
}

pub fn entries(entries: Vec<Arc<items::Entry>>) -> Vec<Entry> {
    entries.into_iter().map(Entry).collect()
}

pub fn categories(categories: Vec<Arc<menu::Category>>) -> Vec<Category> {
    categories.into_iter().map(Category).collect()
}

fn options<'py>(py: Python<'py>, options: &[Choice]) -> PyResult<Bound<'py, PyTuple>> {
    let shown = options.iter().map(|option| match option {
        Choice::Category(inside) => Ok(Category(inside.clone()).into_pyobject(py)?.into_any()),
        Choice::Entry(entry) => Ok(Entry(entry.clone()).into_pyobject(py)?.into_any()),
    });
    PyTuple::new(py, shown.collect::<PyResult<Vec<_>>>()?)
}
