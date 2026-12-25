# Releasing

A pushed tag does the work: `.github/workflows/release.yml` tests, builds and publishes to PyPI.

## Once, before the first release

PyPI has to know which workflow may publish. Sign in, open https://pypi.org/manage/account/publishing/, and add a pending publisher for GitHub:

| Field | Value |
| --- | --- |
| PyPI project name | `tekmor` |
| Owner | `rhoekstr` |
| Repository name | `tekmor` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

Then change the install line in `README.md` from the GitHub address to `pip install 'tekmor[embed]'`, before tagging: PyPI shows the README as it was at the tag.

## Each release

1. Set `__version__` in `src/tekmor/__init__.py`, and commit.
2. Push a tag with the same number:

```bash
git tag v0.1.0 && git push origin main v0.1.0
```

A version can never be uploaded twice, not even after it is deleted. A mistake needs a new number.
