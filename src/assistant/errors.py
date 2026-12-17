"""Exception hierarchy for the ReAct research assistant."""

from collections.abc import Sequence
from typing import Any


class AssistantError(Exception):
    """Base exception for all assistant errors."""


class ToolError(AssistantError):
    """Base exception for tool-related errors returned to the model."""


class UnknownToolError(ToolError):
    """Raised when the model requests a tool that is not registered."""


class InvalidArgumentsError(ToolError):
    """Raised when tool arguments fail schema validation."""


class ToolExecutionError(ToolError):
    """Raised when a tool fails during execution."""


class LLMError(AssistantError):
    """Base exception for LLM client and API errors."""


class APIError(LLMError):
    """Raised when the LLM API returns an error response."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code: int | None = status_code


class RateLimitError(LLMError):
    """Raised when the LLM API rate limit is exceeded."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after: float | None = retry_after


class EmptyReplyError(LLMError):
    """Raised when the model replies with neither text nor a tool call."""


class LLMTimeoutError(LLMError):
    """Raised when an LLM API request times out."""


class MaxIterationsError(AssistantError):
    """Raised when the agent loop exceeds the maximum number of iterations."""

    def __init__(self, message: str, *, trace: Sequence[Any] = ()) -> None:
        super().__init__(message)
        self.trace: tuple[Any, ...] = tuple(trace)


class ConfigError(AssistantError):
    """Raised when configuration or environment setup is invalid."""
