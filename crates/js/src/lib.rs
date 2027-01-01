//! Tekmor's core for its JavaScript package.
//!
//! WebAssembly functions take and give numbers alone. So there is one function, `call`, that reads a
//! question as JSON from memory and leaves the answer there as JSON. What JavaScript holds on to, such
//! as a menu, stays on a shelf here and goes by its number. `js/src/core.js` is the other side.

#[cfg(feature = "building")]
mod building;
mod calls;
mod parts;
mod shelf;

use tekmor::error::{Error, Kind};

/// Room for this many bytes, for JavaScript to write into.
#[no_mangle]
pub extern "C" fn room(size: usize) -> *mut u8 {
    let room: Box<[u8]> = vec![0; size].into_boxed_slice();
    Box::into_raw(room).cast()
}

/// Gives back what `room` or `call` gave.
///
/// # Safety
/// It must be one of those, with its whole size, and must not be used again.
#[no_mangle]
pub unsafe extern "C" fn clear(start: *mut u8, size: usize) {
    drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(start, size)));
}

/// Answers `[name, ...arguments]`, with numbers or files that are too large for JSON in `extra`.
///
/// The answer begins with its size in four bytes. It is `{"made": ...}` or `{"error": [kind, message]}`.
///
/// # Safety
/// Both must be from `room`, with their whole sizes.
#[no_mangle]
pub unsafe extern "C" fn call(
    question: *const u8,
    size: usize,
    extra: *const u8,
    extra_size: usize,
) -> *mut u8 {
    let question = std::slice::from_raw_parts(question, size);
    let extra = std::slice::from_raw_parts(extra, extra_size);
    let answer = match calls::answer(question, extra) {
        Ok(made) => serde_json::json!({ "made": made }),
        Err(error) => serde_json::json!({ "error": [name(error.kind), error.message] }),
    };
    let answer = answer.to_string();
    let size = u32::try_from(answer.len()).expect("the memory of WebAssembly is smaller than that");
    let answer = [&size.to_le_bytes()[..], answer.as_bytes()].concat();
    Box::into_raw(answer.into_boxed_slice()).cast()
}

/// Each kind of error, with the name of its class in JavaScript.
const CLASSES: [(Kind, &str); 10] = [
    (Kind::Catalog, "CatalogError"),
    (Kind::Saved, "SavedMenuError"),
    (Kind::Model, "ModelError"),
    (Kind::Refusal, "RefusalError"),
    (Kind::TooLong, "TooLongError"),
    (Kind::ContextFull, "ContextFullError"),
    (Kind::Garbled, "GarbledReplyError"),
    (Kind::Other, "TekmorError"),
    (Kind::Value, "RangeError"),
    (Kind::Type, "TypeError"),
];

fn name(kind: Kind) -> &'static str {
    CLASSES.iter().find(|(known, _)| *known == kind).map_or("TekmorError", |(_, name)| name)
}

fn error_named(name: &str, message: String) -> Error {
    let kind = CLASSES.iter().find(|(_, class)| *class == name).map(|(kind, _)| *kind);
    Error::new(kind.unwrap_or(Kind::Model), message)
}
