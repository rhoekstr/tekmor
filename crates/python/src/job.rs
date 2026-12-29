//! One call to the core, step by step. `tekmor.host` runs it, and answers what it needs.

use std::future::Future;
use std::sync::{Arc, Mutex};

use indexmap::IndexMap;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyTuple;
use tekmor::desk::{self, Answer, Desk, Need, Step, Ticket};
use tekmor::error::Result;
use tekmor::vectors::Matrix;

use crate::errors::{from_class, raised};
use crate::menu::texts;

/// What a job made, waiting to be turned into something for Python.
type Made = Box<dyn FnOnce(Python<'_>) -> PyResult<Py<PyAny>> + Send>;

enum Stage {
    Busy(desk::Job<Made>),
    Done(Result<Made>),
    Taken,
}

#[pyclass(frozen, module = "tekmor._core")]
pub struct Job(Mutex<Stage>);

impl Job {
    /// Does `work` when Python takes steps, and gives what `shown` makes of the result.
    pub fn new<T, F>(
        workers: usize,
        work: impl FnOnce(Desk) -> F + Send + 'static,
        shown: impl FnOnce(Python<'_>, T) -> PyResult<Py<PyAny>> + Send + 'static,
    ) -> Self
    where
        T: Send + 'static,
        F: Future<Output = Result<T>> + Send + 'static,
    {
        let work = desk::Job::new(workers, |desk| {
            let work = work(desk);
            async move {
                let made = work.await?;
                Ok(Box::new(|py: Python<'_>| shown(py, made)) as Made)
            }
        });
        Self(Mutex::new(Stage::Busy(work)))
    }

    fn answer(&self, ticket: Ticket, answer: Result<Answer>) {
        if let Stage::Busy(work) = &*self.0.lock().unwrap() {
            work.answer(ticket, answer);
        }
    }
}

#[pymethods]
impl Job {
    /// The new needs, each with its ticket and its kind. None when the job is done.
    fn step<'py>(&self, py: Python<'py>) -> PyResult<Option<Vec<Bound<'py, PyTuple>>>> {
        let needs = py.detach(|| {
            let mut stage = self.0.lock().unwrap();
            let Stage::Busy(work) = &mut *stage else { return None };
            match work.step() {
                Step::Needs(needs) => Some(needs),
                Step::Done(made) => {
                    *stage = Stage::Done(made);
                    None
                }
            }
        });
        needs
            .map(|needs| needs.into_iter().map(|(ticket, need)| shown(py, ticket, need)).collect())
            .transpose()
    }

    fn result(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        let stage = std::mem::replace(&mut *self.0.lock().unwrap(), Stage::Taken);
        match stage {
            Stage::Done(Ok(made)) => made(py),
            Stage::Done(Err(error)) => Err(raised(py, error)),
            _ => Err(PyRuntimeError::new_err("There is no result to take.")),
        }
    }

    fn text(&self, ticket: Ticket, text: String) {
        self.answer(ticket, Ok(Answer::Text(text)));
    }

    /// Rows of 32-bit numbers in this machine's own order, all in one piece.
    fn vectors(&self, ticket: Ticket, width: usize, numbers: &[u8]) -> PyResult<()> {
        if width == 0 || numbers.len() % (width * 4) != 0 {
            return Err(PyValueError::new_err("These are not whole rows."));
        }
        let numbers = numbers.chunks_exact(4).map(|b| f32::from_ne_bytes([b[0], b[1], b[2], b[3]]));
        self.answer(ticket, Ok(Answer::Vectors(Matrix::new(width, numbers.collect()))));
        Ok(())
    }

    fn words(&self, ticket: Ticket, words: Vec<Vec<String>>) {
        self.answer(ticket, Ok(Answer::Words(words)));
    }

    fn ids(&self, ticket: Ticket, ids: Vec<String>) {
        self.answer(ticket, Ok(Answer::Ids(ids.into_iter().map(Arc::from).collect())));
    }

    fn scores(&self, ticket: Ticket, scores: Vec<(String, f64)>) {
        let scores: IndexMap<_, _> = scores.into_iter().map(|(id, score)| (id.into(), score)).collect();
        self.answer(ticket, Ok(Answer::Scores(scores)));
    }

    /// Says that a need cannot be met, with the name of an error in `tekmor.errors`.
    fn fail(&self, ticket: Ticket, error: &str, message: String) {
        self.answer(ticket, Err(from_class(error, message)));
    }
}

fn shown(py: Python<'_>, ticket: Ticket, need: Need) -> PyResult<Bound<'_, PyTuple>> {
    match need {
        Need::Reply { planner, system, prompt, shape } => {
            (ticket, if planner { "plan" } else { "reply" }, system, prompt, shape.to_string())
                .into_pyobject(py)
        }
        Need::QuickReply { system, prompt, shape } => {
            (ticket, "quick", system, prompt, shape.to_string()).into_pyobject(py)
        }
        Need::Vectors(of) => (ticket, "vectors", texts(py, &of)?).into_pyobject(py),
        Need::Words(of) => (ticket, "words", texts(py, &of)?).into_pyobject(py),
        Need::Search { text, count } => (ticket, "search", text, count).into_pyobject(py),
        Need::Likes(spot) => {
            let (said, path) = (texts(py, &spot.texts)?, texts(py, &spot.path)?);
            (ticket, "likes", said, path, texts(py, &spot.items)?).into_pyobject(py)
        }
    }
}
