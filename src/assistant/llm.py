"""LLM client protocol, Groq Chat Completions API client, and retry wrapper."""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

import httpx

from assistant.config import Settings
from assistant.errors import APIError, EmptyReplyError, LLMError, LLMTimeoutError, RateLimitError
from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema

logger = logging.getLogger(__name__)

_GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"

# Upper bound on one wait after a 429, so a large Retry-After cannot hang the caller.
MAX_RATE_LIMIT_WAIT_SECONDS = 60.0


class LLMClient(Protocol):
    """Protocol for sending messages to an LLM and receiving a structured response."""

    def send(
        self,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSchema] = (),
        system: str = "",
    ) -> LLMResponse:
        """Send a conversation and optional tool schemas to the model."""
        ...


def _encode_messages(messages: Sequence[Message], *, system: str = "") -> list[dict[str, Any]]:
    """Convert internal Message objects into Groq/OpenAI Chat Completions dicts."""
    encoded: list[dict[str, Any]] = []
    if system:
        encoded.append({"role": "system", "content": system})
    for msg in messages:
        if msg.role == "tool" and msg.tool_result is not None:
            encoded.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_result.tool_call_id,
                    "content": msg.tool_result.content,
                }
            )
        elif msg.role == "assistant" and msg.tool_requests:
            tool_calls = [
                {
                    "id": req.id,
                    "type": "function",
                    "function": {
                        "name": req.name,
                        "arguments": (
                            req.arguments
                            if isinstance(req.arguments, str)
                            else json.dumps(req.arguments)
                        ),
                    },
                }
                for req in msg.tool_requests
            ]
            encoded.append(
                {
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": tool_calls,
                }
            )
        else:
            encoded.append({"role": msg.role, "content": msg.content})
    return encoded


