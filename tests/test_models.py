"""The model adapters, against a small local server."""

import json
import sqlite3
import threading
import time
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
            code, body = replies.pop(0)
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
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


def test_a_gateway_that_cannot_reach_its_model_is_not_a_refusal(server):
    server.replies += [(502, "upstream: connection refused")] * 3
    with pytest.raises(tekmor.ModelError) as caught:
        tekmor.ServerModel(server.url, "small").complete("s", "u")
    assert not isinstance(caught.value, tekmor.RefusalError)


def test_no_server_is_named_plainly(monkeypatch):
    monkeypatch.setattr(models.time, "sleep", lambda _: None)
    with pytest.raises(tekmor.ModelError, match="Is it running"):
        tekmor.ServerModel("http://127.0.0.1:9", "small", seconds=1).complete("s", "u")


@pytest.mark.parametrize(
    ("reason", "error"),
    [
        ("refusal", tekmor.RefusalError),
        ("max_tokens", tekmor.TooLongError),
        ("schema_enforcement_failed", tekmor.ModelError),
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


def test_the_embedder_forgets_the_oldest_first():
    asked = []

    def encode(texts):
        asked.extend(texts)
        return np.ones((len(texts), 2), dtype=np.float32)

    small = tekmor.RememberingEmbedder("toy", encode, remember=2)
    assert small.vectors(["a", "b", "c", "a"]).shape == (4, 2)
    small.vectors(["c"])
    small.vectors(["a"])
    assert asked == ["a", "b", "c", "a"]


def test_vectors_kept_in_a_file_are_not_made_again(tmp_path):
    asked = []

    def encode(texts):
        asked.extend(texts)
        return np.array([[len(text), 1.0] for text in texts], dtype=np.float32)

    file = tmp_path / "vectors.sqlite"
    first = tekmor.RememberingEmbedder("toy", encode, file=file).vectors(["a", "bbb"])
    again = tekmor.RememberingEmbedder("toy", encode, file=file).vectors(["bbb", "a", "cc"])
    assert asked == ["a", "bbb", "cc"]
    assert np.array_equal(first, again[[1, 0]])
    # Another model's vectors are its own.
    tekmor.RememberingEmbedder("other", encode, file=file).vectors(["a"])
    assert asked[-1] == "a"


def test_a_failed_write_does_not_break_the_file_of_vectors(tmp_path):
    def encode(texts):
        return np.ones((len(texts), 2), dtype=np.float32)

    kept = tekmor.RememberingEmbedder("toy", encode, file=tmp_path / "v.sqlite")
    db = sqlite3.connect(tmp_path / "v.sqlite", isolation_level=None)
    db.execute(
        "CREATE TRIGGER full BEFORE INSERT ON vectors BEGIN SELECT RAISE(ABORT, 'full'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="full"):
        kept.vectors(["one"])
    db.execute("DROP TRIGGER full")
    assert len(kept.vectors(["two"])) == 1
