"""What happens when a model refuses, rambles or cannot be reached."""

import json
import threading
import time

import pytest

from tekmor.asking import Turns, ask, in_batches
from tekmor.errors import GarbledReplyError, ModelError, RefusalError

SHAPE = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": {"type": "integer"}}},
}


@pytest.mark.parametrize("reply", ["", "Sure!", "[]", "{}", '{"rows": 3}', '{"rows": [true]}'])
def test_replies_of_the_wrong_shape_are_named(reply):
    with pytest.raises(GarbledReplyError):
        ask(lambda *_: reply, "s", "p", SHAPE)


def test_a_good_reply_is_returned():
    assert ask(lambda *_: json.dumps({"rows": [1, 2]}), "s", "p", SHAPE) == {"rows": [1, 2]}


def test_only_the_things_a_model_objects_to_are_left_out():
    def answer(batch):
        if 13 in batch:
            raise RefusalError("no")
        return {n: n * 2 for n in batch}

    answers = in_batches(range(50), 20, answer)
    assert set(range(50)) - set(answers) == {13}


def test_a_model_that_cannot_be_reached_stops_the_work():
    def answer(batch):
        raise ModelError("offline")

    with pytest.raises(ModelError):
        in_batches(range(5), 2, answer)


def test_nothing_to_ask_asks_nothing():
    assert in_batches([], 5, lambda batch: pytest.fail("asked")) == {}


def test_a_model_never_gets_more_questions_at_once_than_it_may():
    lock, now, most = threading.Lock(), 0, 0
    three = threading.Barrier(3, timeout=10)

    def complete(system, prompt, shape):
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
        three.wait()  # Nobody goes on until three are here, so a slow machine changes nothing.
        time.sleep(0.005)  # Long enough for one too many to be seen.
        with lock:
            now -= 1
        return "{}"

    asked = Turns(3).taken(complete)
    in_batches(range(12), 1, lambda batch: {batch[0]: asked("", "", {})})
    assert most == 3


def test_a_model_without_workers_is_an_error_and_not_an_endless_wait():
    with pytest.raises(ValueError, match="worker"):
        Turns(0)
