"""Tests for Agent loop guards: max_iterations, ToolError observations, atomic rollback."""

from __future__ import annotations

from typing import Any

import pytest

from assistant.agent import Agent
from assistant.errors import (
    APIError,
    ConfigError,
    EmptyReplyError,
    LLMTimeoutError,
    MaxIterationsError,
    RateLimitError,
)
from assistant.models import ToolRequest, ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final_answer, request, tool_calls

_TEXT_PARAMS = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


class _RaisingRegistry(ToolRegistry):
    """Registry whose execute() raises a chosen exception, to test what the agent lets through."""

    def __init__(self, exc: BaseException) -> None:
        super().__init__()
        self._exc = exc
        self.register(ToolSchema(name="echo", description="Echo.", parameters=_TEXT_PARAMS), str)

    def execute(self, name: str, arguments: Any) -> str:
        raise self._exc


def _make_registry() -> tuple[ToolRegistry, list[str]]:
    calls: list[str] = []
    registry = ToolRegistry()

    def echo(text: str) -> str:
        calls.append(text)
        return text

    def boom(text: str) -> str:
        calls.append(text)
        raise RuntimeError("boom")

    registry.register(
        ToolSchema(
            name="echo",
            description="Echo input text.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        ),
        echo,
    )
    registry.register(
        ToolSchema(
            name="boom",
            description="Always raises.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        ),
        boom,
    )
    return registry, calls


def test_tool_raises_becomes_error_observation_and_continues() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(request("boom", {"text": "x"}, call_id="c1")),
            final_answer("handled"),
        ]
    )
    agent = Agent(fake, registry)

    answer = agent.run("try boom")

    assert answer == "handled"
    assert calls == ["x"]  # the failed call is not retried by the agent
    assert len(fake.calls) == 2
    assert_history_valid(agent.history)
    result = agent.history[2].tool_result
    assert result is not None
    assert result.is_error is True
    assert result.tool_call_id == "c1"
    assert result.name == "boom"
    assert result.content == "Error: tool 'boom' failed: RuntimeError"


def test_unknown_tool_observation_names_tool_and_lists_available() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(request("nonexistent", {}, call_id="c1")),
            final_answer("sorry"),
        ]
    )
    agent = Agent(fake, registry)

    answer = agent.run("call missing")

    assert answer == "sorry"
    result = agent.history[2].tool_result
    assert result is not None
    assert result.is_error is True
    assert result.tool_call_id == "c1"
    assert result.name == "nonexistent"
    assert result.content == "Error: unknown tool 'nonexistent'. Available tools: echo, boom"


def test_malformed_and_schema_invalid_arguments_become_observations() -> None:
    registry, calls = _make_registry()
    malformed = ToolRequest(id="c1", name="echo", arguments="not-a-dict")
    missing_field = request("echo", {}, call_id="c2")
    fake = FakeLLM(
        [
            tool_calls(malformed, missing_field),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry)

    answer = agent.run("bad args")

    assert answer == "ok"
    assert_history_valid(agent.history)
    assert calls == []  # the tool never ran on bad arguments
    malformed_result = agent.history[2].tool_result
    missing_result = agent.history[3].tool_result
    assert malformed_result is not None and missing_result is not None
    assert malformed_result.is_error is True
    assert malformed_result.content == "Error: arguments for 'echo' must be a JSON object"
    assert missing_result.is_error is True
    assert missing_result.content.startswith("Error: invalid arguments for 'echo':")
    assert "'text' is a required property" in missing_result.content


def test_max_iterations_raises_after_exact_calls_and_appends_tools_before_raise() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(request("echo", {"text": "1"}, call_id="c1")),
            tool_calls(request("echo", {"text": "2"}, call_id="c2")),
            tool_calls(request("echo", {"text": "3"}, call_id="c3")),
            final_answer("never reached"),
        ]
    )
    agent = Agent(fake, registry, max_iterations=3)

    with pytest.raises(MaxIterationsError, match="after 3 iterations"):
        agent.run("loop")

    assert len(fake.calls) == 3
    assert calls == ["1", "2", "3"]
    # 3rd LLM call had 2 prior tool results; 3rd tool result was appended before raise,
    # then rolled back.
    assert len(fake.calls[2].messages) == 5
    assert agent.history == ()


def test_model_answers_on_last_allowed_iteration() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(request("echo", {"text": "1"}, call_id="c1")),
            tool_calls(request("echo", {"text": "2"}, call_id="c2")),
            final_answer("final"),
        ]
    )
    agent = Agent(fake, registry, max_iterations=3)

    assert agent.run("go") == "final"
    assert len(fake.calls) == 3
    assert_history_valid(agent.history)


