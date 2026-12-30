//! Where the core asks an app for what only the app can do, such as calling a language model.
//!
//! The core does no networking and starts no work of its own accord. Each call to it is a `Job`. An app
//! takes a `step`, gets a list of what the job needs, answers in any order, and steps again until the
//! job is done. So the same core runs under threads in Python and under promises in JavaScript, and
//! many questions can be on their way at once in both.

use std::collections::{HashMap, VecDeque};
use std::future::{poll_fn, Future};
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll, Waker};

use indexmap::IndexMap;
use serde_json::Value;

use crate::error::{Error, Kind, Result};
use crate::items::Id;
use crate::vectors::Matrix;

/// Something only the app can give.
#[derive(Clone, Debug)]
pub enum Need {
    /// A language model's reply, as JSON of this shape. The answer is an `Answer::Text`.
    Reply { planner: bool, system: String, prompt: String, shape: Arc<Value> },
    /// The same, for someone who is waiting for a screen. The app may stop waiting at any time.
    QuickReply { system: String, prompt: String, shape: Arc<Value> },
    /// A vector for each text, by the app's own embedder. The answer is an `Answer::Vectors`.
    Vectors(Vec<Arc<str>>),
    /// Each text in words, by the app's own function. The answer is an `Answer::Words`.
    Words(Vec<Arc<str>>),
    /// Item IDs by the app's own search, best first. The answer is an `Answer::Ids`.
    Search { text: String, count: usize },
    /// A recommender's scores for one spot in the menu. The answer is an `Answer::Scores`.
    Likes(Spot),
}

/// Where someone is in the menu when a recommender is asked. It holds nothing about who.
#[derive(Clone, Debug)]
pub struct Spot {
    /// What they typed, or what the app said it knows, the most important first.
    pub texts: Vec<String>,
    /// The categories that lead here, the outermost first and the one that is open last. Empty on a
    /// screen or in a search.
    pub path: Vec<Id>,
    /// The IDs to put in order. For a view, only what that person may see.
    pub items: Arc<Vec<Id>>,
}

/// What an app gives back.
#[derive(Clone, Debug)]
pub enum Answer {
    Text(String),
    Vectors(Matrix),
    Words(Vec<Vec<String>>),
    Ids(Vec<Id>),
    Scores(Scored),
}

/// A score for each item ID, on any scale.
pub type Scored = IndexMap<Id, f64>;

/// The number of one need, to answer it by.
pub type Ticket = u64;

#[derive(Default)]
struct Papers {
    last: Ticket,
    /// Needs that the app has not seen yet.
    new: Vec<(Ticket, Need)>,
    /// Questions for a model that wait for their turn.
    held: VecDeque<(Ticket, Need)>,
    /// How many questions a model may have at once, and how many it has.
    workers: usize,
    asked: Vec<Ticket>,
    answers: HashMap<Ticket, Result<Answer>>,
}

/// Where the parts of one job put their needs, and find the answers.
#[derive(Clone)]
pub struct Desk(Arc<Mutex<Papers>>);

impl Desk {
    pub fn new(workers: usize) -> Self {
        Self(Arc::new(Mutex::new(Papers { workers: workers.max(1), ..Papers::default() })))
    }

    pub async fn get(&self, need: Need) -> Result<Answer> {
        let ticket = {
            let mut papers = self.0.lock().unwrap();
            papers.last += 1;
            let ticket = papers.last;
            if matches!(need, Need::Reply { .. }) {
                papers.held.push_back((ticket, need));
                papers.release();
            } else {
                papers.new.push((ticket, need));
            }
            ticket
        };
        poll_fn(|_| match self.0.lock().unwrap().answers.remove(&ticket) {
            Some(answer) => Poll::Ready(answer),
            None => Poll::Pending,
        })
        .await
    }

    fn answer(&self, ticket: Ticket, answer: Result<Answer>) {
        let mut papers = self.0.lock().unwrap();
        papers.asked.retain(|asked| *asked != ticket);
        papers.release();
        papers.answers.insert(ticket, answer);
    }

    fn take_new(&self) -> Vec<(Ticket, Need)> {
        std::mem::take(&mut self.0.lock().unwrap().new)
    }
}

impl Papers {
    fn release(&mut self) {
        while self.asked.len() < self.workers {
            let Some((ticket, need)) = self.held.pop_front() else { return };
            self.asked.push(ticket);
            self.new.push((ticket, need));
        }
    }
}

type Work<T> = Pin<Box<dyn Future<Output = Result<T>> + Send>>;

/// One call to the core, which may need something from the app before it is done.
pub struct Job<T> {
    desk: Desk,
    work: Option<Work<T>>,
}

/// What a step came to.
pub enum Step<T> {
    Done(Result<T>),
    /// New needs. When there are none, the job waits for answers to earlier ones.
    Needs(Vec<(Ticket, Need)>),
}

