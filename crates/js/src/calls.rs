//! Every question JavaScript can ask, by name.

use std::collections::HashSet;
use std::future::Future;
use std::sync::Arc;

use indexmap::IndexMap;
use serde::de::DeserializeOwned;
use serde_json::{json, Map, Value};
use tekmor::api::{Menu, Plan};
use tekmor::desk::{Answer, Desk, Job, Need, Step, Ticket};
use tekmor::embed::Embedder;
use tekmor::engine::{Confidence, Engine, Layers};
use tekmor::error::{Error, Result};
use tekmor::items::{Id, Item};
use tekmor::retrain::Wishes;
use tekmor::state::Tools;
use tekmor::vectors::Matrix;

use crate::error_named;
use crate::parts::{self, entries, heading, headings, opened, texts, Liked, Lines, Path, Spoken, Thing};
use crate::shelf::{self, Asked, Kept, Made};

/// The arguments of a question, taken one after the other.
struct Given(std::vec::IntoIter<Value>);

impl Given {
    fn next<T: DeserializeOwned>(&mut self) -> Result<T> {
        serde_json::from_value(self.0.next().unwrap_or_default()).map_err(parts::wrong)
    }

    fn items(&mut self) -> Result<Vec<Item>> {
        Ok(self.next::<Vec<Thing>>()?.into_iter().map(Item::from).collect())
    }

    fn engine(&mut self) -> Result<Arc<Engine>> {
        shelf::engine(self.next()?)
    }

    fn menu(&mut self) -> Result<Arc<Menu>> {
        shelf::menu(self.next()?)
    }

    fn tools(&mut self) -> Result<Tools> {
        Ok(Tools {
            embedder: shelf::embedder(self.next()?)?,
            language: self.next::<Option<Spoken>>()?.unwrap_or_default().checked()?,
            has_model: self.next()?,
            has_search: self.next()?,
        })
    }
}

/// The answer to `[name, ...arguments]`.
pub fn answer(question: &[u8], extra: &[u8]) -> Result<Value> {
    let question: Vec<Value> = serde_json::from_slice(question).map_err(parts::wrong)?;
    let mut given = Given(question.into_iter());
    let name: String = given.next()?;
    match name.as_str() {
        "about" => Ok(json!({ "version": env!("CARGO_PKG_VERSION"), "root": tekmor::menu::ROOT })),
        "drop" => {
            shelf::drop_it(given.next()?);
            Ok(Value::Null)
        }
        "embedder" | "embedder.small" | "embedder.words" => embedder(&name, &mut given, extra),
        _ => match name.split_once('.') {
            Some(("job", name)) => on_job(name, &mut given, extra),
            Some(("menu", name)) => on_menu(name, &mut given),
            Some(("draft", name)) => on_draft(name, &mut given),
            Some(("ask", name)) => asked(name, &mut given),
            _ => Err(unknown(&name)),
        },
    }
}

fn unknown(name: &str) -> Error {
    Error::other(format!("There is no question called {name}."))
}

fn kept(kept: Kept) -> Value {
    shelf::keep(kept).into()
}

fn embedder(name: &str, given: &mut Given, extra: &[u8]) -> Result<Value> {
    let made = match name {
        "embedder" => Embedder::host(given.next::<String>()?, Embedder::REMEMBERED),
        "embedder.words" => Embedder::words(),
        // The file with the words comes first, and this says where it ends.
        _ => {
            let (tokenizer, weights) = extra.split_at_checked(given.next()?).ok_or_else(|| unknown(name))?;
            Embedder::small(tokenizer, weights)?
        }
    };
    let name = made.name.clone();
    Ok(json!([shelf::keep(Kept::Embedder(Arc::new(made))), name]))
}

// Jobs

fn begin<F>(workers: usize, engine: Option<Arc<Engine>>, work: impl FnOnce(Desk) -> F) -> Result<Value>
where
    F: Future<Output = Result<Made>> + Send + 'static,
{
    Ok(shelf::begin(Asked { job: Job::new(workers, work), engine }).into())
}

