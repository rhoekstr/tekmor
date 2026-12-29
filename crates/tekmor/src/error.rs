//! What can go wrong, named so that an app can tell one problem from another.

use std::fmt;

/// The kind of a problem. The packages for other languages turn each into an error of their own.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// The items cannot be made into a menu, such as two items with one ID.
    Catalog,
    /// A saved menu is damaged, too new, or made with another embedding model.
    Saved,
    /// The model could not be reached or did not answer.
    Model,
    /// The model declined. Asking the same thing again will not help.
    Refusal,
    /// The reply hit its length limit.
    TooLong,
    /// The prompt is too long for the model.
    ContextFull,
    /// The reply was not the JSON that was asked for.
    Garbled,
    /// A value from the app is out of range.
    Value,
    /// A value from the app is of the wrong kind.
    Type,
    /// An app's own function failed. The app gets its own error back.
    Host,
    /// Anything else that Tekmor raises on purpose.
    Other,
}

#[derive(Clone, Debug)]
pub struct Error {
    pub kind: Kind,
    pub message: String,
}

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn new(kind: Kind, message: impl Into<String>) -> Self {
        Self { kind, message: message.into() }
    }

    pub fn catalog(message: impl Into<String>) -> Self {
        Self::new(Kind::Catalog, message)
    }

    pub fn saved(message: impl Into<String>) -> Self {
        Self::new(Kind::Saved, message)
    }

    pub fn value(message: impl Into<String>) -> Self {
        Self::new(Kind::Value, message)
    }

    pub fn other(message: impl Into<String>) -> Self {
        Self::new(Kind::Other, message)
    }

    /// Whether the model answered, but not with something usable. A smaller or different question
    /// may work then.
    pub fn is_unusable_reply(&self) -> bool {
        matches!(self.kind, Kind::Refusal | Kind::TooLong | Kind::ContextFull | Kind::Garbled)
    }

    /// Whether this is about the model at all.
    pub fn is_model(&self) -> bool {
        self.kind == Kind::Model || self.is_unusable_reply()
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for Error {}