impl<T> Job<T> {
    pub fn new<F>(workers: usize, work: impl FnOnce(Desk) -> F) -> Self
    where
        F: Future<Output = Result<T>> + Send + 'static,
    {
        let desk = Desk::new(workers);
        let work = Box::pin(work(desk.clone()));
        Self { desk, work: Some(work) }
    }

    pub fn step(&mut self) -> Step<T> {
        let Some(work) = &mut self.work else {
            return Step::Done(Err(Error::new(Kind::Other, "This job is done already.")));
        };
        match work.as_mut().poll(&mut Context::from_waker(Waker::noop())) {
            Poll::Ready(made) => {
                self.work = None;
                Step::Done(made)
            }
            Poll::Pending => Step::Needs(self.desk.take_new()),
        }
    }

    pub fn answer(&self, ticket: Ticket, answer: Result<Answer>) {
        self.desk.answer(ticket, answer);
    }

    /// Runs to the end with one function that answers every need.
    #[cfg(test)]
    pub fn run(mut self, mut answer: impl FnMut(Need) -> Result<Answer>) -> Result<T> {
        loop {
            match self.step() {
                Step::Done(made) => return made,
                Step::Needs(needs) => {
                    for (ticket, need) in needs {
                        self.answer(ticket, answer(need));
                    }
                }
            }
        }
    }
}

/// Does all of this side by side, and stops at the first error.
pub async fn together<T, F>(parts: impl IntoIterator<Item = F>) -> Result<Vec<T>>
where
    F: Future<Output = Result<T>>,
{
    enum Part<T, F> {
        Busy(Pin<Box<F>>),
        Done(T),
    }
    let mut parts: Vec<Part<T, F>> = parts.into_iter().map(|part| Part::Busy(Box::pin(part))).collect();
    poll_fn(|context| {
        let mut busy = false;
        for part in &mut parts {
            if let Part::Busy(work) = part {
                match work.as_mut().poll(context) {
                    Poll::Ready(Ok(made)) => *part = Part::Done(made),
                    Poll::Ready(Err(error)) => return Poll::Ready(Err(error)),
                    Poll::Pending => busy = true,
                }
            }
        }
        if busy {
            return Poll::Pending;
        }
        let done = std::mem::take(&mut parts).into_iter().filter_map(|part| match part {
            Part::Done(made) => Some(made),
            Part::Busy(_) => None,
        });
        Poll::Ready(Ok(done.collect()))
    })
    .await
}

/// Does both side by side, and stops at the first error.
pub async fn both<A, B>(
    a: impl Future<Output = Result<A>>,
    b: impl Future<Output = Result<B>>,
) -> Result<(A, B)> {
    let (mut a, mut b) = (Box::pin(a), Box::pin(b));
    let (mut made_a, mut made_b) = (None, None);
    poll_fn(move |context| {
        if made_a.is_none() {
            match a.as_mut().poll(context) {
                Poll::Ready(Ok(made)) => made_a = Some(made),
                Poll::Ready(Err(error)) => return Poll::Ready(Err(error)),
                Poll::Pending => {}
            }
        }
        if made_b.is_none() {
            match b.as_mut().poll(context) {
                Poll::Ready(Ok(made)) => made_b = Some(made),
                Poll::Ready(Err(error)) => return Poll::Ready(Err(error)),
                Poll::Pending => {}
            }
        }
        if made_a.is_some() && made_b.is_some() {
            return Poll::Ready(Ok((made_a.take().unwrap(), made_b.take().unwrap())));
        }
        Poll::Pending
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    fn question(prompt: &str) -> Need {
        let shape = Arc::new(Value::Null);
        Need::Reply { planner: false, system: String::new(), prompt: prompt.into(), shape }
    }

    #[test]
    fn a_model_gets_only_so_many_questions_at_once() {
        let mut job = Job::new(2, |desk| async move {
            let asked = ["a", "b", "c"].map(|text| desk.get(question(text)));
            Ok(together(asked).await?.len())
        });
        let Step::Needs(first) = job.step() else { panic!() };
        assert_eq!(first.len(), 2);
        job.answer(first[1].0, Ok(Answer::Text(String::new())));
        let Step::Needs(more) = job.step() else { panic!() };
        assert_eq!(more.len(), 1);
        job.answer(first[0].0, Ok(Answer::Text(String::new())));
        job.answer(more[0].0, Ok(Answer::Text(String::new())));
        assert!(matches!(job.step(), Step::Done(Ok(3))));
    }

    #[test]
    fn the_first_error_ends_a_job() {
        let mut job = Job::new(9, |desk| async move {
            both(desk.get(question("a")), desk.get(question("b"))).await.map(|_| ())
        });
        let Step::Needs(needs) = job.step() else { panic!() };
        job.answer(needs[1].0, Err(Error::new(Kind::Model, "gone")));
        assert!(matches!(job.step(), Step::Done(Err(error)) if error.message == "gone"));
    }
}
