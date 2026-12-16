"""Core ReAct Agent skeleton."""

from __future__ import annotations

from assistant.llm import LLMClient
from assistant.models import Message

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)


class Agent:
    """Conversational agent that sends message history to an LLMClient."""

    def __init__(self, llm: LLMClient, *, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None:
        """Create an agent with an empty history, using the given client and system prompt."""
        self._llm = llm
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
        """Send user_input to the LLM and return the assistant's text response."""
        if not user_input.strip():
            raise ValueError("user_input must not be empty")

        self._messages.append(Message.user(user_input))
        response = self._llm.send(tuple(self._messages), tools=[], system=self._system_prompt)
        if response.tool_requests:
            raise NotImplementedError("Tool dispatch is added in S3-T2")

        self._messages.append(Message.assistant(response.text))
        return response.text
