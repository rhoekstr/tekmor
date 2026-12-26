# Releasing

`.github/workflows/release.yml` does the work. Every push to `main` is tested on Python 3.11 to 3.13 and built. A pushed tag also makes a GitHub release with the package attached. Publishing to PyPI is a separate step, started by hand.

## Once, before the first release

PyPI has to know which workflow may publish. Sign in, open https://pypi.org/manage/account/publishing/, and add a pending publisher for GitHub:

| Field | Value |
| --- | --- |
| PyPI project name | `tekmor` |
| Owner | `rhoekstr` |
| Repository name | `tekmor` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

Then change the install lines in `README.md` from the GitHub address to `pip install 'tekmor[embed]'`. Do it before the tag, because PyPI shows the README as it was at the tag.

## Each release

1. Set `__version__` in `src/tekmor/__init__.py`.
2. In `CHANGELOG.md`, put the date in place of "unreleased". That part becomes the release notes.
3. Commit, push `main`, and wait for its run to pass.
4. Push a tag with the same number, and wait for the GitHub release:

```bash
git tag -a v1.0.0 -m "Tekmor 1.0.0" && git push origin v1.0.0
```

5. Publish that tag to PyPI:

```bash
gh workflow run release.yml --ref v1.0.0
```

A version can never be uploaded to PyPI twice, not even after it is deleted. A mistake needs a new number.
