"""Tests for the assistant exception hierarchy."""

import ast
from pathlib import Path

import pytest

from assistant.errors import (
    APIError,
    AssistantError,
    ConfigError,
    InvalidArgumentsError,
    LLMError,
    LLMTimeoutError,
    MaxIterationsError,
    RateLimitError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)


@pytest.mark.parametrize(
    ("cls", "parent"),
    [
        (ToolError, AssistantError),
        (UnknownToolError, ToolError),
        (InvalidArgumentsError, ToolError),
        (ToolExecutionError, ToolError),
        (LLMError, AssistantError),
        (APIError, LLMError),
        (RateLimitError, LLMError),
        (LLMTimeoutError, LLMError),
        (MaxIterationsError, AssistantError),
        (ConfigError, AssistantError),
    ],
)
def test_hierarchy(cls: type[Exception], parent: type[Exception]) -> None:
    """Each error class subclasses its expected parent and AssistantError."""
    assert issubclass(cls, parent)
    assert issubclass(cls, AssistantError)


def test_tool_and_llm_errors_are_disjoint() -> None:
    """ToolError subclasses are not LLMError, and vice versa."""
    for tool_cls in (ToolError, UnknownToolError, InvalidArgumentsError, ToolExecutionError):
        assert not issubclass(tool_cls, LLMError)

    for llm_cls in (LLMError, APIError, RateLimitError, LLMTimeoutError):
        assert not issubclass(llm_cls, ToolError)


def test_exception_chaining_preserves_cause() -> None:
    """Raising with 'from' preserves __cause__."""
    original = ValueError("bad value")
    with pytest.raises(ToolExecutionError) as exc_info:
        try:
            raise original
        except ValueError as err:
            raise ToolExecutionError("x") from err

    assert exc_info.value.__cause__ is original


def test_api_error_status_code() -> None:
    """APIError stores status_code and defaults it to None."""
    assert APIError("x", status_code=503).status_code == 503
    assert APIError("x").status_code is None


def test_max_iterations_error_trace() -> None:
    """MaxIterationsError stores trace as a tuple and defaults to ()."""
    err = MaxIterationsError("x", trace=["a", "b"])
    assert err.trace == ("a", "b")
    assert isinstance(err.trace, tuple)
    assert MaxIterationsError("x").trace == ()


def test_errors_module_has_no_assistant_imports() -> None:
    """errors.py must not import anything from the assistant package."""
    errors_path = Path(__file__).resolve().parent.parent / "src" / "assistant" / "errors.py"
    tree = ast.parse(errors_path.read_text(encoding="utf-8"))

    def is_package(name: str) -> bool:
        return name == "assistant" or name.startswith("assistant.")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not is_package(alias.name), f"Unexpected import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"Unexpected relative import: from {'.' * node.level}"
            assert not is_package(node.module or ""), f"Unexpected import from: {node.module}"
