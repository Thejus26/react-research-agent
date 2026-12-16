"""Tests for assistant.models."""

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from assistant.models import (
    LLMResponse,
    Message,
    Role,
    ToolRequest,
    ToolResult,
    ToolSchema,
    TraceStep,
)


def test_message_constructors_and_tuple_conversion() -> None:
    req = ToolRequest(id="call_1", name="search", arguments={"q": "python"})
    res = ToolResult(tool_call_id="call_1", name="search", content="ok")

    u = Message.user("hi")
    assert u.role == "user"
    assert u.content == "hi"
    assert u.tool_requests == ()
    assert u.tool_result is None

    a = Message.assistant("x", [req])
    assert a.role == "assistant"
    assert a.content == "x"
    assert isinstance(a.tool_requests, tuple)
    assert a.tool_requests == (req,)
    assert a.tool_result is None
    assert Message.assistant("x").tool_requests == ()

    t = Message.tool(res)
    assert t.role == "tool"
    assert t.content == "ok"
    assert t.tool_result == res
    assert t.tool_requests == ()


def test_message_equality_and_immutability() -> None:
    m1 = Message.user("hello")
    m2 = Message.user("hello")
    assert m1 == m2

    with pytest.raises(FrozenInstanceError):
        m1.content = "changed"  # type: ignore[misc]


_RES = ToolResult(tool_call_id="1", name="s", content="x")
_REQ = ToolRequest(id="1", name="s", arguments={})


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"role": cast(Role, "system"), "content": "bad"}, "Invalid role"),
        ({"role": "tool", "content": "missing result"}, "must have a tool_result"),
        ({"role": "user", "content": "hi", "tool_result": _RES}, "cannot have a tool_result"),
        (
            {"role": "assistant", "content": "hi", "tool_result": _RES},
            "cannot have a tool_result",
        ),
        ({"role": "user", "content": "hi", "tool_requests": (_REQ,)}, "may have tool_requests"),
        (
            {"role": "tool", "tool_result": _RES, "tool_requests": (_REQ,)},
            "may have tool_requests",
        ),
    ],
)
def test_message_validation_errors(kwargs: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        Message(**kwargs)


@pytest.mark.parametrize(
    ("call_id", "name"),
    [
        ("", "search"),
        ("call_1", ""),
        (123, "search"),
        (None, "search"),
        ("call_1", ["x"]),
        ("call_1", None),
    ],
)
def test_tool_request_validation(call_id: Any, name: Any) -> None:
    with pytest.raises(ValueError, match="non-empty string"):
        ToolRequest(id=call_id, name=name, arguments={})


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"type": "string"},
        "not-a-dict",
        None,
        [{"type": "object"}],
    ],
)
def test_tool_schema_validation(parameters: Any) -> None:
    with pytest.raises(ValueError, match="type.*object"):
        ToolSchema(name="search", description="Search web", parameters=parameters)


def test_tool_schema_accepts_object_schema() -> None:
    schema = ToolSchema(
        name="search", description="Search web", parameters={"type": "object", "properties": {}}
    )
    assert schema.parameters["type"] == "object"


def test_llm_response_has_tool_requests() -> None:
    empty = LLMResponse(text="done")
    assert empty.has_tool_requests is False

    req = ToolRequest(id="1", name="search", arguments={})
    with_req = LLMResponse(tool_requests=(req,))
    assert with_req.has_tool_requests is True


def test_direct_construction_coerces_sequences_to_tuples() -> None:
    req = ToolRequest(id="1", name="search", arguments={})
    res = ToolResult(tool_call_id="1", name="search", content="ok")
    msg = Message(role="assistant", tool_requests=cast(Any, [req]))
    resp = LLMResponse(tool_requests=cast(Any, [req]))
    step = TraceStep(index=1, actions=cast(Any, [req]), observations=cast(Any, [res]))
    assert msg.tool_requests == (req,)
    assert resp.tool_requests == (req,)
    assert step.actions == (req,)
    assert step.observations == (res,)
    assert isinstance(msg.tool_requests, tuple)
    assert isinstance(resp.tool_requests, tuple)
    assert isinstance(step.actions, tuple)
    assert isinstance(step.observations, tuple)


@pytest.mark.parametrize("index", [0, -1, "1", True, 1.0])
def test_trace_step_rejects_bad_index(index: Any) -> None:
    with pytest.raises(ValueError, match="index"):
        TraceStep(index=index)


def test_trace_step_validation_and_is_final() -> None:
    req = ToolRequest(id="1", name="search", arguments={})
    with pytest.raises(ValueError, match="cannot have actions"):
        TraceStep(index=1, actions=(req,), final_answer="done")

    step = TraceStep(index=1, thought="thinking", actions=(req,))
    assert step.is_final is False

    final = TraceStep(index=2, final_answer="answer")
    assert final.is_final is True