fn on_job(name: &str, given: &mut Given, extra: &[u8]) -> Result<Value> {
    let number: u32 = given.next()?;
    match name {
        // The job is over when this gives `done`, and then its number is free.
        "step" => match shelf::with_job(number, |asked| asked.job.step())? {
            Step::Needs(needs) => Ok(json!({ "needs": needs.into_iter().map(need).collect::<Vec<_>>() })),
            Step::Done(made) => {
                shelf::drop_it(number);
                Ok(match made? {
                    Made::Shown(shown) => json!({ "done": shown }),
                    Made::Kept(thing) => json!({ "done": kept(thing) }),
                })
            }
        },
        // The categories that lead to this one, in the menu that the job is about.
        "trail" => {
            let engine = shelf::with_job(number, |asked| asked.engine.clone())?;
            let engine = engine.ok_or_else(|| unknown("trail"))?;
            let id: String = given.next()?;
            begin(1, None, |desk| async move { Ok(Made::Shown(headings(&engine.trail(&desk, &id).await?))) })
        }
        _ => {
            let ticket: Ticket = given.next()?;
            let answer = match name {
                "text" => Ok(Answer::Text(given.next()?)),
                "words" => Ok(Answer::Words(given.next()?)),
                "ids" => Ok(Answer::Ids(ids(given.next()?))),
                "scores" => {
                    let scores: Vec<(String, f64)> = given.next()?;
                    let scores = scores.into_iter().map(|(id, score)| (id.into(), score));
                    Ok(Answer::Scores(scores.collect::<IndexMap<_, _>>()))
                }
                "vectors" => Ok(Answer::Vectors(rows(given.next()?, extra)?)),
                "fail" => Err(error_named(&given.next::<String>()?, given.next()?)),
                _ => return Err(unknown(name)),
            };
            shelf::with_job(number, |asked| asked.job.answer(ticket, answer))?;
            Ok(Value::Null)
        }
    }
}

fn rows(width: usize, numbers: &[u8]) -> Result<Matrix> {
    if width == 0 || numbers.len() % (width * 4) != 0 {
        return Err(Error::value("These are not whole rows."));
    }
    let numbers = numbers.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]]));
    Ok(Matrix::new(width, numbers.collect()))
}

fn need((ticket, need): (Ticket, Need)) -> Value {
    match need {
        Need::Reply { planner, system, prompt, shape } => {
            json!([ticket, if planner { "plan" } else { "reply" }, system, prompt, *shape])
        }
        Need::QuickReply { system, prompt, shape } => json!([ticket, "quick", system, prompt, *shape]),
        Need::Vectors(of) => json!([ticket, "vectors", texts(&of)]),
        Need::Words(of) => json!([ticket, "words", texts(&of)]),
        Need::Search { text, count } => json!([ticket, "search", text, count]),
        Need::Likes(spot) => json!([ticket, "likes", spot.texts, texts(&spot.path), texts(&spot.items)]),
    }
}

fn ids(ids: Vec<String>) -> Vec<Id> {
    ids.into_iter().map(Id::from).collect()
}

// Changes to a menu

