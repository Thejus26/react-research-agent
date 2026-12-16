"""Tests for Agent tool dispatch loop (S3-T2)."""

from __future__ import annotations

import pytest

from assistant.agent import Agent
from assistant.config import MAX_ITERATIONS
from assistant.errors import MaxIterationsError, UnknownToolError
from assistant.models import LLMResponse, ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final_answer, request, tool_call, tool_calls


def _make_registry() -> tuple[ToolRegistry, list[tuple[str, dict[str, object]]]]:
    calls: list[tuple[str, dict[str, object]]] = []
    registry = ToolRegistry()

    def echo(text: str) -> str:
        calls.append(("echo", {"text": text}))
        return f"echo:{text}"

    def add(a: int, b: int) -> str:
        calls.append(("add", {"a": a, "b": b}))
        return str(a + b)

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
            name="add",
            description="Add two integers.",
            parameters={
                "type": "object",
                "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                "required": ["a", "b"],
                "additionalProperties": False,
            },
        ),
        add,
    )
    return registry, calls


def test_single_tool_call_and_final_answer() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM([tool_call("echo", {"text": "hi"}, call_id="c1"), final_answer("done")])
    agent = Agent(fake, registry)

    result = agent.run("say hi")

    assert result == "done"
    assert calls == [("echo", {"text": "hi"})]
    assert [m.role for m in agent.history] == ["user", "assistant", "tool", "assistant"]
    assert agent.history[1].tool_requests[0].id == "c1"
    assert agent.history[2].tool_result is not None
    assert agent.history[2].tool_result.tool_call_id == "c1"
    assert agent.history[2].tool_result.content == "echo:hi"
    assert_history_valid(agent.history)


def test_consecutive_tool_calls_pass_earlier_results_to_later_llm_calls() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            tool_call("echo", {"text": "one"}, call_id="c1"),
            tool_call("add", {"a": 2, "b": 3}, call_id="c2"),
            final_answer("sum is 5"),
        ]
    )
    agent = Agent(fake, registry)

    result = agent.run("run two")

    assert result == "sum is 5"
    assert calls == [("echo", {"text": "one"}), ("add", {"a": 2, "b": 3})]
    assert len(fake.calls) == 3
    assert len(fake.calls[1].messages) == 3
    assert fake.calls[1].messages[2].tool_result is not None
    assert fake.calls[1].messages[2].tool_result.content == "echo:one"
    assert len(fake.calls[2].messages) == 5
    assert fake.calls[2].messages[4].tool_result is not None
    assert fake.calls[2].messages[4].tool_result.content == "5"
    assert_history_valid(agent.history)


def test_multiple_tool_requests_in_one_turn_run_in_order() -> None:
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(
                request("echo", {"text": "first"}, call_id="c1"),
                request("add", {"a": 4, "b": 5}, call_id="c2"),
            ),
            final_answer("all done"),
        ]
    )
    agent = Agent(fake, registry)

    result = agent.run("both")

    assert result == "all done"
    assert calls == [("echo", {"text": "first"}), ("add", {"a": 4, "b": 5})]
    assert [m.role for m in agent.history] == ["user", "assistant", "tool", "tool", "assistant"]
    assert agent.history[2].tool_result is not None
    assert agent.history[2].tool_result.tool_call_id == "c1"
    assert agent.history[2].tool_result.content == "echo:first"
    assert agent.history[3].tool_result is not None
    assert agent.history[3].tool_result.tool_call_id == "c2"
    assert agent.history[3].tool_result.content == "9"
    assert_history_valid(agent.history)

    second_call_messages = fake.calls[1].messages
    assert [m.role for m in second_call_messages] == ["user", "assistant", "tool", "tool"]
    sent_ids = [m.tool_result.tool_call_id for m in second_call_messages if m.tool_result]
    assert sent_ids == ["c1", "c2"]


def test_tools_and_system_prompt_sent_on_every_llm_call() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM([tool_call("echo", {"text": "x"}, call_id="c1"), final_answer("ok")])
    agent = Agent(fake, registry, system_prompt="custom system")

    agent.run("go")

    assert len(fake.calls) == 2
    for call in fake.calls:
        assert call.tools == tuple(registry.schemas())
        assert call.system == "custom system"
    assert_history_valid(agent.history)


def test_assistant_text_beside_tool_request_is_stored() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM(
        [
            LLMResponse(
                text="Let me check that.",
                tool_requests=(request("echo", {"text": "x"}, call_id="c1"),),
            ),
            final_answer("ok"),
        ]
    )
    agent = Agent(fake, registry)

    agent.run("go")

    assert agent.history[1].content == "Let me check that."
    assert_history_valid(agent.history)


def test_max_iterations_raises_after_bounded_calls() -> None:
    registry, _ = _make_registry()
    fake = FakeLLM(
        [tool_call("echo", {"text": "loop"}, call_id=f"c{i}") for i in range(MAX_ITERATIONS)]
    )
    agent = Agent(fake, registry)

    with pytest.raises(MaxIterationsError, match=str(MAX_ITERATIONS)):
        agent.run("loop forever")

    assert len(fake.calls) == MAX_ITERATIONS
    assert_history_valid(agent.history)


def test_tool_error_propagates_and_leaves_partial_history() -> None:
    # S3-T2 behaviour: ToolError is not caught here. S3-T3 will catch it at the dispatch
    # boundary, return the text as the observation, and keep the history valid.
    registry, calls = _make_registry()
    fake = FakeLLM(
        [
            tool_calls(
                request("echo", {"text": "ok"}, call_id="c1"),
                request("missing", {}, call_id="c2"),
            ),
        ]
    )
    agent = Agent(fake, registry)

    with pytest.raises(UnknownToolError, match="missing"):
        agent.run("go")

    assert calls == [("echo", {"text": "ok"})]
    assert [m.role for m in agent.history] == ["user", "assistant", "tool"]
    assert len(fake.calls) == 1
