"""Tests for Agent reasoning trace recording and error-survival behavior."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from assistant.agent import Agent, truncate_observation
from assistant.errors import LLMError, MaxIterationsError, ToolExecutionError
from assistant.models import LLMResponse, ToolResult, ToolSchema, TraceStep
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final_answer, request, tool_calls

_TEXT_PARAMS = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


def _registry() -> ToolRegistry:
    """Registry with `echo` (returns "echo:<text>") and `fail` (raises ToolExecutionError).

    `fail` raises a ToolError subclass on purpose: the registry replaces any other exception
    with a short fixed message, which would drop the text the tests want to look at.
    """
    registry = ToolRegistry()

    def fail(text: str) -> str:
        raise ToolExecutionError(text)

    registry.register(
        ToolSchema(name="echo", description="Echo back the input text.", parameters=_TEXT_PARAMS),
        lambda text: f"echo:{text}",
    )
    registry.register(
        ToolSchema(name="fail", description="Always fails.", parameters=_TEXT_PARAMS), fail
    )
    return registry


class _InterruptingRegistry(ToolRegistry):
    """Registry whose Nth execute() call raises KeyboardInterrupt (a BaseException)."""

    def __init__(self, interrupt_on_call: int) -> None:
        super().__init__()
        self._interrupt_on_call = interrupt_on_call
        self._calls = 0
        self.register(
            ToolSchema(name="echo", description="Echo.", parameters=_TEXT_PARAMS),
            lambda text: f"echo:{text}",
        )

    def execute(self, name: str, arguments: Any) -> str:
        self._calls += 1
        if self._calls == self._interrupt_on_call:
            raise KeyboardInterrupt
        return super().execute(name, arguments)


def _history_tool_results(agent: Agent) -> list[ToolResult]:
    results = []
    for message in agent.history:
        if message.role == "tool":
            assert message.tool_result is not None
            results.append(message.tool_result)
    return results


def test_direct_answer_records_single_final_step() -> None:
    agent = Agent(FakeLLM([final_answer("42")]))

    reply = agent.run("What is the answer?")

    assert reply == "42"
    assert len(agent.trace) == 1
    step = agent.trace[0]
    assert step.index == 1
    assert step.is_final
    assert step.final_answer == "42"
    assert step.thought == ""
    assert step.actions == ()
    assert step.observations == ()


def test_single_tool_call_then_answer_records_two_steps() -> None:
    req = request("echo", {"text": "hi"}, call_id="c1")
    llm = FakeLLM([LLMResponse(text="Let me check.", tool_requests=(req,)), final_answer("Done")])
    agent = Agent(llm, _registry())

    reply = agent.run("Say hi")

    assert reply == "Done"
    assert_history_valid(agent.history)
    assert len(agent.trace) == 2

    step1 = agent.trace[0]
    assert step1.index == 1
    assert not step1.is_final
    assert step1.thought == "Let me check."
    assert step1.actions == (req,)
    assert step1.observations == (ToolResult("c1", "echo", "echo:hi", False),)

    step2 = agent.trace[1]
    assert step2.index == 2
    assert step2.is_final
    assert step2.final_answer == "Done"
    assert step2.thought == ""
    assert step2.actions == ()


def test_two_requests_in_one_turn_recorded_in_order() -> None:
    req1 = request("echo", {"text": "one"}, call_id="c1")
    req2 = request("echo", {"text": "two"}, call_id="c2")
    llm = FakeLLM([tool_calls(req1, req2, thought="Running both."), final_answer("Both done")])
    agent = Agent(llm, _registry())

    agent.run("Run two")

    assert_history_valid(agent.history)
    assert len(agent.trace) == 2
    step1 = agent.trace[0]
    assert step1.thought == "Running both."
    assert step1.actions == (req1, req2)
    assert step1.observations == (
        ToolResult("c1", "echo", "echo:one", False),
        ToolResult("c2", "echo", "echo:two", False),
    )


def test_unknown_tool_recorded_as_full_error_observation() -> None:
    req = request("missing_tool", {}, call_id="c1")
    llm = FakeLLM([tool_calls(req, thought="Trying."), final_answer("Recovered")])
    agent = Agent(llm, _registry())

    agent.run("Try missing")

    expected = ToolResult(
        "c1",
        "missing_tool",
        "Error: unknown tool 'missing_tool'. Available tools: echo, fail",
        True,
    )
    assert agent.trace[0].observations == (expected,)
    assert _history_tool_results(agent) == [expected]


def test_registered_tool_raising_tool_error_recorded_as_error_observation() -> None:
    req = request("fail", {"text": "bad"}, call_id="c1")
    llm = FakeLLM([tool_calls(req), final_answer("Recovered")])
    agent = Agent(llm, _registry())

    agent.run("Make it fail")

    expected = ToolResult("c1", "fail", "Error: bad", True)
    assert agent.trace[0].observations == (expected,)
    assert _history_tool_results(agent) == [expected]


def test_mixed_ok_and_error_in_one_turn_keep_per_observation_flags() -> None:
    ok = request("echo", {"text": "fine"}, call_id="c1")
    bad = request("fail", {"text": "nope"}, call_id="c2")
    llm = FakeLLM([tool_calls(ok, bad), final_answer("Mixed")])
    agent = Agent(llm, _registry())

    agent.run("Mixed turn")

    assert_history_valid(agent.history)
    assert agent.trace[0].observations == (
        ToolResult("c1", "echo", "echo:fine", False),
        ToolResult("c2", "fail", "Error: nope", True),
    )


def test_truncated_observation_matches_history_tool_message() -> None:
    req = request("echo", {"text": "a" * 100}, call_id="c1")
    llm = FakeLLM([tool_calls(req), final_answer("Ok")])
    agent = Agent(llm, _registry(), max_observation_chars=20)

    agent.run("Long echo")

    full = "echo:" + "a" * 100
    expected_content = truncate_observation(full, 20)
    assert expected_content != full
    obs = agent.trace[0].observations[0]
    assert obs == ToolResult("c1", "echo", expected_content, False)
    (history_result,) = _history_tool_results(agent)
    assert obs is history_result  # the trace holds the very object the model saw


def test_truncated_error_observation_keeps_is_error() -> None:
    req = request("fail", {"text": "x" * 100}, call_id="c1")
    llm = FakeLLM([tool_calls(req), final_answer("Ok")])
    agent = Agent(llm, _registry(), max_observation_chars=20)

    agent.run("Long failure")

    full_error = "Error: " + "x" * 100
    expected_content = truncate_observation(full_error, 20)
    assert expected_content != full_error
    obs = agent.trace[0].observations[0]
    assert obs == ToolResult("c1", "fail", expected_content, True)
    (history_result,) = _history_tool_results(agent)
    assert obs is history_result


def test_max_iterations_error_carries_trace_matching_agent_trace() -> None:
    req1 = request("echo", {"text": "1"}, call_id="c1")
    req2 = request("echo", {"text": "2"}, call_id="c2")
    llm = FakeLLM([tool_calls(req1), tool_calls(req2)])
    agent = Agent(llm, _registry(), max_iterations=2)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Loop forever")

    error_trace = exc_info.value.trace
    assert isinstance(error_trace, tuple)
    assert error_trace == agent.trace
    assert len(error_trace) == 2
    assert all(not step.is_final for step in error_trace)
    assert [step.index for step in error_trace] == [1, 2]
    assert [step.observations[0].content for step in error_trace] == ["echo:1", "echo:2"]
    assert agent.history == ()  # history rolled back, trace kept

    # The exception owns an immutable snapshot: later changes to the agent do not touch it.
    agent.reset()
    assert agent.trace == ()
    assert len(exc_info.value.trace) == 2


def test_max_iterations_one_records_the_single_tool_step() -> None:
    req = request("echo", {"text": "only"}, call_id="c1")
    agent = Agent(FakeLLM([tool_calls(req)]), _registry(), max_iterations=1)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("One shot")

    assert len(exc_info.value.trace) == 1
    assert exc_info.value.trace[0].observations == (ToolResult("c1", "echo", "echo:only", False),)
    assert exc_info.value.trace == agent.trace


def test_reset_clears_trace_and_second_run_starts_at_index_one() -> None:
    llm = FakeLLM([final_answer("first"), final_answer("second")])
    agent = Agent(llm)

    agent.run("One")
    assert len(agent.trace) == 1

    agent.reset()
    assert agent.trace == ()

    agent.run("Two")
    assert len(agent.trace) == 1
    assert agent.trace[0].index == 1
    assert agent.trace[0].final_answer == "second"


def test_second_run_without_reset_starts_a_fresh_trace() -> None:
    req = request("echo", {"text": "hi"}, call_id="c1")
    llm = FakeLLM([tool_calls(req), final_answer("a"), final_answer("b")])
    agent = Agent(llm, _registry())

    agent.run("First")
    first_trace = agent.trace
    assert [step.index for step in first_trace] == [1, 2]

    agent.run("Second")

    assert [step.index for step in agent.trace] == [1]
    assert agent.trace[0].final_answer == "b"
    assert agent.trace[0].observations == ()
    assert len(first_trace) == 2  # the earlier snapshot is unchanged


def test_trace_and_steps_are_read_only() -> None:
    req = request("echo", {"text": "hi"}, call_id="c1")
    agent = Agent(
        FakeLLM([tool_calls(req), final_answer("ok"), final_answer("again")]), _registry()
    )
    agent.run("Hi")

    snapshot = agent.trace
    assert isinstance(snapshot, tuple)
    step: TraceStep = snapshot[0]
    with pytest.raises(FrozenInstanceError):
        step.thought = "mutated"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        step.observations[0].content = "mutated"  # type: ignore[misc]

    agent.run("Again")
    assert [s.index for s in snapshot] == [1, 2]  # a held snapshot does not change
    assert [s.index for s in agent.trace] == [1]


def test_llm_error_on_second_call_keeps_completed_step_while_history_rolls_back() -> None:
    req = request("echo", {"text": "hi"}, call_id="c1")
    llm = FakeLLM([LLMResponse(text="Step 1", tool_requests=(req,)), LLMError("boom")])
    agent = Agent(llm, _registry())

    with pytest.raises(LLMError, match="boom"):
        agent.run("Fail on second")

    assert agent.history == ()
    assert len(agent.trace) == 1
    step = agent.trace[0]
    assert step.index == 1
    assert step.thought == "Step 1"
    assert step.actions == (req,)
    assert step.observations == (ToolResult("c1", "echo", "echo:hi", False),)
    assert not any(s.is_final for s in agent.trace)


def test_early_failure_in_second_run_clears_the_previous_trace() -> None:
    llm = FakeLLM([final_answer("first"), LLMError("boom")])
    agent = Agent(llm)
    agent.run("One")
    history_after_first = agent.history
    assert len(agent.trace) == 1

    with pytest.raises(LLMError, match="boom"):
        agent.run("Two")

    assert agent.trace == ()
    assert agent.history == history_after_first


@pytest.mark.parametrize(
    ("interrupt_on_call", "expected_steps"),
    [
        (2, 0),  # second request of the first iteration: no step may exist
        (4, 1),  # second request of the second iteration: only step 1 is complete
    ],
)
def test_failure_inside_an_iteration_never_leaves_a_half_built_step(
    interrupt_on_call: int, expected_steps: int
) -> None:
    r1 = request("echo", {"text": "1"}, call_id="c1")
    r2 = request("echo", {"text": "2"}, call_id="c2")
    r3 = request("echo", {"text": "3"}, call_id="c3")
    r4 = request("echo", {"text": "4"}, call_id="c4")
    llm = FakeLLM([tool_calls(r1, r2), tool_calls(r3, r4), final_answer("never")])
    agent = Agent(llm, _InterruptingRegistry(interrupt_on_call))

    with pytest.raises(KeyboardInterrupt):
        agent.run("Interrupted")

    assert agent.history == ()
    assert len(agent.trace) == expected_steps
    for step in agent.trace:
        assert len(step.actions) == len(step.observations) == 2
        assert not step.is_final


@pytest.mark.parametrize("empty_input", ["", "   "])
def test_empty_input_raises_value_error_and_leaves_previous_trace_intact(
    empty_input: str,
) -> None:
    llm = FakeLLM([final_answer("first")])
    agent = Agent(llm)
    agent.run("Valid")
    previous_trace = agent.trace
    previous_history = agent.history
    calls_before = len(llm.calls)

    with pytest.raises(ValueError, match="empty"):
        agent.run(empty_input)

    assert agent.trace == previous_trace
    assert agent.history == previous_history
    assert len(llm.calls) == calls_before  # the model was not called
