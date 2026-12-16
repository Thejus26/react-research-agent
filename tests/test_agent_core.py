"""Tests for assistant.agent (Agent core skeleton)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from assistant.agent import DEFAULT_SYSTEM_PROMPT, Agent
from assistant.models import LLMResponse, Message, ToolSchema
from tests.fakes import FakeLLM, final_answer, tool_call


class SpyLLM:
    """Records the raw `messages` and `tools` arguments exactly as the agent passed them.

    FakeLLM copies both into tuples before recording, so it cannot tell whether the agent passed
    a copy or its live list. This spy keeps the original objects.
    """

    def __init__(self, replies: Sequence[LLMResponse]) -> None:
        self._replies = iter(replies)
        self.raw_messages: list[Any] = []
        self.raw_tools: list[Any] = []

    def send(
        self,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSchema] = (),
        system: str = "",
    ) -> LLMResponse:
        self.raw_messages.append(messages)
        self.raw_tools.append(tools)
        return next(self._replies)


def test_direct_answer_returns_text_and_records_single_call() -> None:
    fake = FakeLLM([final_answer("Hello there!")])
    agent = Agent(fake)

    result = agent.run("hi")

    assert result == "Hello there!"
    assert len(fake.calls) == 1


def test_history_after_one_run() -> None:
    fake = FakeLLM([final_answer("Hello!")])
    agent = Agent(fake)

    agent.run("hi")

    assert agent.history == (Message.user("hi"), Message.assistant("Hello!"))


def test_second_run_sends_full_earlier_history() -> None:
    fake = FakeLLM([final_answer("First reply"), final_answer("Second reply")])
    agent = Agent(fake)

    agent.run("one")
    agent.run("two")

    assert fake.calls[1].messages == (
        Message.user("one"),
        Message.assistant("First reply"),
        Message.user("two"),
    )


def test_system_prompt_default_and_custom() -> None:
    fake_default = FakeLLM([final_answer("ok")])
    Agent(fake_default).run("hi")
    assert fake_default.calls[0].system == DEFAULT_SYSTEM_PROMPT

    fake_custom = FakeLLM([final_answer("ok")])
    Agent(fake_custom, system_prompt="Custom prompt").run("hi")
    assert fake_custom.calls[0].system == "Custom prompt"


def test_tools_passed_to_llm_is_empty() -> None:
    spy = SpyLLM([final_answer("ok")])
    Agent(spy).run("hi")
    assert len(spy.raw_tools[0]) == 0


def test_reset_empties_history() -> None:
    fake = FakeLLM([final_answer("ok")])
    agent = Agent(fake)
    agent.run("hi")
    assert len(agent.history) == 2

    agent.reset()

    assert agent.history == ()


def test_history_is_a_tuple_snapshot_that_cannot_change_agent_state() -> None:
    fake = FakeLLM([final_answer("one"), final_answer("two")])
    agent = Agent(fake)
    agent.run("hi")

    snap = agent.history
    assert isinstance(snap, tuple)
    assert not hasattr(snap, "append")
    assert snap == (Message.user("hi"), Message.assistant("one"))

    list(snap).append(Message.user("injected"))  # a copy: must not reach the agent
    assert agent.history == snap

    agent.run("again")  # the agent grows, but the snapshot taken earlier does not
    assert snap == (Message.user("hi"), Message.assistant("one"))
    assert len(agent.history) == 4


@pytest.mark.parametrize("bad_input", ["", "   ", "\n\t"])
def test_empty_or_whitespace_input_raises_value_error(bad_input: str) -> None:
    fake = FakeLLM([final_answer("fine")])
    agent = Agent(fake)
    agent.run("hello")
    before = agent.history

    with pytest.raises(ValueError, match="must not be empty"):
        agent.run(bad_input)

    assert agent.history == before
    assert len(fake.calls) == 1  # the bad input never reached the LLM


def test_empty_input_on_fresh_agent_leaves_history_empty() -> None:
    fake = FakeLLM([])
    agent = Agent(fake)

    with pytest.raises(ValueError):
        agent.run("   ")

    assert agent.history == ()
    assert fake.calls == []


def test_tool_requests_raise_not_implemented_and_append_nothing_more() -> None:
    fake = FakeLLM([tool_call("search", {"q": "x"}, call_id="c1")])
    agent = Agent(fake)

    with pytest.raises(NotImplementedError, match="Tool dispatch is added in S3-T2"):
        agent.run("search x")

    assert agent.history == (Message.user("search x"),)


def test_llm_error_propagates_and_user_message_stays_in_history() -> None:
    # S3-T3 (agent-loop-guards) adds a rollback and will intentionally change this assertion.
    fake = FakeLLM([RuntimeError("boom")])
    agent = Agent(fake)

    with pytest.raises(RuntimeError, match="boom"):
        agent.run("hi")

    assert agent.history == (Message.user("hi"),)


def test_messages_passed_to_llm_are_a_tuple_snapshot_not_the_live_list() -> None:
    spy = SpyLLM([final_answer("r1"), final_answer("r2")])
    agent = Agent(spy)

    agent.run("q1")
    first = spy.raw_messages[0]
    assert isinstance(first, tuple)
    assert first == (Message.user("q1"),)

    agent.run("q2")  # appends to the agent's history: the earlier snapshot must not change
    assert first == (Message.user("q1"),)
    assert isinstance(spy.raw_messages[1], tuple)
    assert spy.raw_messages[1] == (
        Message.user("q1"),
        Message.assistant("r1"),
        Message.user("q2"),
    )
