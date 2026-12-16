"""ReAct agent: sends history to an LLM and dispatches its tool requests through a registry."""

from __future__ import annotations

from assistant.config import MAX_ITERATIONS
from assistant.errors import MaxIterationsError
from assistant.llm import LLMClient
from assistant.models import Message, ToolResult
from assistant.tools.registry import ToolRegistry

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)


class Agent:
    """Conversational agent that sends history to an LLMClient and runs tools from a registry."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry | None = None,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        """Create an agent with an empty history; no registry means no tools."""
        self._llm = llm
        self._registry = registry if registry is not None else ToolRegistry()
        self._system_prompt = system_prompt
        self._messages: list[Message] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """Return a read-only snapshot of the conversation history."""
        return tuple(self._messages)

    def reset(self) -> None:
        """Clear the conversation history."""
        self._messages.clear()

    def run(self, user_input: str) -> str:
        """Run the ReAct loop until the model answers without tool requests, and return the text.

        Raises MaxIterationsError after MAX_ITERATIONS model calls without a final answer.
        ToolError from the registry propagates (S3-T3 turns it into an observation).
        """
        if not user_input.strip():
            raise ValueError("user_input must not be empty")

        self._messages.append(Message.user(user_input))
        for _ in range(MAX_ITERATIONS):
            response = self._llm.send(
                tuple(self._messages),
                tools=self._registry.schemas(),
                system=self._system_prompt,
            )
            if not response.tool_requests:
                self._messages.append(Message.assistant(response.text))
                return response.text

            self._messages.append(Message.assistant(response.text, response.tool_requests))
            for req in response.tool_requests:
                content = self._registry.execute(req.name, req.arguments)
                self._messages.append(
                    Message.tool(ToolResult(tool_call_id=req.id, name=req.name, content=content))
                )

        raise MaxIterationsError(f"no final answer after {MAX_ITERATIONS} iterations")
