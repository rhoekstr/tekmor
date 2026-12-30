"""The model adapters, against a small local server."""

import json
import sqlite3
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import numpy as np
import pytest

import tekmor
from tekmor import models

SHAPE = {"type": "object", "properties": {}}


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(models.time, "sleep", lambda _: None)
    replies, seen = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            seen.append((dict(self.headers), json.loads(self.rfile.read(length))))
            code, body, *headers = replies.pop(0)
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    web = HTTPServer(("127.0.0.1", 0), Handler)
    # Checks often whether to stop, or each test would wait half a second for it.
    threading.Thread(target=web.serve_forever, args=(0.01,), daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{web.server_port}/v1", replies=replies, seen=seen)
    web.shutdown()
    web.server_close()


def says(text, **more):
    return {"choices": [{"message": {"content": text, **more.pop("message", {})}, **more}]}


def test_a_reply_comes_back_and_the_schema_is_sent(server):
    server.replies.append((200, says('```json\n{"a": 1}\n```', finish_reason="stop")))
    model = tekmor.ServerModel(server.url, "small", key="k")
    assert json.loads(model.complete("s", "u", SHAPE)) == {"a": 1}
    headers, body = server.seen[0]
    assert headers["Authorization"] == "Bearer k"
    assert body["response_format"]["json_schema"]["schema"] == SHAPE
    assert body["messages"][1]["content"] == "u"


@pytest.mark.parametrize(
    ("code", "body", "error"),
    [
        (200, says("", finish_reason="length"), tekmor.TooLongError),
        (200, says("", finish_reason="content_filter"), tekmor.RefusalError),
        (200, says(None, message={"refusal": "no"}), tekmor.RefusalError),
        (200, {"unexpected": True}, tekmor.ModelError),
        (200, {"choices": [{"message": None}]}, tekmor.ModelError),
        (200, {"choices": [{"message": "hello"}]}, tekmor.ModelError),
        (200, b'{"choices": [{"message": {"content": "\xff\xfe"}}]}', tekmor.ModelError),
        (200, b"not json", tekmor.ModelError),
        (400, "context window exceeded", tekmor.ContextFullError),
        (500, "guardrail tripped", tekmor.RefusalError),
        (401, "bad key", tekmor.ModelError),
    ],
)
def test_each_problem_has_its_own_name_and_is_not_retried(server, code, body, error):
    server.replies.append((code, body))
    with pytest.raises(error) as caught:
        tekmor.ServerModel(server.url, "small").complete("s", "u")
    assert type(caught.value) is error
    assert len(server.seen) == 1


def test_a_busy_server_is_asked_again(server):
    server.replies += [(503, "busy"), (429, "slow down"), (200, says("done"))]
    assert tekmor.ServerModel(server.url, "small").complete("s", "u") == "done"


@pytest.mark.parametrize(
    ("value", "pause"), [("7", 7), ("999999", 60), ("soon", 1), ("nan", 1), ("-5", 1)]
)
def test_a_busy_server_says_when_to_come_back(server, monkeypatch, value, pause):
    paused = []
    monkeypatch.setattr(models.time, "sleep", paused.append)
    server.replies += [(429, "slow down", ("Retry-After", value)), (200, says("done"))]
    assert tekmor.ServerModel(server.url, "small").complete("s", "u") == "done"
    assert paused == [pause]


def test_a_slow_server_is_not_called_absent(monkeypatch):
    monkeypatch.setattr(models.time, "sleep", lambda _: None)

    def late(*_, **__):
        raise TimeoutError("timed out")

    monkeypatch.setattr(models.urllib.request, "urlopen", late)
    with pytest.raises(tekmor.ModelError, match=r"within 3 seconds.*workers"):
        tekmor.ServerModel("http://127.0.0.1:9", "small", seconds=3).complete("s", "u")


@pytest.mark.parametrize(
    "said",
    [
        "upstream: connection refused",
        "connect ECONNREFUSED 127.0.0.1:11434",
        "the target machine actively refused it",
    ],
)
def test_a_gateway_that_cannot_reach_its_model_is_not_a_refusal(server, said):
    server.replies += [(502, said)] * 3
    with pytest.raises(tekmor.ModelError) as caught:
        tekmor.ServerModel(server.url, "small").complete("s", "u")
    assert not isinstance(caught.value, tekmor.RefusalError)


def test_a_server_that_nobody_can_reach_in_time_may_be_down(monkeypatch):
    monkeypatch.setattr(models.time, "sleep", lambda _: None)

    def unreachable(*_, **__):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(models.urllib.request, "urlopen", unreachable)
    with pytest.raises(tekmor.ModelError, match="Is it running"):
        tekmor.ServerModel("http://127.0.0.1:9", "small").complete("s", "u")


def test_no_server_is_named_plainly(monkeypatch):
    monkeypatch.setattr(models.time, "sleep", lambda _: None)
    with pytest.raises(tekmor.ModelError, match="Is it running"):
        tekmor.ServerModel("http://127.0.0.1:9", "small", seconds=1).complete("s", "u")


@pytest.mark.parametrize(
    ("reason", "error"),
    [
        ("refusal", tekmor.RefusalError),
        ("max_tokens", tekmor.TooLongError),
        ("schema_enforcement_failed", tekmor.GarbledReplyError),
    ],
)
def test_claude_stops_are_named(reason, error):
    reply = SimpleNamespace(stop_reason=reason, content=[])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: reply))
    with pytest.raises(error):
        tekmor.ClaudeModel(client=client).complete("s", "u")


