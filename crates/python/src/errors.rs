//! Errors in both directions: the core's as Python's own, and a model's as the core's.

use pyo3::prelude::*;
use tekmor::error::{Error, Kind};

/// Each kind, with the name of its class in `tekmor.errors`.
const CLASSES: [(Kind, &str); 8] = [
    (Kind::Catalog, "CatalogError"),
    (Kind::Saved, "SavedMenuError"),
    (Kind::Model, "ModelError"),
    (Kind::Refusal, "RefusalError"),
    (Kind::TooLong, "TooLongError"),
    (Kind::ContextFull, "ContextFullError"),
    (Kind::Garbled, "GarbledReplyError"),
    (Kind::Other, "TekmorError"),
];

pub fn raised(py: Python<'_>, error: Error) -> PyErr {
    let (module, name) = match error.kind {
        Kind::Value => ("builtins", "ValueError"),
        Kind::Type => ("builtins", "TypeError"),
        kind => {
            let class = CLASSES.iter().find(|(known, _)| *known == kind);
            ("tekmor.errors", class.map_or("TekmorError", |(_, name)| name))
        }
    };
    let made = py.import(module).and_then(|module| module.getattr(name)?.call1((error.message,)));
    made.map_or_else(|failed| failed, PyErr::from_value)
}

pub fn from_class(name: &str, message: String) -> Error {
    let kind = CLASSES.iter().find(|(_, class)| *class == name);
    Error::new(kind.map_or(Kind::Model, |(kind, _)| *kind), message)
}