fn on_menu(name: &str, given: &mut Given) -> Result<Value> {
    match name {
        "fit" => {
            let (items, tools, workers) = (given.items()?, given.tools()?, given.next()?);
            let effort: Option<parts::Costs> = given.next()?;
            let tuning: Option<Map<String, Value>> = given.next()?;
            let plan = Plan {
                effort: effort.map(Into::into).unwrap_or_default(),
                tuning: tuning.as_ref().map(parts::tuning).transpose()?.unwrap_or_default(),
                multiple_homes: given.next()?,
            };
            return begin(workers, None, |desk| async move {
                Ok(Made::Kept(Kept::Menu(Arc::new(Menu::fit(desk, tools, items, plan).await?))))
            });
        }
        // What is in a saved file, and the name of the embedder it was made with.
        "read" => {
            let (text, place): (String, String) = (given.next()?, given.next()?);
            let saved = tekmor::saved::load(&text, &place)?;
            let embedder = saved.embedder.clone();
            return Ok(json!([shelf::keep(Kept::Saved(Arc::new(saved))), embedder]));
        }
        "open" => {
            let saved = shelf::saved(given.next()?)?;
            let tools = given.tools()?;
            let tuning: Option<Map<String, Value>> = given.next()?;
            let tuning = tuning.as_ref().map(parts::tuning).transpose()?;
            return Ok(kept(Kept::Menu(Arc::new(Menu::open((*saved).clone(), tools, tuning)?))));
        }
        "isFresh" => return Ok(shelf::is_fresh(given.next()?)?.into()),
        _ => {}
    }
    let menu = given.menu()?;
    match name {
        "save" => Ok(menu.save()?.into()),
        "visits" => Ok(menu.visits().iter().map(|visit| parts::path(visit)).collect()),
        "tuning" => Ok(Value::Object(menu.now().state.tuning.settings(false))),
        "itemIds" => Ok(menu.now().state.items.iter().map(|item| &*item.id).collect()),
        "seenBy" => {
            let seen: HashSet<String> = given.next()?;
            let whole = menu.now();
            let mine = whole.seen_by(|id| seen.contains(&**id))?;
            Ok(kept(Kept::View { menu, whole, mine }))
        }
        "remove" => {
            menu.remove(&ids(given.next()?).into_iter().collect())?;
            Ok(Value::Null)
        }
        // On top of the settings it has, so that one can be changed alone.
        "tune" => {
            let mut settings = menu.now().state.tuning.settings(false);
            settings.extend(given.next::<Map<String, Value>>()?);
            menu.tune(parts::tuning(&settings)?);
            Ok(Value::Null)
        }
        "record" => {
            menu.record(given.next::<Path>()?.into());
            Ok(Value::Null)
        }
        "undo" => {
            menu.undo()?;
            Ok(Value::Null)
        }
        "add" => {
            let (items, workers) = (given.items()?, given.next()?);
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
            let (items, workers) = (given.items()?, given.next()?);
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

fn on_draft(name: &str, given: &mut Given) -> Result<Value> {
    let draft = shelf::draft(given.next()?)?;
    match name {
        "top" => Ok(opened(&draft.after.top, true)),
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

// Questions to a menu, or to a view of one

fn asked(name: &str, given: &mut Given) -> Result<Value> {
    let engine = given.engine()?;
    let asked = Some(engine.clone());
    match name {
        "items" => Ok(engine.state.items.iter().map(|item| parts::thing(item)).collect()),
        "path" => Ok(json!(engine.path(&given.next::<String>()?)?)),
        "top" => {
            begin(1, asked, |desk| async move { Ok(Made::Shown(opened(&*engine.top(&desk).await?, true))) })
        }
        "place" => {
            let (layers, ask, liked): (Layers, bool, Liked) = (given.next()?, given.next()?, given.next()?);
            begin(1, asked, move |desk| async move {
                let start = engine.place(&desk, layers, ask, liked.into()).await?;
                Ok(Made::Shown(json!({
                    "menu": opened(&start.menu, false),
                    "paths": start.paths,
                    "confidence": match start.confidence {
                        Confidence::High => "high",
                        Confidence::Medium => "medium",
                        Confidence::Low => "low",
                    },
                    "reason": start.reason,
                    "source": if start.guessed { "llm" } else { "embeddings" },
                    "related": entries(&start.related),
                })))
            })
        }
        "screen" => {
            let (layers, layout): (Layers, Lines) = (given.next()?, given.next()?);
            let layout = layout.checked()?;
            let (also, liked): (Option<Vec<String>>, Liked) = (given.next()?, given.next()?);
            begin(1, asked, move |desk| async move {
                let made = engine.screen(&desk, layers, &layout, also.map(ids), liked.into()).await?;
                Ok(Made::Shown(json!({
                    "results": entries(&made.results),
                    "more": entries(&made.more),
                    "menus": headings(&made.menus),
                    "matched": made.matched,
                })))
            })
        }
        "open" => {
            let (id, layers): (String, Layers) = (given.next()?, given.next()?);
            let (limit, liked): (Option<usize>, Liked) = (given.next()?, given.next()?);
            begin(1, asked, move |desk| async move {
                let made = engine.open(&desk, &id, layers, limit, liked.into()).await?;
                Ok(Made::Shown(json!({
                    "heading": heading(&made.category),
                    "items": entries(&made.items),
                    "headings": headings(&made.headings),
                    "rest": entries(&made.rest),
                })))
            })
        }
        "beside" => {
            let (id, limit): (String, usize) = (given.next()?, given.next()?);
            begin(1, asked, move |desk| async move {
                let found = engine.beside(&desk, &id, limit).await?;
                Ok(Made::Shown(found.iter().map(|one| opened(one, false)).collect()))
            })
        }
        "search" => {
            let (text, limit, liked): (String, usize, Liked) = (given.next()?, given.next()?, given.next()?);
            begin(1, asked, move |desk| async move {
                Ok(Made::Shown(entries(&engine.search(&desk, &text, limit, liked.into()).await?)))
            })
        }
        "health" => begin(1, asked, |desk| async move {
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
                "retrain": health.retrain(),
            })))
        }),
        _ => Err(unknown(name)),
    }
}
