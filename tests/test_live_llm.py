"""Opt-in live smoke tests against the configured LLM provider."""

from __future__ import annotations

import os

import pytest

from assistant.config import ConfigError, Settings, load_settings
from assistant.llm import build_llm_client
from assistant.models import Message, ToolSchema


def _load_live_settings() -> Settings:
    """Load settings from .env; skip when the key is missing, fail on any other bad config."""
    try:
        return load_settings()
    except ConfigError:
        # load_settings() has already merged .env into os.environ at this point.
        if not os.environ.get("LLM_API_KEY", "").strip():
            pytest.skip("LLM_API_KEY not set")
        raise


def test_live_settings_skip_when_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A blank key skips the live tests (offline check of the skip path)."""
    monkeypatch.setenv("LLM_API_KEY", " ")
    monkeypatch.setenv("MODEL_NAME", "dummy-model")
    with pytest.raises(pytest.skip.Exception, match="LLM_API_KEY not set"):
        _load_live_settings()


def test_live_settings_fail_on_other_config_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """A present key with an invalid numeric setting fails instead of skipping."""
    monkeypatch.setenv("LLM_API_KEY", "dummy-key")
    monkeypatch.setenv("MODEL_NAME", "dummy-model")
    monkeypatch.setenv("MAX_ITERATIONS", "0")
    with pytest.raises(ConfigError):
        _load_live_settings()


@pytest.mark.live
def test_live_llm_returns_text() -> None:
    """Verify the real LLM client returns non-empty text for a minimal prompt."""
    settings = _load_live_settings()
    client = build_llm_client(settings)

    response = client.send([Message.user("Reply with one short word.")])

    assert response.text.strip()


@pytest.mark.live
def test_live_llm_returns_tool_request() -> None:
    """Verify the real LLM client parses a tool request when asked to use a tool."""
    settings = _load_live_settings()
    client = build_llm_client(settings)
    echo_tool = ToolSchema(
        name="echo",
        description="Echo back the provided text.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to echo."},
            },
            "required": ["text"],
        },
    )

    response = client.send(
        [
            Message.user(
                "Call the echo tool exactly once with text='hello'. Do not answer in prose."
            )
        ],
        tools=[echo_tool],
    )

    assert len(response.tool_requests) == 1
    assert response.tool_requests[0].name == "echo"
