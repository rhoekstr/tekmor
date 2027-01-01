"""No package goes out with duplicate or stray files in it."""

import io
import runpy
import tarfile
from pathlib import Path

import pytest

CHECK = runpy.run_path(str(Path(__file__).parent.parent / "tools" / "check_package.py"))
GOOD = {
    "README.md": b"Tekmor",
    "src/index.js": b"export",
    "src/wasm.js": b"core",
    "src/menu.js": b"menu",
}


def packed(folder: Path, files: dict[str, bytes]) -> str:
    path = folder / "tekmor-1.0.0.tgz"
    with tarfile.open(path, "w:gz") as archive:
        for name, content in files.items():
            one = tarfile.TarInfo(f"package/{name}")
            one.size = len(content)
            archive.addfile(one, io.BytesIO(content))
    return str(path)


def test_a_clean_package_passes(tmp_path, capsys):
    assert CHECK["main"]([packed(tmp_path, GOOD)]) == 0
    assert "4 files, no problems" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "content", "said"),
    [
        ("src/index 2.js", b"an older version", "src/index 2.js is named like a copy"),
        ("src 2/menu.js", b"an older version", "src 2/menu.js is named like a copy"),
        ("src/errors.js", b"menu", "src/menu.js and src/errors.js are the same"),
        ("src/notes.js", b"mine", "src/notes.js is not in git"),
    ],
)
def test_copies_and_strays_are_refused(name, content, said, tmp_path, capsys):
    assert CHECK["main"]([packed(tmp_path, GOOD | {name: content})]) == 1
    assert said in capsys.readouterr().out


def test_it_wants_a_package():
    assert CHECK["main"]([]) == 2
