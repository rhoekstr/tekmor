"""The spending cap. Money that could be spent is counted before anything is sent."""

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from tekmor.errors import ContextFullError, ModelError
from tekmor_bench.models import ClaudeModel
from tekmor_bench.spend import DOLLAR, PROJECT_LEDGER, Price, SpendCapError, SpendGuard


def test_there_is_one_ledger_whatever_folder_a_command_starts_in():
    assert Path(__file__).resolve().parents[1] / "spend.sqlite" == PROJECT_LEDGER


def client(calls, output_tokens=10, stop="end_turn"):
    def create(**request):
        calls.append(request)
        usage = SimpleNamespace(input_tokens=20, output_tokens=output_tokens)
        return SimpleNamespace(
            usage=usage, stop_reason=stop, content=[SimpleNamespace(type="text", text="ok")]
        )

    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_a_call_is_settled_at_what_it_really_cost(tmp_path):
    guard = SpendGuard(tmp_path / "s.sqlite", 1)
    assert ClaudeModel(guard, client=client([])).complete("s", "u") == "ok"
    assert guard.spent_dollars() == pytest.approx((20 * 0.10 + 10 * 0.50) / 1e6)


def test_nothing_is_sent_once_the_cap_could_be_passed(tmp_path):
    calls = []
    model = ClaudeModel(SpendGuard(tmp_path / "s.sqlite", 0.001), client=client(calls))
    with pytest.raises(SpendCapError):
        model.complete("s", "u")
    assert calls == []


def test_a_call_that_dies_stays_counted(tmp_path):
    guard = SpendGuard(tmp_path / "s.sqlite", 1)

    def fail(**_):
        raise ConnectionError

    broken = SimpleNamespace(messages=SimpleNamespace(create=fail))
    with pytest.raises(ModelError):
        ClaudeModel(guard, client=broken).complete("s", "u")
    assert guard.spent_dollars() > 0


def test_a_request_the_api_turned_away_costs_nothing(tmp_path):
    guard = SpendGuard(tmp_path / "s.sqlite", 1)

    class TooManyRequestsError(Exception):
        status_code = 429

    def fail(**_):
        raise TooManyRequestsError

    busy = SimpleNamespace(messages=SimpleNamespace(create=fail))
    with pytest.raises(ModelError):
        ClaudeModel(guard, client=busy).complete("s", "u")
    assert guard.spent_dollars() == 0


def test_many_callers_at_once_cannot_pass_the_cap(tmp_path):
    path = tmp_path / "s.sqlite"
    SpendGuard(path, 1)
    allowed = []

    def spend():
        guard = SpendGuard(path, 1)
        for _ in range(10):
            try:
                guard.reserve("m", DOLLAR // 10)
                allowed.append(1)
            except SpendCapError:
                pass

    threads = [threading.Thread(target=spend) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(allowed) == 10
    assert SpendGuard(path, 1).spent_dollars() == 1


def test_models_without_a_price_and_very_long_prompts_are_refused(tmp_path):
    guard = SpendGuard(tmp_path / "s.sqlite", 1)
    with pytest.raises(ValueError, match="no price"):
        ClaudeModel(guard, "claude-opus-5-6", client=client([]))
    with pytest.raises(ContextFullError):
        ClaudeModel(guard, client=client([])).complete("s", "x" * 100_000)


def test_costs_are_exact():
    assert Price(0.1, 0.5).cost(1_000_000, 2_000_000) == 1.1 * DOLLAR