def test_replies_and_refusals_are_kept_but_failures_are_not(tmp_path):
    asked = []

    class Moody:
        name = "moody"

        def complete(self, system, user, schema=None):
            asked.append(user)
            if user == "no":
                raise tekmor.RefusalError("no")
            if user == "down" and asked.count("down") == 1:
                raise tekmor.ModelError("down")
            return f"re: {user}"

    for _ in range(2):
        model = tekmor.CachedModel(Moody(), tmp_path / "replies.sqlite")
        assert model.complete("s", "hi") == "re: hi"
        with pytest.raises(tekmor.RefusalError):
            model.complete("s", "no")
    with pytest.raises(tekmor.ModelError):
        model.complete("s", "down")
    assert model.complete("s", "down") == "re: down"
    assert asked == ["hi", "no", "down", "down"]


def test_a_reply_that_is_of_no_use_is_not_kept(tmp_path):
    replies = ["", "hi", '{"a": ', '{"a": 1}']
    inner = SimpleNamespace(name="m", complete=lambda *_: replies.pop(0))
    model = tekmor.CachedModel(inner, tmp_path / "replies.sqlite")
    assert [model.complete("s", "u") for _ in range(3)] == ["", "hi", "hi"]
    assert [model.complete("s", "u", SHAPE) for _ in range(3)] == ['{"a": ', '{"a": 1}', '{"a": 1}']


def test_a_reply_that_cannot_be_kept_is_used_all_the_same(tmp_path):
    inner = SimpleNamespace(name="m", complete=lambda *_: "paid for")
    model = tekmor.CachedModel(inner, tmp_path / "replies.sqlite")
    full(tmp_path / "replies.sqlite", "replies")
    assert model.complete("s", "u") == "paid for"


def test_the_same_question_asked_twice_at_once_is_paid_once(tmp_path):
    asked, both_here = [], threading.Barrier(2)

    class Slow:
        name = "slow"

        def complete(self, system, user, schema=None):
            asked.append(user)
            time.sleep(0.05)
            return "yes"

    model = tekmor.CachedModel(Slow(), tmp_path / "replies.sqlite")

    def ask(_):
        both_here.wait()
        return model.complete("s", "hi")

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(ask, range(2))) == ["yes", "yes"]
    assert asked == ["hi"]


def full(path, table):
    """Make this file refuse new rows, as a full disk would."""
    db = sqlite3.connect(path, isolation_level=None)
    db.execute(
        f"CREATE TRIGGER full BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT, 'full'); END"
    )
    return db


def test_vectors_kept_in_a_file_are_not_made_again(tmp_path):
    asked = []

    def encode(texts):
        asked.extend(texts)
        return np.array([[len(text), 1.0] for text in texts], dtype=np.float32)

    file = tmp_path / "vectors.sqlite"
    first = tekmor.OwnEmbedder("toy", encode, file=file).vectors(["a", "bbb"])
    again = tekmor.OwnEmbedder("toy", encode, file=file).vectors(["bbb", "a", "cc"])
    assert asked == ["a", "bbb", "cc"]
    assert [list(row) for row in first] == [list(again[1]), list(again[0])]
    # Another model's vectors are its own.
    tekmor.OwnEmbedder("other", encode, file=file).vectors(["a"])
    assert asked[-1] == "a"


def test_a_failed_write_does_not_break_the_file_of_vectors(tmp_path):
    def encode(texts):
        return np.ones((len(texts), 2), dtype=np.float32)

    kept = tekmor.OwnEmbedder("toy", encode, file=tmp_path / "v.sqlite")
    db = full(tmp_path / "v.sqlite", "vectors")
    assert len(kept.vectors(["one"])) == 1
    db.execute("DROP TRIGGER full")
    assert len(kept.vectors(["two"])) == 1
