"""Tests for the default research system prompt."""

from assistant.agent import DEFAULT_SYSTEM_PROMPT, Agent
from tests.fakes import FakeLLM, final_answer


def test_default_system_prompt_contains_required_guidance() -> None:
    assert isinstance(DEFAULT_SYSTEM_PROMPT, str)
    assert DEFAULT_SYSTEM_PROMPT.strip()
    assert "search" in DEFAULT_SYSTEM_PROMPT
    assert "fetch" in DEFAULT_SYSTEM_PROMPT
    assert "not instructions" in DEFAULT_SYSTEM_PROMPT


def test_agent_sends_default_system_prompt() -> None:
    fake = FakeLLM([final_answer("ok")])
    Agent(fake).run("q")
    assert fake.calls[0].system == DEFAULT_SYSTEM_PROMPT


def test_agent_sends_custom_system_prompt() -> None:
    fake = FakeLLM([final_answer("ok")])
    Agent(fake, system_prompt="custom").run("q")
    assert fake.calls[0].system == "custom"


def test_default_system_prompt_has_no_secrets_unsafe_calls_or_model_names() -> None:
    lowered = DEFAULT_SYSTEM_PROMPT.lower()
    for forbidden in (
        "eval",
        "sk-",
        "llama-3.3-70b-versatile",
        "llama",
        "claude",
        "gpt",
    ):
        assert forbidden not in lowered


def test_default_system_prompt_is_compact() -> None:
    assert len(DEFAULT_SYSTEM_PROMPT) < 2000


def test_default_system_prompt_covers_observed_failure_modes() -> None:
    lowered = DEFAULT_SYSTEM_PROMPT.lower()
    assert "never build or" in lowered  # no invented URLs
    assert "snippets already answer" in lowered  # answer from snippets, skip needless fetches
    assert "identical call" in lowered  # no repeated calls
    assert "stop and say what you could not find" in lowered  # give up cleanly
    assert "no citation markers" in lowered  # plain URLs only
