"""Tool registry for schema validation and safe tool execution."""

from __future__ import annotations

import copy
import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, SchemaError, ValidationError

from assistant.errors import (
    InvalidArgumentsError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.logtext import clean, safe_log
from assistant.models import ToolSchema

ToolFunction = Callable[..., str]

logger = logging.getLogger(__name__)

_MAX_KEY_LEN = 20
_MAX_NAME_LEN = 64
_MAX_URL_LEN = 60
_MAX_REASON_LEN = 120


def _summarize_url(value: str) -> str | None:
    """Return scheme://host[:port]/path for an http(s) URL, or None if value is not one."""
    parts = urlsplit(value.strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    # userinfo, query string and fragment are dropped: they can carry credentials or tokens
    return clean(f"{parts.scheme.lower()}://{host}{port}{parts.path}", _MAX_URL_LEN)


def _summarize_value(value: Any) -> str:
    """Describe one argument value by shape; only http(s) URLs show content (host and path)."""
    if isinstance(value, str):
        try:
            url = _summarize_url(value)
        except ValueError:
            url = None
        return url if url is not None else f"<str len={len(value)}>"
    if value is None or isinstance(value, bool | int | float):
        return clean(repr(value), 20)
    if isinstance(value, list | tuple | dict | set | frozenset):
        return f"<{type(value).__name__} len={len(value)}>"
    return f"<{type(value).__name__}>"


def _summarize_arguments(arguments: Any, max_len: int = 80) -> str:
    """Return a bounded, secret-safe summary of tool arguments for logging.

    Strings are logged as their length, except http(s) URLs, which keep scheme, host, port
    and path. Nested values show only their type and size. This function never raises.
    """
    if not isinstance(arguments, dict):
        return "<non-object>"
    try:
        parts: list[str] = []
        total = 0
        for key, value in arguments.items():
            label = clean(key, _MAX_KEY_LEN) if isinstance(key, str) else type(key).__name__
            part = f"{label}={_summarize_value(value)}"
            parts.append(part)
            total += len(part) + 2
            if total > max_len:  # enough to fill the cap; skip the rest of a huge dict
                break
        summary = ", ".join(parts)
    except Exception:  # a hostile mapping must not break the loop; report it, never raise
        return "<unprintable>"
    return clean(summary, max_len)


def _log_tool_call(
    name: str,
    arguments: Any,
    started: float,
    *,
    result_chars: int,
    error: str | None,
    reason: str | None = None,
) -> None:
    """Write the tool_call line (INFO on success, WARNING on failure) without ever raising."""
    level = logging.INFO if error is None else logging.WARNING
    if not logger.isEnabledFor(level):
        return
    duration_ms = (time.perf_counter() - started) * 1000
    try:
        args = _summarize_arguments(arguments)
    except Exception:  # defensive: _summarize_arguments already guards itself
        args = "<unprintable>"
    safe_name = clean(name, _MAX_NAME_LEN) if isinstance(name, str) else "<non-text>"
    if error is None:
        safe_log(
            logger,
            level,
            "tool_call name=%s args=%s duration_ms=%.0f ok=True result_chars=%d",
            safe_name,
            args,
            duration_ms,
            result_chars,
        )
    else:
        safe_log(
            logger,
            level,
            "tool_call name=%s args=%s duration_ms=%.0f ok=False result_chars=0 error=%s reason=%s",
            safe_name,
            args,
            duration_ms,
            error,
            clean(reason, _MAX_REASON_LEN) if reason else "none",
        )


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
        """Validate arguments and execute the named tool, wrapping failures in ToolError.

        Every call writes one tool_call log line. duration_ms covers validation and the tool.
        """
        started = time.perf_counter()
        try:
            result = self._invoke(name, arguments)
        except Exception as exc:
            # ToolError messages are built by this project and never echo argument values, so
            # the text is safe to log; it is what tells a 403 from a timeout in the log.
            reason = str(exc) if isinstance(exc, ToolError) else None
            _log_tool_call(
                name,
                arguments,
                started,
                result_chars=0,
                error=type(exc).__name__,
                reason=reason,
            )
            raise
        _log_tool_call(name, arguments, started, result_chars=len(result), error=None)
        return result

    def _invoke(self, name: str, arguments: Any) -> str:
        """Validate arguments and run the named tool (no logging)."""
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
