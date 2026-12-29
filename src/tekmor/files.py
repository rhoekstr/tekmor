"""What Tekmor keeps on disk, and what it downloads once."""

from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import urllib.request
import uuid
from pathlib import Path

from tekmor.errors import TekmorError


def kept() -> Path:
    """The folder for everything that is downloaded."""
    return Path(os.environ.get("XDG_CACHE_HOME") or "~/.cache").expanduser() / "tekmor"


def download(address: str, path: Path, *, sha256: str | None = None) -> bytes:
    """What is in this file, which is downloaded when it is not there yet."""
    if path.exists():
        content = path.read_bytes()
        if sha256 is None or hashlib.sha256(content).hexdigest() == sha256:
            return content
    try:
        with urllib.request.urlopen(address, timeout=120) as reply:
            content = bytes(reply.read())
    except OSError as error:
        raise TekmorError(f"Could not download {address}: {error}") from error
    if sha256 is not None and hashlib.sha256(content).hexdigest() != sha256:
        raise TekmorError(f"What {address} sent is not the file it should be.")
    write(path, content)
    return content


def write(path: Path, content: bytes) -> None:
    """Write a file whole or not at all, so that nobody ever reads half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        with draft.open("xb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())  # On the disk before it takes the place of the old one.
        draft.replace(path)
    except BaseException:
        draft.unlink(missing_ok=True)
        raise


def database(path: Path | str, table: str) -> sqlite3.Connection:
    """A file with one table, made when it is not there. Several programs can use it at once."""
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        # This fails at once when another program is doing the same, and once is enough for a file.
        with contextlib.suppress(sqlite3.OperationalError):
            db.execute("PRAGMA journal_mode=WAL")
        db.execute(f"CREATE TABLE IF NOT EXISTS {table}")
    except (OSError, sqlite3.Error) as error:
        raise TekmorError(f"Nothing can be kept in {path}: {error}") from error
    return db
