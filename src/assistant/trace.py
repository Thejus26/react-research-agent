"""Render and save ReAct agent execution traces.

Text output is for reading. URL arguments lose their query string, fragment and userinfo, and
free text (thought, observation, answer) has its continuation lines indented, so page text cannot
fake a ``Step`` or ``Final Answer`` line. JSON output is for archiving: it keeps the stored
arguments and observations exactly as recorded (including any URL query strings).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from assistant.models import ToolRequest, ToolResult, TraceStep

logger = logging.getLogger(__name__)

_MAX_ARG_VALUE_CHARS = 80
_MAX_NESTING = 8
_INVALID_URL = "<invalid-url>"
_INDENT = "    "
_HTTP_PREFIXES = ("http://", "https://")
_LINE_BREAKS = "\x85  "


def _flat(text: str) -> str:
    """Replace control characters and line separators with spaces (names and keys)."""
    return "".join(" " if ord(ch) < 32 or ch == "\x7f" or ch in _LINE_BREAKS else ch for ch in text)


def _indent(text: str) -> str:
    """Indent every continuation line so untrusted text cannot start a line of its own."""
    return f"\n{_INDENT}".join(text.splitlines())


def _sanitize_url(text: str) -> str | None:
    """Return an http(s) URL without query, fragment or userinfo; None if text is not one.

    A value that looks like an http(s) URL but cannot be parsed is replaced by a placeholder, so
    the raw text (which may hold credentials) is never echoed.
    """
    candidate = text.strip()
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return _INVALID_URL if candidate.lower().startswith(_HTTP_PREFIXES) else None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    netloc = parts.netloc.rpartition("@")[2]  # userinfo ends at the LAST "@"
    return urlunsplit((scheme, netloc, parts.path, "", ""))


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    """Return a copy of an argument value with every http(s) URL string sanitized."""
    if isinstance(value, str):
        url = _sanitize_url(value)
        return value if url is None else url
    if depth >= _MAX_NESTING:
        return "<nested>"
    if isinstance(value, dict):
        return {key: _sanitize_value(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_sanitize_value(item, depth + 1) for item in value]
    return value


def _format_arg_value(value: Any) -> str:
    """Format one tool argument value for display: URLs sanitized, length capped."""
    safe = _sanitize_value(value)
    if isinstance(safe, str):
        text = f"{safe[:_MAX_ARG_VALUE_CHARS]}..." if len(safe) > _MAX_ARG_VALUE_CHARS else safe
        return repr(text)
    rendered = repr(safe)
    if len(rendered) > _MAX_ARG_VALUE_CHARS:
        return f"{rendered[:_MAX_ARG_VALUE_CHARS]}..."
    return rendered


def _format_action(action: ToolRequest) -> str:
    """Format a ToolRequest as ``name(key='value', ...)``."""
    name = _flat(action.name)
    if not isinstance(action.arguments, dict):
        return f"{name}(<non-object>)"
    parts = [f"{_flat(str(key))}={_format_arg_value(val)}" for key, val in action.arguments.items()]
    return f"{name}({', '.join(parts)})"


def _format_observation(obs: ToolResult, max_observation_chars: int) -> str:
    """Format a ToolResult for text display, truncating content if needed."""
    prefix = "Observation (error):" if obs.is_error else "Observation:"
    content = obs.content
    total = len(content)
    if total > max_observation_chars:
        shown = max(0, max_observation_chars)
        content = f"{content[:shown]}... [shown {shown} of {total} characters]"
    return f"{prefix} {_indent(content)}"


def _pair_observations(step: TraceStep) -> tuple[list[ToolResult | None], list[ToolResult]]:
    """Match each action to its observation by tool_call_id; return (pairs, unmatched).

    Each observation is used at most once, so a duplicate id is reported, not dropped.
    """
    remaining = list(step.observations)
    paired: list[ToolResult | None] = []
    for action in step.actions:
        found = next((i for i, obs in enumerate(remaining) if obs.tool_call_id == action.id), None)
        paired.append(remaining.pop(found) if found is not None else None)
    return paired, remaining


def render_trace(
    steps: Sequence[TraceStep],
    *,
    question: str | None = None,
    max_observation_chars: int = 500,
) -> str:
    """Render a sequence of TraceStep objects into readable Thought/Action/Observation text."""
    question_line = f"Question: {_indent(question)}" if question is not None else None
    if not steps:
        return question_line or ""

    blocks: list[str] = [question_line] if question_line is not None else []

    for step in steps:
        lines: list[str] = [f"Step {step.index}"]
        paired, unmatched = _pair_observations(step)
        if step.final_answer is None:
            thought = _indent(step.thought) if step.thought else "(none)"
            lines.append(f"Thought: {thought}")
            for action, obs in zip(step.actions, paired, strict=True):
                lines.append(f"Action: {_format_action(action)}")
                if obs is None:
                    lines.append("Observation: (none)")
                else:
                    lines.append(_format_observation(obs, max_observation_chars))
        elif step.thought:
            lines.append(f"Thought: {_indent(step.thought)}")
        lines.extend(_format_observation(obs, max_observation_chars) for obs in unmatched)
        if step.final_answer is not None:
            lines.append(f"Final Answer: {_indent(step.final_answer)}")

        blocks.append("\n".join(lines))

    if steps[-1].final_answer is None:
        blocks.append("(stopped: no final answer)")

    return "\n\n".join(blocks)


def trace_to_json(steps: Sequence[TraceStep], *, question: str | None = None) -> str:
    """Serialize a sequence of TraceStep objects to formatted JSON (stored values, unmodified)."""
    payload: dict[str, Any] = {
        "question": question,
        "steps": [
            {
                "index": step.index,
                "thought": step.thought,
                "actions": [
                    {
                        "id": action.id,
                        "name": action.name,
                        "arguments": action.arguments,
                    }
                    for action in step.actions
                ],
                "observations": [
                    {
                        "tool_call_id": obs.tool_call_id,
                        "name": obs.name,
                        "content": obs.content,
                        "is_error": obs.is_error,
                    }
                    for obs in step.observations
                ],
                "final_answer": step.final_answer,
            }
            for step in steps
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def save_trace(
    steps: Sequence[TraceStep],
    path: Path,
    *,
    question: str | None = None,
    as_json: bool = False,
    overwrite: bool = False,
) -> Path:
    """Save a rendered trace (text or JSON) to ``path``, refusing to overwrite by default.

    Raises ``FileExistsError`` if ``path`` exists and ``overwrite`` is false, and
    ``NotADirectoryError`` if the parent path exists but is not a directory.
    """
    content = (
        trace_to_json(steps, question=question)
        if as_json
        else render_trace(steps, question=question)
    )
    if content and not content.endswith("\n"):
        content = f"{content}\n"

    if path.parent.exists() and not path.parent.is_dir():
        raise NotADirectoryError(f"{path.parent} exists and is not a directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if overwrite else "x"
    with path.open(mode, encoding="utf-8", newline="\n") as handle:
        handle.write(content)

    logger.debug("Saved trace (%s) to %s", "json" if as_json else "text", path)
    return path
