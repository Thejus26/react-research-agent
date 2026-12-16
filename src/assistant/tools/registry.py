"""Tool registry for schema validation and safe tool execution."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from jsonschema import Draft202012Validator, SchemaError, ValidationError

from assistant.errors import (
    InvalidArgumentsError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.models import ToolSchema

ToolFunction = Callable[..., str]


# Keywords whose schema value (never the model's value) helps the model correct itself.
_SHOW_LIMIT = frozenset(
    {
        "enum",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
    }
)


def _format_validation_error(err: ValidationError) -> str:
    """Format a jsonschema ValidationError without echoing argument values."""
    path = ".".join(str(part) for part in err.path)

    if err.validator in ("required", "additionalProperties"):
        # These messages carry property names, not values.
        prefix = f"{path}: " if path else ""
        return f"{prefix}{err.message}"
    if err.validator == "type":
        if path:
            return f"field '{path}' must be of type {err.validator_value}"
        return f"must be of type {err.validator_value}"

    subject = f"field '{path}' " if path else ""
    detail = f"{subject}failed '{err.validator}' validation"
    if err.validator in _SHOW_LIMIT:
        detail += f" (expected: {err.validator_value!r})"
    return detail


class ToolRegistry:
    """Registry mapping tool names to schemas, validators, and callables."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[ToolSchema, ToolFunction, Draft202012Validator]] = {}

    def register(self, schema: ToolSchema, function: ToolFunction) -> None:
        """Register a tool schema and its callable, validating the JSON schema."""
        if not callable(function):
            raise ValueError(f"tool '{schema.name}' function must be callable")
        try:
            Draft202012Validator.check_schema(schema.parameters)
        except SchemaError as exc:
            msg = f"invalid parameter schema for '{schema.name}': {exc.message}"
            raise ValueError(msg) from exc
        if schema.name in self._entries:
            raise ValueError(f"duplicate tool name: {schema.name}")
        # Private copy: later edits to the caller's dict must not bypass check_schema.
        stored = ToolSchema(schema.name, schema.description, copy.deepcopy(schema.parameters))
        validator = Draft202012Validator(stored.parameters)
        self._entries[schema.name] = (stored, function, validator)

    def schemas(self) -> list[ToolSchema]:
        """Return copies of the registered tool schemas in registration order."""
        return [
            ToolSchema(s.name, s.description, copy.deepcopy(s.parameters))
            for s, _, _ in self._entries.values()
        ]

    def names(self) -> list[str]:
        """Return registered tool names in registration order."""
        return list(self._entries.keys())

    def execute(self, name: str, arguments: Any) -> str:
        """Validate arguments and execute the named tool, wrapping failures in ToolError."""
        if name not in self._entries:
            available = ", ".join(self._entries.keys()) or "(none)"
            raise UnknownToolError(f"unknown tool '{name}'. Available tools: {available}")

        if not isinstance(arguments, dict):
            raise InvalidArgumentsError(f"arguments for '{name}' must be a JSON object")

        _, function, validator = self._entries[name]
        try:
            errors = sorted(
                validator.iter_errors(arguments), key=lambda e: [str(p) for p in e.path]
            )
        except Exception as exc:  # e.g. an unresolvable $ref in the registered schema
            msg = f"tool '{name}' has an unusable parameter schema: {type(exc).__name__}"
            raise ToolExecutionError(msg) from exc
        if errors:
            detail = _format_validation_error(errors[0])
            raise InvalidArgumentsError(f"invalid arguments for '{name}': {detail}")

        try:
            result = function(**arguments)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolExecutionError(f"tool '{name}' failed: {type(exc).__name__}") from exc

        if not isinstance(result, str):
            raise ToolExecutionError(f"tool '{name}' returned a non-text result")

        return result
