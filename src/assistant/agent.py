"""ReAct agent: sends history to an LLM and dispatches its tool requests through a registry."""

from __future__ import annotations

import logging

from assistant.config import MAX_ITERATIONS, MAX_OBSERVATION_CHARS
from assistant.errors import MaxIterationsError, ToolError
from assistant.llm import LLMClient
from assistant.models import Message, ToolResult, TraceStep
from assistant.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)


def truncate_observation(text: str, max_chars: int) -> str:
    """Cap a tool observation to max_chars, appending a truncation marker when cut."""
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    if len(text) <= max_chars:
        return text
    dropped = len(text) - max_chars
    return text[:max_chars].rstrip() + f"... [truncated, {dropped} more characters]"


class Agent:
    """Conversational agent that sends history to an LLMClient and runs tools from a registry."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry | None = None,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_iterations: int = MAX_ITERATIONS,
        max_observation_chars: int = MAX_OBSERVATION_CHARS,
    ) -> None:
        """Create an agent with an empty history; no registry means no tools."""
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")
        if max_observation_chars < 1:
            raise ValueError("max_observation_chars must be at least 1")
        self._llm = llm
        self._registry = registry if registry is not None else ToolRegistry()
        self._system_prompt = system_prompt
        self._max_iterations = max_iterations
        self._max_observation_chars = max_observation_chars
        self._messages: list[Message] = []
        self._trace: list[TraceStep] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """Return a read-only snapshot of the conversation history."""
        return tuple(self._messages)

    @property
    def trace(self) -> tuple[TraceStep, ...]:
        """Return a read-only snapshot of the most recent run's trace."""
        return tuple(self._trace)

    def reset(self) -> None:
        """Clear the conversation history and trace."""
        self._messages.clear()
        self._trace.clear()

    def run(self, user_input: str) -> str:
        """Run the ReAct loop until the model answers without tool requests, and return the text.

        ToolError from the registry is converted into an error observation for the model.
        Raises MaxIterationsError after max_iterations model calls without a final answer.
        Any exception rolls back the conversation history to before this run. The trace is
        cleared when the run starts and keeps the steps completed before a failure.
        """
        if not user_input.strip():
            raise ValueError("user_input must not be empty")

        self._trace.clear()
        snapshot = list(self._messages)
        succeeded = False
        try:
            self._messages.append(Message.user(user_input))
            for index in range(1, self._max_iterations + 1):
                response = self._llm.send(
                    tuple(self._messages),
                    tools=self._registry.schemas(),
                    system=self._system_prompt,
                )
                if not response.tool_requests:
                    self._messages.append(Message.assistant(response.text))
                    self._trace.append(TraceStep(index, final_answer=response.text))
                    succeeded = True
                    return response.text

                self._messages.append(Message.assistant(response.text, response.tool_requests))
                results: list[ToolResult] = []
                for req in response.tool_requests:
                    try:
                        content = self._registry.execute(req.name, req.arguments)
                        is_error = False
                    except ToolError as exc:
                        content = f"Error: {exc}"
                        is_error = True
                    original_len = len(content)
                    if original_len > self._max_observation_chars:
                        content = truncate_observation(content, self._max_observation_chars)
                        logger.warning(
                            "observation_truncated name=%s original_chars=%d kept_chars=%d",
                            req.name,
                            original_len,
                            self._max_observation_chars,
                        )
                    result = ToolResult(
                        tool_call_id=req.id,
                        name=req.name,
                        content=content,
                        is_error=is_error,
                    )
                    results.append(result)
                    self._messages.append(Message.tool(result))

                self._trace.append(
                    TraceStep(
                        index,
                        thought=response.text,
                        actions=response.tool_requests,
                        observations=tuple(results),
                    )
                )

            raise MaxIterationsError(
                f"no final answer after {self._max_iterations} iterations",
                trace=self.trace,
            )
        finally:
            if not succeeded:
                self._messages = snapshot
