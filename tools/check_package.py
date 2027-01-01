"""Refuses a package that holds duplicate or stray files: ``python tools/check_package.py FILE...``.

It reads finished packages for npm (.tgz) and Python (.whl, .tar.gz), since a folder can look clean while
a package is not. Run it on the very file that will be published.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tarfile
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path, PurePosixPath

HERE = Path(__file__).parent.parent
COPY = re.compile(
    r" \d+(\.|$)| copy\b|\(\d+\)|~$|\.(orig|rej|bak)$|^\.DS_Store$|^\._", re.IGNORECASE
)
"""Names that Finder, a cloud drive or an editor gives to a copy, such as "index 2.js"."""
BUILT = re.compile(
    r"(src/)?(tekmor|tekmor-search|wasm|search-wasm)\.(wasm|js)"  # js/build.js makes these
    r"|tekmor/_core[^/]*\.(so|pyd)|tekmor-[^/]+\.dist-info/.+|tekmor\.libs/.+|PKG-INFO"  # and maturin these
)
FOLDERS = ("", "js/", "src/")
"""Where the files of a package are kept in the repository."""


def contents(package: Path) -> dict[str, bytes]:
    """Each file of a package, without the folder that npm and Python put around everything."""
    if package.suffix == ".whl":
        with zipfile.ZipFile(package) as wheel:
            return {one.filename: wheel.read(one) for one in wheel.infolist() if not one.is_dir()}
    with tarfile.open(package) as archive:
        files = {one.name: archive.extractfile(one) for one in archive if not one.isdir()}
        return {
            name.partition("/")[2]: file.read() if file else b"" for name, file in files.items()
        }


def problems(files: dict[str, bytes], tracked: set[str]) -> list[str]:
    """What is wrong with these files, one line each."""
    found = [
        f"{name} is named like a copy"
        for name in files
        if any(COPY.search(part) for part in PurePosixPath(name).parts)
    ]
    found += [
        f"{name} is not in git, and no build makes it"
        for name in files
        if not BUILT.fullmatch(name) and not any(folder + name in tracked for folder in FOLDERS)
    ]
    same: dict[str, list[str]] = defaultdict(list)
    for name, content in files.items():
        if content.strip():  # empty files, such as py.typed, are alike by nature
            same[sha256(content).hexdigest()].append(name)
    return found + [
        f"{' and '.join(names)} are the same" for names in same.values() if len(names) > 1
    ]


def main(packages: Sequence[str]) -> int:
    if not packages:
        print("Name the packages to check.")
        return 2
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=HERE, capture_output=True, check=True)
    tracked = set(listed.stdout.decode().split("\0"))
    wrong = 0
    for package in map(Path, packages):
        files = contents(package)
        found = problems(files, tracked)
        wrong += len(found)
        print(f"{package.name}: {len(files)} files, {len(found) or 'no'} problems")
        print("".join(f"  {one}\n" for one in found), end="")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
