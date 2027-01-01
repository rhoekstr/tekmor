//! The questions that make or change a menu. The small version, for pages that only search, goes without.

use std::sync::Arc;

use serde_json::{json, Map, Value};
use tekmor::api::{Menu, Plan};
use tekmor::engine::Engine;
use tekmor::error::Result;
use tekmor::items::Item;
use tekmor::retrain::Wishes;

use crate::calls::{begin, ids, unknown, Given};
use crate::parts::{self, opened, texts, Thing};
use crate::shelf::{self, Kept, Made};

fn items(given: &mut Given) -> Result<Vec<Item>> {
    Ok(given.next::<Vec<Thing>>()?.into_iter().map(Item::from).collect())
}

pub fn fit(given: &mut Given) -> Result<Value> {
    let (items, tools, workers) = (items(given)?, given.tools()?, given.next()?);
    let effort: Option<parts::Costs> = given.next()?;
    let tuning: Option<Map<String, Value>> = given.next()?;
    let plan = Plan {
        effort: effort.map(Into::into).unwrap_or_default(),
        tuning: tuning.as_ref().map(parts::tuning).transpose()?.unwrap_or_default(),
        multiple_homes: given.next()?,
        type_field: given.next()?,
        heading_field: given.next()?,
    };
    begin(workers, None, |desk| async move {
        Ok(Made::Kept(Kept::Menu(Arc::new(Menu::fit(desk, tools, items, plan).await?))))
    })
}

pub fn on_menu(name: &str, menu: Arc<Menu>, given: &mut Given) -> Result<Value> {
    match name {
        "save" => Ok(menu.save()?.into()),
        "remove" => {
            menu.remove(&ids(given.next()?).into_iter().collect())?;
            Ok(Value::Null)
        }
        "undo" => {
            menu.undo()?;
            Ok(Value::Null)
        }
        "add" => {
            let (items, workers) = (items(given)?, given.next()?);
            begin(workers, None, |desk| async move {
                let filed = menu.add(&desk, items).await?;
                let shown = filed.iter().map(|one| {
                    let fit = if one.weak { "weak" } else { "strong" };
                    json!({ "itemId": &*one.item, "path": one.path, "fit": fit })
                });
                Ok(Made::Shown(shown.collect()))
            })
        }
        "update" => {
            let (items, workers) = (items(given)?, given.next()?);
            begin(workers, None, |desk| async move {
                Ok(Made::Shown(json!(texts(&menu.update(&desk, items).await?))))
            })
        }
        "retrain" => {
            let wishes = Wishes { refresh_lookalikes: given.next()?, show_searches: given.next()? };
            begin(given.next()?, None, |desk| async move {
                Ok(Made::Kept(Kept::Draft(Arc::new(menu.retrain(&desk, wishes).await?))))
            })
        }
        _ => Err(unknown(name)),
    }
}

pub fn health(engine: Arc<Engine>) -> Result<Value> {
    begin(1, Some(engine.clone()), |desk| async move {
        let health = engine.health(&desk).await?;
        Ok(Made::Shown(json!({
            "items": health.items,
            "categories": health.categories,
            "levels": health.levels,
            "added": health.added,
            "repeated": health.repeated,
            "weak": texts(&health.weak),
            "crowded": texts(&health.crowded),
            "thin": texts(&health.thin),
            "unclear": texts(&health.unclear),
            "moved": texts(&health.moved),
            "sameName": texts(&health.same),
            "unplaced": texts(&health.unplaced),
            "retrain": health.retrain(),
        })))
    })
}

pub fn on_draft(name: &str, given: &mut Given) -> Result<Value> {
    let draft = shelf::draft(given.next()?)?;
    match name {
        "top" => Ok(opened(&draft.top(), true)),
        "accept" => {
            given.menu()?.accept(&draft)?;
            Ok(Value::Null)
        }
        "diff" => {
            let diff = draft.diff();
            let renamed = diff.renamed.iter().map(|(old, new)| json!({ "from": old, "to": new }));
            let moved =
                diff.moved.iter().map(|(id, old, new)| json!({ "itemId": &**id, "from": old, "to": new }));
            let learned = diff.learned.iter().map(|(id, path)| json!({ "itemId": &**id, "path": path }));
            Ok(json!({
                "added": diff.added,
                "removed": diff.removed,
                "renamed": renamed.collect::<Vec<_>>(),
                "moved": moved.collect::<Vec<_>>(),
                "described": texts(&diff.described),
                "learned": learned.collect::<Vec<_>>(),
            }))
        }
        _ => Err(unknown(name)),
    }
}
