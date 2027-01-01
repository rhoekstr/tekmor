# Releasing

`.github/workflows/release.yml` does the work. Every push to `main` tests the core, the Python package on Linux, Mac and Windows, and the JavaScript package, and builds them all. A pushed tag also makes a GitHub release with the packages attached. Publishing to PyPI and npm are separate steps, started by hand.

## Once, before the first release

**PyPI** has to know which workflow may publish. Sign in, open https://pypi.org/manage/account/publishing/, and add a pending publisher for GitHub:

| Field | Value |
| --- | --- |
| PyPI project name | `tekmor` |
| Owner | `rhoekstr` |
| Repository name | `tekmor` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

**npm** needs an account, and `npm login` on the machine that publishes.

**The install line.** Do this before the tag, because PyPI shows the README as it was then. In `README.md`, change the GitHub address to `pip install tekmor`, and drop the sentence about Rust. Keep the one about crates.io, where another project has the name.

The run for a tag fails when this is forgotten.

**1.0.0, 1.1.0, 1.2.0 and 1.3.0 went to npm alone,** on December 31, 2026 and January 1, 2027. PyPI starts with a later number.

## Each release

1. Set the version in `Cargo.toml`, which Python uses too, and in `js/package.json`. Run `cargo check`, so that `Cargo.lock` follows. A test fails when the two differ.
2. In `CHANGELOG.md`, put the date in place of "unreleased". That part becomes the release notes. In both READMEs, take out the line that says this version isn't on npm yet, because npm shows the README it was published with.
3. Commit, push `main`, and wait for its run to pass.
4. Push a tag with the same number, and wait for the GitHub release:

```bash
git tag -a v1.3.0 -m "Tekmor 1.3.0" && git push origin v1.3.0
```

5. Publish that tag to PyPI:

```bash
gh workflow run release.yml --ref v1.3.0
```

6. Publish the same file that is attached to the GitHub release to npm, after checking it once more for duplicate files:

```bash
gh release download v1.3.0 --pattern 'tekmor-*.tgz' && python3 tools/check_package.py tekmor-1.3.0.tgz && npm publish ./tekmor-1.3.0.tgz
```

Every run checks all packages with `tools/check_package.py`. It refuses files that are the same, files that are named like a copy, such as `index 2.js`, and files that are neither in git nor made by the build.

If the upload to PyPI breaks off halfway, open that run on GitHub and choose "Re-run failed jobs". A new run would build the packages again, and PyPI refuses a second file with the same name.

A version can never be uploaded to PyPI or npm twice, not even after it is deleted. A mistake needs a new number.
