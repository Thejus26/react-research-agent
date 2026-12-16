"""Shared immutable data types for the ReAct research assistant."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, get_args

Role = Literal["user", "assistant", "tool"]
_VALID_ROLES = get_args(Role)


@dataclass(frozen=True)
class ToolRequest:
    """A model-issued request to invoke a tool."""

    id: str
    name: str
    arguments: Any

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("ToolRequest.id must be a non-empty string")
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("ToolRequest.name must be a non-empty string")


@dataclass(frozen=True)
class ToolResult:
    """The outcome of executing a tool request."""

    tool_call_id: str
    name: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Message:
    """A single provider-neutral conversation message."""

    role: Role
    content: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()
    tool_result: ToolResult | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool_requests", tuple(self.tool_requests))
        if self.role not in _VALID_ROLES:
            raise ValueError(f"Invalid role: {self.role!r}")
        if self.role == "tool":
            if self.tool_result is None:
                raise ValueError("A 'tool' message must have a tool_result")
        elif self.tool_result is not None:
            raise ValueError(f"A {self.role!r} message cannot have a tool_result")
        if self.tool_requests and self.role != "assistant":
            raise ValueError("Only 'assistant' messages may have tool_requests")

    @classmethod
    def user(cls, text: str) -> "Message":
        """Create a user message."""
        return cls(role="user", content=text)

    @classmethod
    def assistant(cls, text: str, tool_requests: Sequence[ToolRequest] = ()) -> "Message":
        """Create an assistant message with optional tool requests."""
        return cls(role="assistant", content=text, tool_requests=tuple(tool_requests))

    @classmethod
    def tool(cls, result: ToolResult) -> "Message":
        """Create a tool-result message."""
        return cls(role="tool", content=result.content, tool_result=result)


@dataclass(frozen=True)
class ToolSchema:
    """JSON Schema description of a tool exposed to the model."""

    name: str
    description: str
    parameters: dict[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.parameters, dict) or self.parameters.get("type") != "object":
            raise ValueError("ToolSchema.parameters must be a dict with 'type': 'object'")


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response from a single LLM call."""

    text: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()
    stop_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool_requests", tuple(self.tool_requests))

    @property
    def has_tool_requests(self) -> bool:
        """Return True when the response includes at least one tool request."""
        return bool(self.tool_requests)


@dataclass(frozen=True)
class TraceStep:
    """One step in a ReAct Thought -> Action -> Observation trace."""

    index: int
    thought: str = ""
    actions: tuple[ToolRequest, ...] = ()
    observations: tuple[ToolResult, ...] = ()
    final_answer: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "actions", tuple(self.actions))
        object.__setattr__(self, "observations", tuple(self.observations))
        if not isinstance(self.index, int) or isinstance(self.index, bool) or self.index < 1:
            raise ValueError(f"TraceStep.index must be an int >= 1, got {self.index!r}")
        if self.final_answer is not None and self.actions:
            raise ValueError("A final TraceStep cannot have actions")

    @property
    def is_final(self) -> bool:
        """Return True when this step carries a final answer."""
        return self.final_answer is not None
