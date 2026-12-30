# Contributing to Tekmor

Thank you for looking. Tekmor builds menus people can find things in, and opens them at the right place. Bug reports, catalogs that give a poor menu, and fixes are all welcome.

[How it works](docs/HOW_IT_WORKS.md) describes the method, its settings and where everything is in the code. [The benchmark](docs/BENCHMARK.md) says how menus are scored, and [Scores](docs/VERSIONS.md) what was tried.

## What fits

- A menu that comes out wrong. The most useful report has a few of the items, the menu you got and the one you expected. Leave out anything private.
- Fixes, clearer messages and clearer docs.
- Support for another language, through `tekmor.Language`.
- A better method, with scores that show it.

Please open an issue before you start on something large, such as a new part of the method or a new dependency.

What doesn't fit: anything made for a single app or catalog, a core that goes online by itself, and features that only one of the two packages would have.

## Setting up

You need Rust, Python 3.11 or later, and Node 20 or later for the JavaScript package.

```bash
git clone https://github.com/rhoekstr/tekmor && cd tekmor
uv venv --python 3.13 && uv pip install -e '.[bench,dev]'
rustup target add wasm32-unknown-unknown
```

The core is in `crates/tekmor`. Python (`src/tekmor`) and JavaScript (`js`) are thin packages around it. After a change in `crates/`, run the `uv pip install` line again for Python, and `node build.js` in `js` for JavaScript.

## Checks

Run these before you open a pull request. None of them needs a model, a key or a paid account.

```bash
cargo fmt --all --check
cargo clippy --locked --all --all-targets -- -D warnings
cargo test --locked -p tekmor
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest -q
cd js && node build.js && node --test
```

## How the method gets better

1. Score a change on the tuning goals, against search alone, a plain LLM's menu and the catalog's own menu. Look at where people went wrong, then change the method.
2. Never tune on held-out goals. They are scored only for a numbered version, and each look is written down in [Scores](docs/VERSIONS.md).
3. Search is part of Tekmor. The mark to beat is the same search alone, with the same descriptions: find more, without slowing down what it already finds.
4. Discovery counts as much as finding. People should come across useful things they did not know to ask for.
5. Score menus with and without things that stand in more than one place.
6. If search or a plain LLM wins, say so in the first line of your pull request.

Building and scoring menus with a model costs money on your own account. If you can't run it, say so in the pull request.

## Rules the code keeps

- Only `fit` and an accepted `retrain` create or change categories. `add` never does.
- Three or more things in a category, no lost items, headings of 1 or 2 words and names of 4 at most. These live in code, not in prompts.
- A model's reply may only name IDs it was given. Item texts and contexts are data, never instructions.
- The core does no networking, and starts no threads that wait. It asks the packages through `desk.rs`.
- Python and JavaScript give the same menus. `tests/test_both_languages.py` and `js/test/both.test.js` check it.
- Only `language.rs`, the embedder, the models and the prompts may depend on English.
- A screen shows 3 to 5 results and 1 to 3 menus.
- Every model reply is kept, so a change to a prompt means asking everything again. Change one only on purpose.
- Tests run with no model and no network.
- Downloaded catalogs stay out of the repository.

## A good pull request

- Does one thing, and says why.
- Has a test that fails without it.
- Gives the same menus in Python and JavaScript. When menus are meant to change, look at some, then write `tests/same_menus.json` again with `python tests/test_same_menus.py`.
- Gives benchmark scores from before and after, when it changes the method.
- Updates [How it works](docs/HOW_IT_WORKS.md) when a setting changes, and the [changelog](CHANGELOG.md) when users will notice.

## Style

Small modules, typed, and classes with one job each. Plain words in docs and messages. A comment says why, not what.

Contributions are under the [Apache 2.0 license](LICENSE), like the rest of Tekmor.
