//! What JavaScript holds on to, by number. JavaScript has one thread, and so does this.

use std::cell::RefCell;
use std::collections::HashMap;
use std::sync::Arc;

use serde_json::Value;
use tekmor::api::Menu;
use tekmor::desk::Job;
#[cfg(feature = "building")]
use tekmor::draft::Draft;
use tekmor::embed::Embedder;
use tekmor::engine::Engine;
use tekmor::error::{Error, Result};
use tekmor::saved::Loaded;

/// What a job made. A menu or a draft goes on the shelf, and anything else is ready as JSON.
pub enum Made {
    Shown(Value),
    #[cfg(feature = "building")]
    Kept(Kept),
}

/// A job, and the menu it asks, so that a recommender hears of the same one.
pub struct Asked {
    pub job: Job<Made>,
    pub engine: Option<Arc<Engine>>,
}

#[derive(Clone)]
pub enum Kept {
    Embedder(Arc<Embedder>),
    Saved(Arc<Loaded>),
    Menu(Arc<Menu>),
    #[cfg(feature = "building")]
    Draft(Arc<Draft>),
    /// What is left of a menu for one person, and the whole menu that it was made from.
    View {
        menu: Arc<Menu>,
        whole: Arc<Engine>,
        mine: Arc<Engine>,
    },
}

#[derive(Default)]
struct Shelf {
    last: u32,
    kept: HashMap<u32, Kept>,
    jobs: HashMap<u32, Asked>,
}

thread_local! {
    static SHELF: RefCell<Shelf> = RefCell::default();
}

fn missing() -> Error {
    Error::other("This menu is closed.")
}

pub fn keep(kept: Kept) -> u32 {
    SHELF.with_borrow_mut(|shelf| {
        shelf.last += 1;
        shelf.kept.insert(shelf.last, kept);
        shelf.last
    })
}

pub fn begin(asked: Asked) -> u32 {
    SHELF.with_borrow_mut(|shelf| {
        shelf.last += 1;
        shelf.jobs.insert(shelf.last, asked);
        shelf.last
    })
}

pub fn drop_it(number: u32) {
    // Taken out first, because it may be large and must not be dropped while the shelf is in use.
    let gone = SHELF.with_borrow_mut(|shelf| (shelf.kept.remove(&number), shelf.jobs.remove(&number)));
    drop(gone);
}

fn kept(number: u32) -> Result<Kept> {
    SHELF.with_borrow(|shelf| shelf.kept.get(&number).cloned()).ok_or_else(missing)
}

pub fn with_job<T>(number: u32, work: impl FnOnce(&mut Asked) -> T) -> Result<T> {
    SHELF.with_borrow_mut(|shelf| shelf.jobs.get_mut(&number).map(work)).ok_or_else(missing)
}

pub fn embedder(number: u32) -> Result<Arc<Embedder>> {
    if let Kept::Embedder(found) = kept(number)? {
        Ok(found)
    } else {
        Err(missing())
    }
}

pub fn saved(number: u32) -> Result<Arc<Loaded>> {
    if let Kept::Saved(found) = kept(number)? {
        Ok(found)
    } else {
        Err(missing())
    }
}

pub fn menu(number: u32) -> Result<Arc<Menu>> {
    if let Kept::Menu(found) = kept(number)? {
        Ok(found)
    } else {
        Err(missing())
    }
}

#[cfg(feature = "building")]
pub fn draft(number: u32) -> Result<Arc<Draft>> {
    if let Kept::Draft(found) = kept(number)? {
        Ok(found)
    } else {
        Err(missing())
    }
}

/// Whether a view still shows its menu as it is now.
pub fn is_fresh(number: u32) -> Result<bool> {
    match kept(number)? {
        Kept::View { menu, whole, .. } => Ok(Arc::ptr_eq(&menu.now(), &whole)),
        _ => Err(missing()),
    }
}

/// What answers the questions put to a menu, or to a view of one.
pub fn engine(number: u32) -> Result<Arc<Engine>> {
    match kept(number)? {
        Kept::Menu(menu) => Ok(menu.now()),
        Kept::View { mine, .. } => Ok(mine),
        _ => Err(missing()),
    }
}