def _encode_tools(tools: Sequence[ToolSchema]) -> list[dict[str, Any]]:
    """Convert ToolSchema objects into Groq/OpenAI function tool definitions."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


def _malformed(status_code: int) -> APIError:
    """Build the error for a reply that is not in the expected shape.

    The HTTP status is kept so the retry wrapper does not mistake it for a connection failure.
    """
    return APIError("malformed reply", status_code=status_code)


def _parse_text(raw_content: Any, status_code: int) -> str:
    """Return the reply text: a string, null (no text), or a list of text parts joined."""
    if raw_content is None:
        return ""
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for part in raw_content:
            if not isinstance(part, dict):
                raise _malformed(status_code)
            part_text = part.get("text")
            if isinstance(part_text, str):
                parts.append(part_text)
        return "".join(parts)
    raise _malformed(status_code)


_SAFE_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,32}")


def _safe_token(value: str | None) -> str:
    """Return a short identifier-like value for logging, or a placeholder."""
    if value is not None and _SAFE_TOKEN.fullmatch(value):
        return value
    return "none" if value is None else "unrecognised"


def _parse_response(data: Any, status_code: int = 200) -> LLMResponse:
    """Parse a Groq Chat Completions JSON payload into an LLMResponse."""
    if not isinstance(data, dict):
        raise _malformed(status_code)
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise _malformed(status_code)

    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        raise _malformed(status_code)

    text = _parse_text(message.get("content"), status_code)

    tool_requests: list[ToolRequest] = []
    raw_tool_calls = message.get("tool_calls")
    if raw_tool_calls is not None:
        if not isinstance(raw_tool_calls, list):
            raise _malformed(status_code)
        for call in raw_tool_calls:
            if not isinstance(call, dict):
                raise _malformed(status_code)
            call_id = call.get("id")
            func = call.get("function")
            if not isinstance(call_id, str) or not call_id or not isinstance(func, dict):
                raise _malformed(status_code)
            name = func.get("name")
            if not isinstance(name, str) or not name:
                raise _malformed(status_code)
            raw_args = func.get("arguments")
            if raw_args is None:
                raw_args = "{}"  # a call with no arguments is a call with an empty object
            arguments: Any = raw_args
            if isinstance(raw_args, str):
                try:
                    arguments = json.loads(raw_args)
                except json.JSONDecodeError:
                    arguments = raw_args
            tool_requests.append(ToolRequest(id=call_id, name=name, arguments=arguments))

    stop_reason = choice.get("finish_reason")
    if stop_reason is not None and not isinstance(stop_reason, str):
        stop_reason = None

    if not tool_requests and not text.strip():
        # No text and no tool call is not a final answer. Raise so the retry wrapper can try
        # again; if it keeps happening the caller gets an error instead of a silent empty answer.
        logger.warning("llm_empty_reply finish_reason=%s", _safe_token(stop_reason))
        raise EmptyReplyError("model returned neither text nor a tool call")

    return LLMResponse(
        text=text,
        tool_requests=tuple(tool_requests),
        stop_reason=stop_reason,
    )


class GroqClient:
    """HTTP client for the Groq Chat Completions API."""

    def __init__(self, settings: Settings, *, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client if client is not None else httpx.Client()

    def send(
        self,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSchema] = (),
        system: str = "",
    ) -> LLMResponse:
        """Send messages to the Groq Chat Completions API and return an LLMResponse."""
        payload: dict[str, Any] = {
            "model": self._settings.model_name,
            "messages": _encode_messages(messages, system=system),
        }
        if tools:
            payload["tools"] = _encode_tools(tools)

        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }

        start = time.monotonic()
        try:
            response = self._client.post(
                _GROQ_CHAT_COMPLETIONS_URL,
                json=payload,
                headers=headers,
                timeout=self._settings.llm_timeout_seconds,
            )
        except httpx.HTTPError as exc:
            # Log the exception type only: str(exc) can contain the URL.
            logger.warning(
                "llm_request model=%s messages=%d outcome=%s duration_ms=%.1f",
                self._settings.model_name,
                len(messages),
                type(exc).__name__,
                (time.monotonic() - start) * 1000.0,
            )
            if isinstance(exc, httpx.TimeoutException):
                raise LLMTimeoutError("LLM request timed out") from exc
            raise APIError("LLM connection error", status_code=None) from exc
        duration_ms = (time.monotonic() - start) * 1000.0

        status_code = response.status_code
        logger.info(
            "llm_request model=%s messages=%d status=%d duration_ms=%.1f",
            self._settings.model_name,
            len(messages),
            status_code,
            duration_ms,
        )

        if status_code == 429:
            raise RateLimitError(
                "Rate limit exceeded",
                retry_after=_parse_retry_after(response.headers.get("retry-after")),
            )
        if status_code >= 400:
            raise APIError(f"LLM API error: HTTP {status_code}", status_code=status_code)

        try:
            data = response.json()
        except ValueError as exc:
            raise _malformed(status_code) from exc

        return _parse_response(data, status_code)


def _parse_retry_after(value: str | None) -> float | None:
    """Return a Retry-After header as seconds, or None if absent or not a non-negative number."""
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


def _is_retryable(exc: LLMError) -> bool:
    """Return True if the exception represents a transient failure worth retrying."""
    if isinstance(exc, (RateLimitError, LLMTimeoutError, EmptyReplyError)):
        return True
    if isinstance(exc, APIError):
        return exc.status_code is None or exc.status_code >= 500
    return False


class RetryingLLMClient:
    """Bounded exponential-backoff retry wrapper around an LLMClient."""

    def __init__(
        self,
        inner: LLMClient,
        *,
        max_attempts: int = 3,
        backoff_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._inner = inner
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep

    def send(
        self,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSchema] = (),
        system: str = "",
    ) -> LLMResponse:
        """Send a request, retrying transient errors up to max_attempts times."""
        attempt = 0
        while True:
            try:
                return self._inner.send(messages, tools=tools, system=system)
            except LLMError as exc:
                if not _is_retryable(exc) or attempt + 1 >= self._max_attempts:
                    raise
                delay = self._backoff_seconds * (2**attempt)
                if isinstance(exc, RateLimitError) and exc.retry_after is not None:
                    # Wait at least as long as the server asks, but never beyond the cap.
                    delay = min(max(delay, exc.retry_after), MAX_RATE_LIMIT_WAIT_SECONDS)
                logger.warning(
                    "llm_retry attempt=%d error=%s delay_s=%.1f",
                    attempt + 1,
                    type(exc).__name__,
                    delay,
                )
                self._sleep(delay)
                attempt += 1


def build_llm_client(settings: Settings) -> LLMClient:
    """Build the default LLMClient wrapped in a bounded retry policy."""
    return RetryingLLMClient(GroqClient(settings))
