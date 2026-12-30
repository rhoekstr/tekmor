"""What is downloaded is kept when it can be, and is never half a file. No network is used."""

import http.client
import io
import urllib.request

import pytest

import tekmor
from tekmor import lab
from tekmor.files import download
from tekmor.lab import samples


class Reply(io.BytesIO):
    pass


def test_a_file_is_downloaded_once(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: asked.append(a) or Reply(b"model")
    )
    path = tmp_path / "deep" / "file"
    assert [download("https://x.test/f", path) for _ in range(2)] == [b"model"] * 2
    assert len(asked) == 1


def test_a_place_that_cannot_be_written_is_no_reason_to_go_without(tmp_path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Reply(b"model"))
    (tmp_path / "file").write_text("in the way")
    assert download("https://x.test/f", tmp_path / "file" / "under") == b"model"
    with pytest.raises(tekmor.TekmorError, match="nothing can be kept"):
        samples.fetch("google/taxonomy.en-US.txt", tmp_path / "file")


def test_a_download_that_breaks_off_is_told_plainly(tmp_path, monkeypatch):
    class Broken(Reply):
        def read(self, *_):
            raise http.client.IncompleteRead(b"half", 100)

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Broken())
    with pytest.raises(tekmor.TekmorError, match="Could not download"):
        download("https://x.test/f", tmp_path / "file")
    assert not (tmp_path / "file").exists()


def test_a_csv_file_keeps_a_line_break_inside_a_text(tmp_path):
    path = tmp_path / "things.csv"
    path.write_bytes('\ufeffid,text,maker\r\na,"two\u2028lines\r\nand more",Ames\r\n'.encode())
    (item,) = lab.read_items(path)
    assert (item.text, dict(item.fields)) == ("two\u2028lines\nand more", {"maker": "Ames"})
