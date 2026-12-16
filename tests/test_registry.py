"""Tests for assistant.tools.registry."""

from __future__ import annotations

from typing import Any

import pytest

from assistant.errors import (
    InvalidArgumentsError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.models import ToolSchema
from assistant.tools.registry import ToolRegistry


def _make_schema(name: str = "echo") -> ToolSchema:
    return ToolSchema(
        name=name,
        description="Echo a message.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "count": {"type": "integer"},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    )


def test_empty_registry() -> None:
    registry = ToolRegistry()
    assert registry.schemas() == []
    assert registry.names() == []


def test_register_and_order() -> None:
    registry = ToolRegistry()
    s1 = _make_schema("alpha")
    s2 = _make_schema("beta")
    registry.register(s1, lambda text: text)
    registry.register(s2, lambda text: text)

    assert registry.schemas() == [s1, s2]
    assert registry.names() == ["alpha", "beta"]


def test_valid_call_returns_text() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text, count=1: f"{text}:{count}")

    result = registry.execute("echo", {"text": "hello", "count": 2})
    assert result == "hello:2"


def test_duplicate_name_raises_value_error() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("dup"), lambda text: text)

    with pytest.raises(ValueError, match="duplicate"):
        registry.register(_make_schema("dup"), lambda text: text)


def test_invalid_schema_raises_value_error() -> None:
    registry = ToolRegistry()
    bad_schema = ToolSchema(
        name="bad",
        description="Bad schema.",
        parameters={"type": "object", "properties": {"x": {"type": "not-a-type"}}},
    )

    with pytest.raises(ValueError, match="invalid parameter schema"):
        registry.register(bad_schema, lambda: "ok")


def test_unknown_tool_raises_and_lists_available() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("search"), lambda text: text)
    registry.register(_make_schema("fetch"), lambda text: text)

    with pytest.raises(UnknownToolError) as exc_info:
        registry.execute("missing", {"text": "hi"})

    msg = str(exc_info.value)
    assert "missing" in msg
    assert "search" in msg
    assert "fetch" in msg


@pytest.mark.parametrize("bad_args", [["a"], "raw-json", None, 42])
def test_non_dict_arguments_raise_invalid_arguments(bad_args: object) -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(InvalidArgumentsError, match="JSON object"):
        registry.execute("echo", bad_args)


def test_missing_required_field_raises_invalid_arguments() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(InvalidArgumentsError) as exc_info:
        registry.execute("echo", {"count": 1})

    assert "'text' is a required property" in str(exc_info.value)


def test_wrong_type_raises_without_echoing_value() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(InvalidArgumentsError) as exc_info:
        registry.execute("echo", {"text": "ok", "count": "secret-bad-value"})

    msg = str(exc_info.value)
    assert "field 'count' must be of type integer" in msg
    assert "secret-bad-value" not in msg


def test_extra_field_raises_invalid_arguments() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(InvalidArgumentsError) as exc_info:
        registry.execute("echo", {"text": "ok", "extra": "secret-extra"})

    msg = str(exc_info.value)
    assert "extra" in msg
    assert "secret-extra" not in msg


def test_tool_exception_wrapped_without_secret_message() -> None:
    registry = ToolRegistry()

    def failing_tool(text: str) -> str:
        raise ValueError("secret-token")

    registry.register(_make_schema("fail"), failing_tool)

    with pytest.raises(ToolExecutionError) as exc_info:
        registry.execute("fail", {"text": "hi"})

    msg = str(exc_info.value)
    assert "ValueError" in msg
    assert "secret-token" not in msg
    assert isinstance(exc_info.value.__cause__, ValueError)


def test_tool_error_reraised_unchanged() -> None:
    registry = ToolRegistry()
    original = ToolExecutionError("boom")

    def failing_tool(text: str) -> str:
        raise original

    registry.register(_make_schema("fail"), failing_tool)

    with pytest.raises(ToolExecutionError) as exc_info:
        registry.execute("fail", {"text": "hi"})

    assert exc_info.value is original