def test_max_iterations_one_runs_tools_then_raises_with_one_model_call() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM([tool_calls(request("echo", {"text": "1"}, call_id="c1")), final_answer("no")])
    agent = Agent(fake, registry, max_iterations=1)

    with pytest.raises(MaxIterationsError, match="after 1 iterations"):
        agent.run("go")

    assert len(fake.calls) == 1
    assert calls == ["1"]  # the requested tool still ran before the raise
    assert agent.history == ()


_LLM_ERRORS: list[Exception] = [
    APIError("api fail"),
    RateLimitError("rate limit"),
    LLMTimeoutError("timed out"),
    ConfigError("bad config"),
]


@pytest.mark.parametrize("exc", _LLM_ERRORS)
def test_llm_errors_propagate_unchanged_and_preserve_prior_history(exc: Exception) -> None:
    fake = FakeLLM([final_answer("first"), exc])
    agent = Agent(fake)

    assert agent.run("q1") == "first"
    prior = agent.history

    with pytest.raises(type(exc)) as excinfo:
        agent.run("q2")

    assert excinfo.value is exc
    assert agent.history == prior
    assert_history_valid(agent.history)


@pytest.mark.parametrize("exc", _LLM_ERRORS)
def test_llm_error_after_a_tool_turn_rolls_back_the_partial_turn(exc: Exception) -> None:
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            final_answer("first"),
            tool_calls(request("echo", {"text": "1"}, call_id="c1")),
            exc,
        ]
    )
    agent = Agent(fake, registry)

    assert agent.run("q1") == "first"
    prior = agent.history

    with pytest.raises(type(exc)) as excinfo:
        agent.run("q2")

    assert excinfo.value is exc
    assert calls == ["1"]  # the tool ran, but its turn is rolled back with the failed run
    assert agent.history == prior
    assert_history_valid(agent.history)


@pytest.mark.parametrize("exc", [RuntimeError("bug"), ConfigError("bad config")])
def test_only_tool_error_is_converted_other_exceptions_propagate(exc: Exception) -> None:
    fake = FakeLLM(
        [final_answer("first"), tool_calls(request("echo", {"text": "x"}, call_id="c1"))]
    )
    agent = Agent(fake, _RaisingRegistry(exc))

    assert agent.run("q1") == "first"
    prior = agent.history

    with pytest.raises(type(exc)) as excinfo:
        agent.run("q2")

    assert excinfo.value is exc
    assert agent.history == prior
    assert_history_valid(agent.history)


def test_keyboard_interrupt_rolls_back_history() -> None:
    registry = ToolRegistry()

    def interrupt(text: str) -> str:
        raise KeyboardInterrupt

    registry.register(
        ToolSchema(name="intr", description="Interrupts.", parameters=_TEXT_PARAMS), interrupt
    )
    fake = FakeLLM(
        [final_answer("first"), tool_calls(request("intr", {"text": "x"}, call_id="c1"))]
    )
    agent = Agent(fake, registry)

    assert agent.run("q1") == "first"
    prior = agent.history

    with pytest.raises(KeyboardInterrupt):
        agent.run("q2")

    assert agent.history == prior
    assert_history_valid(agent.history)


def test_after_max_iterations_history_is_valid_and_agent_can_continue() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM(
        [
            final_answer("first"),
            tool_calls(request("echo", {"text": "1"}, call_id="c1")),
            tool_calls(request("echo", {"text": "2"}, call_id="c2")),
            final_answer("recovered"),
        ]
    )
    agent = Agent(fake, registry, max_iterations=2)

    assert agent.run("q1") == "first"
    with pytest.raises(MaxIterationsError):
        agent.run("q2")

    assert_history_valid(agent.history)
    assert len(agent.history) == 2

    assert agent.run("q3") == "recovered"
    assert_history_valid(agent.history)
    assert len(agent.history) == 4


@pytest.mark.parametrize("bad_limit", [0, -1])
def test_invalid_max_iterations_raises_value_error(bad_limit: int) -> None:
    with pytest.raises(ValueError, match="max_iterations"):
        Agent(FakeLLM([]), max_iterations=bad_limit)


def test_empty_reply_error_propagates_and_history_is_rolled_back() -> None:
    agent = Agent(FakeLLM([EmptyReplyError("empty")]), ToolRegistry())
    with pytest.raises(EmptyReplyError):
        agent.run("question")
    assert agent.history == ()
    assert agent.trace == ()
