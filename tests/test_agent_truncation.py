"""Tests for observation truncation in Agent and truncate_observation."""

from __future__ import annotations

import logging

import pytest

from assistant.agent import Agent, truncate_observation
from assistant.errors import APIError, ToolExecutionError
from assistant.models import ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final_answer, request, tool_calls

_EMPTY_PARAMS = {"type": "object", "properties": {}, "additionalProperties": False}


def _make_registry(payload: str) -> ToolRegistry:
    """Register `big` (returns payload) and `fail` (raises a ToolError carrying payload).

    `fail` raises ToolExecutionError directly: the registry re-raises ToolError unchanged, but
    would replace any other exception with a short fixed message that drops the payload.
    """
    registry = ToolRegistry()

    def big_tool() -> str:
        return payload

    def fail_tool() -> str:
        raise ToolExecutionError(payload)

    registry.register(
        ToolSchema(name="big", description="Return a payload.", parameters=_EMPTY_PARAMS),
        big_tool,
    )
    registry.register(
        ToolSchema(
            name="fail", description="Raise an error with payload.", parameters=_EMPTY_PARAMS
        ),
        fail_tool,
    )
    return registry


def _truncation_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r for r in caplog.records if r.levelno == logging.WARNING and r.name == "assistant.agent"
    ]


def test_truncate_observation_under_and_at_limit_unchanged() -> None:
    assert truncate_observation("abc", 5) == "abc"
    assert truncate_observation("abcde", 5) == "abcde"


def test_truncate_observation_one_char_over_appends_marker() -> None:
    result = truncate_observation("abcdef", 5)
    assert result == "abcde... [truncated, 1 more characters]"


def test_truncate_observation_strips_whitespace_at_cut_point() -> None:
    # "abc  " is kept, rstrip leaves "abc"; the count still reports the 4 chars past the limit.
    assert truncate_observation("abc   def", 5) == "abc... [truncated, 4 more characters]"


def test_truncate_observation_length_is_bounded_by_limit_plus_marker() -> None:
    text = "x" * 1000
    limit = 100
    result = truncate_observation(text, limit)
    marker = f"... [truncated, {len(text) - limit} more characters]"
    assert result == "x" * limit + marker
    assert len(result) <= limit + len(marker)


def test_large_tool_result_is_truncated_in_history() -> None:
    tail = "UNIQUE_TAIL_MARKER"
    payload = ("A" * 50) + tail
    registry = _make_registry(payload)
    fake = FakeLLM(
        [
            tool_calls(request("big", {}, call_id="c1")),
            final_answer("done"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=20)

    assert agent.run("go") == "done"
    assert_history_valid(agent.history)
    tr = agent.history[2].tool_result
    assert tr is not None
    assert tr.content == "A" * 20 + f"... [truncated, {len(payload) - 20} more characters]"
    assert tail not in tr.content
    assert tr.is_error is False


def test_oversized_error_message_is_truncated_and_stays_error() -> None:
    payload = "X" * 100 + "ERROR_TAIL"
    limit = 25
    registry = _make_registry(payload)
    fake = FakeLLM(
        [
            tool_calls(request("fail", {}, call_id="c1")),
            final_answer("handled"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=limit)

    assert agent.run("go") == "handled"
    assert_history_valid(agent.history)
    tr = agent.history[2].tool_result
    assert tr is not None
    full_error = "Error: " + payload
    assert len(full_error) > limit  # the observation really was oversized
    expected = (
        full_error[:limit].rstrip() + f"... [truncated, {len(full_error) - limit} more characters]"
    )
    assert tr.content == expected
    assert tr.content.startswith("Error:")
    assert "ERROR_TAIL" not in tr.content
    assert tr.is_error is True


def test_result_exactly_at_limit_is_unchanged_and_not_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    limit = 20
    payload = "B" * limit
    registry = _make_registry(payload)
    fake = FakeLLM(
        [
            tool_calls(request("big", {}, call_id="c1")),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=limit)

    with caplog.at_level(logging.WARNING, logger="assistant.agent"):
        assert agent.run("go") == "ok"

    tr = agent.history[2].tool_result
    assert tr is not None
    assert tr.content == payload
    assert tr.is_error is False
    assert _truncation_warnings(caplog) == []


def test_truncation_logs_warning_without_content(caplog: pytest.LogCaptureFixture) -> None:
    # The first 10 characters (the kept slice) are distinctive, so a log that leaks the slice
    # or the full text is caught.
    secret_payload = "LEAKYSLICE" + ("Z" * 40)
    registry = _make_registry(secret_payload)
    fake = FakeLLM(
        [
            tool_calls(request("big", {}, call_id="c1")),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=10)

    with caplog.at_level(logging.WARNING, logger="assistant.agent"):
        agent.run("go")

    warnings = _truncation_warnings(caplog)
    assert len(warnings) == 1
    msg = warnings[0].getMessage()
    assert (
        msg == f"observation_truncated name=big original_chars={len(secret_payload)} kept_chars=10"
    )
    assert "LEAKY" not in msg
    assert "LEAKY" not in str(warnings[0].args)
    assert "LEAKY" not in caplog.text


def test_no_warning_when_result_is_under_limit(caplog: pytest.LogCaptureFixture) -> None:
    registry = _make_registry("short")
    fake = FakeLLM(
        [
            tool_calls(request("big", {}, call_id="c1")),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=20)

    with caplog.at_level(logging.WARNING, logger="assistant.agent"):
        agent.run("go")

    assert _truncation_warnings(caplog) == []


def test_two_oversized_results_in_one_turn_log_one_warning_each(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = "Q" * 60
    registry = _make_registry(payload)
    fake = FakeLLM(
        [
            tool_calls(request("big", {}, call_id="c1"), request("fail", {}, call_id="c2")),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=20)

    with caplog.at_level(logging.WARNING, logger="assistant.agent"):
        agent.run("go")

    assert_history_valid(agent.history)
    messages = [w.getMessage() for w in _truncation_warnings(caplog)]
    assert len(messages) == 2
    assert "name=big" in messages[0]
    assert "name=fail" in messages[1]
    # The error observation is "Error: " + payload, so its original length is 7 chars longer.
    assert f"original_chars={len(payload)} " in messages[0]
    assert f"original_chars={len(payload) + len('Error: ')} " in messages[1]


def test_truncated_result_followed_by_llm_error_rolls_history_back() -> None:
    registry = _make_registry("C" * 60)
    fake = FakeLLM(
        [
            final_answer("first"),
            tool_calls(request("big", {}, call_id="c1")),
            APIError("boom"),
        ]
    )
    agent = Agent(fake, registry, max_observation_chars=20)
    assert agent.run("one") == "first"
    before = agent.history

    with pytest.raises(APIError):
        agent.run("two")

    assert agent.history == before
    assert_history_valid(agent.history)


@pytest.mark.parametrize("bad_limit", [0, -5])
def test_invalid_max_observation_chars_raises_value_error(bad_limit: int) -> None:
    with pytest.raises(ValueError, match="max_observation_chars"):
        Agent(FakeLLM([]), max_observation_chars=bad_limit)
    with pytest.raises(ValueError, match="max_chars"):
        truncate_observation("x", bad_limit)