def test_tool_returning_non_str_raises_tool_execution_error() -> None:
    registry = ToolRegistry()

    def returns_none(text: str) -> Any:
        return None

    registry.register(_make_schema("bad_ret"), returns_none)

    with pytest.raises(ToolExecutionError, match="non-text result"):
        registry.execute("bad_ret", {"text": "hi"})


def _constrained_schema() -> ToolSchema:
    return ToolSchema(
        name="constrained",
        description="Schema with value constraints.",
        parameters={
            "type": "object",
            "properties": {
                "mode": {"enum": ["fast", "slow"]},
                "name": {"type": "string", "minLength": 3},
                "n": {"type": "integer", "maximum": 5},
                "opts": {
                    "type": "object",
                    "properties": {"depth": {"type": "integer"}},
                },
            },
        },
    )


@pytest.mark.parametrize(
    ("arguments", "secret", "expected"),
    [
        ({"mode": "secret-mode"}, "secret-mode", "field 'mode' failed 'enum' validation"),
        ({"name": "zz"}, "zz", "field 'name' failed 'minLength' validation (expected: 3)"),
        ({"n": 987654}, "987654", "field 'n' failed 'maximum' validation (expected: 5)"),
        ({"opts": {"depth": "secret-depth"}}, "secret-depth", "field 'opts.depth' must be"),
    ],
)
def test_constraint_and_nested_errors_name_path_but_not_value(
    arguments: dict[str, Any], secret: str, expected: str
) -> None:
    called: list[dict[str, Any]] = []
    registry = ToolRegistry()
    registry.register(_constrained_schema(), lambda **kwargs: str(called.append(kwargs)))

    with pytest.raises(InvalidArgumentsError) as exc_info:
        registry.execute("constrained", arguments)

    msg = str(exc_info.value)
    assert expected in msg
    assert secret not in msg
    assert called == []  # the tool is never invoked on invalid arguments


def test_enum_error_shows_allowed_values_from_schema() -> None:
    registry = ToolRegistry()
    registry.register(_constrained_schema(), lambda **kwargs: "ok")

    with pytest.raises(InvalidArgumentsError, match=r"expected: \['fast', 'slow'\]"):
        registry.execute("constrained", {"mode": "other"})


def test_unknown_tool_is_checked_before_arguments() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(UnknownToolError):
        registry.execute("missing", "not-a-dict")


def test_unknown_tool_on_empty_registry_says_none_available() -> None:
    with pytest.raises(UnknownToolError, match=r"\(none\)"):
        ToolRegistry().execute("missing", {})


def test_empty_arguments_dict_hits_required_check() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    with pytest.raises(InvalidArgumentsError, match="'text' is a required property"):
        registry.execute("echo", {})


def test_unresolvable_ref_becomes_tool_execution_error() -> None:
    schema = ToolSchema(
        name="refy",
        description="Has a dangling $ref.",
        parameters={
            "type": "object",
            "properties": {"u": {"$ref": "https://example.invalid/x.json"}},
        },
    )
    registry = ToolRegistry()
    registry.register(schema, lambda **kwargs: "ok")

    with pytest.raises(ToolExecutionError, match="unusable parameter schema") as exc_info:
        registry.execute("refy", {"u": 1})

    assert exc_info.value.__cause__ is not None


def test_mutating_returned_schema_does_not_change_validation() -> None:
    registry = ToolRegistry()
    registry.register(_make_schema("echo"), lambda text: text)

    registry.schemas()[0].parameters["required"].clear()

    with pytest.raises(InvalidArgumentsError, match="'text' is a required property"):
        registry.execute("echo", {})
    assert registry.schemas()[0].parameters["required"] == ["text"]


def test_mutating_original_schema_after_register_does_not_change_validation() -> None:
    schema = _make_schema("echo")
    registry = ToolRegistry()
    registry.register(schema, lambda text: text)

    schema.parameters["required"].clear()

    with pytest.raises(InvalidArgumentsError, match="'text' is a required property"):
        registry.execute("echo", {})


def test_non_callable_function_raises_value_error() -> None:
    registry = ToolRegistry()

    with pytest.raises(ValueError, match="callable"):
        registry.register(_make_schema("echo"), None)  # type: ignore[arg-type]
    assert registry.names() == []
