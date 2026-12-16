"""Tests for assistant.config."""

import pytest

from assistant.config import (
    HTTP_TIMEOUT_SECONDS,
    LLM_TIMEOUT_SECONDS,
    MAX_FETCH_BYTES,
    MAX_ITERATIONS,
    MAX_OBSERVATION_CHARS,
    MAX_PAGE_CHARS,
    MAX_REDIRECTS,
    MAX_SEARCH_RESULTS,
    load_settings,
)
from assistant.errors import ConfigError

_OPTIONAL_ENV_NAMES = (
    "SEARCH_API_KEY",
    "MAX_ITERATIONS",
    "MAX_OBSERVATION_CHARS",
    "MAX_PAGE_CHARS",
    "MAX_FETCH_BYTES",
    "MAX_REDIRECTS",
    "MAX_SEARCH_RESULTS",
    "LLM_TIMEOUT_SECONDS",
    "HTTP_TIMEOUT_SECONDS",
)


def _base_env() -> dict[str, str]:
    return {
        "LLM_API_KEY": "test-llm-key",
        "MODEL_NAME": "test-model",
    }


def test_minimal_valid_env_returns_defaults() -> None:
    """Minimal valid env returns default limits and search_api_key is None."""
    settings = load_settings(_base_env())

    assert settings.llm_api_key == "test-llm-key"
    assert settings.model_name == "test-model"
    assert settings.search_api_key is None
    assert settings.max_iterations == MAX_ITERATIONS
    assert settings.max_observation_chars == MAX_OBSERVATION_CHARS
    assert settings.max_page_chars == MAX_PAGE_CHARS
    assert settings.max_fetch_bytes == MAX_FETCH_BYTES
    assert settings.max_redirects == MAX_REDIRECTS
    assert settings.max_search_results == MAX_SEARCH_RESULTS
    assert settings.llm_timeout_seconds == LLM_TIMEOUT_SECONDS
    assert settings.http_timeout_seconds == HTTP_TIMEOUT_SECONDS


def test_optional_limits_overridden_with_correct_types() -> None:
    """Each optional limit can be overridden and is parsed to int or float."""
    env = {
        **_base_env(),
        "SEARCH_API_KEY": "test-search-key",
        "MAX_ITERATIONS": "15",
        "MAX_OBSERVATION_CHARS": "12000",
        "MAX_PAGE_CHARS": "7000",
        "MAX_FETCH_BYTES": "2000000",
        "MAX_REDIRECTS": "5",
        "MAX_SEARCH_RESULTS": "8",
        "LLM_TIMEOUT_SECONDS": "45.5",
        "HTTP_TIMEOUT_SECONDS": "12",
    }
    settings = load_settings(env)

    assert settings.search_api_key == "test-search-key"
    assert settings.max_iterations == 15
    assert isinstance(settings.max_iterations, int)
    assert settings.max_observation_chars == 12000
    assert settings.max_page_chars == 7000
    assert settings.max_fetch_bytes == 2_000_000
    assert settings.max_redirects == 5
    assert settings.max_search_results == 8
    assert settings.llm_timeout_seconds == 45.5
    assert isinstance(settings.llm_timeout_seconds, float)
    assert settings.http_timeout_seconds == 12.0
    assert isinstance(settings.http_timeout_seconds, float)


@pytest.mark.parametrize("missing_key", ["LLM_API_KEY", "MODEL_NAME"])
def test_missing_required_variable_raises_config_error(missing_key: str) -> None:
    """Missing LLM_API_KEY or MODEL_NAME raises ConfigError naming the variable."""
    env = _base_env()
    del env[missing_key]

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert missing_key in str(exc_info.value)


@pytest.mark.parametrize("blank_value", ["", "   ", "\t\n"])
@pytest.mark.parametrize("required_key", ["LLM_API_KEY", "MODEL_NAME"])
def test_blank_required_values_count_as_missing(required_key: str, blank_value: str) -> None:
    """A blank required variable raises ConfigError naming that variable."""
    env = {**_base_env(), required_key: blank_value}

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert required_key in str(exc_info.value)


@pytest.mark.parametrize("blank_value", ["", "   ", "\t\n"])
def test_blank_optional_values_count_as_unset(blank_value: str) -> None:
    """Blank optional values fall back to defaults (search key to None)."""
    env_blank_optional = {
        **_base_env(),
        "SEARCH_API_KEY": blank_value,
        "MAX_ITERATIONS": blank_value,
        "LLM_TIMEOUT_SECONDS": blank_value,
    }
    settings = load_settings(env_blank_optional)
    assert settings.search_api_key is None
    assert settings.max_iterations == MAX_ITERATIONS
    assert settings.llm_timeout_seconds == LLM_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    ("key", "bad_value"),
    [
        ("MAX_ITERATIONS", "abc"),
        ("MAX_ITERATIONS", "0"),
        ("MAX_ITERATIONS", "-3"),
        ("MAX_ITERATIONS", "3.5"),
        ("MAX_PAGE_CHARS", "0"),
        ("LLM_TIMEOUT_SECONDS", "not-a-number"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_TIMEOUT_SECONDS", "-1.5"),
        ("LLM_TIMEOUT_SECONDS", "nan"),
        ("HTTP_TIMEOUT_SECONDS", "inf"),
        ("HTTP_TIMEOUT_SECONDS", "-inf"),
        # A secret typed into the wrong field must never be echoed back.
        ("MAX_ITERATIONS", "sk-SECRET123"),
        ("LLM_TIMEOUT_SECONDS", "sk-SECRET123"),
        ("MAX_ITERATIONS", "-SECRET123"),
    ],
)
def test_invalid_numeric_values_raise_config_error_without_leaking_value(
    key: str, bad_value: str
) -> None:
    """Invalid numbers raise ConfigError naming the variable but never the bad value."""
    env = {**_base_env(), key: bad_value}

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    exc = exc_info.value
    assert key in str(exc)
    assert bad_value not in str(exc)
    assert bad_value not in repr(exc)
    if "SECRET123" in bad_value:
        assert "SECRET123" not in str(exc)
        assert "SECRET123" not in repr(exc)


@pytest.mark.parametrize(
    ("key", "bad_value"),
    [
        ("MAX_ITERATIONS", "sk-SECRET123"),
        ("LLM_TIMEOUT_SECONDS", "sk-SECRET123"),
    ],
)
def test_parse_failure_does_not_chain_raw_value_error(key: str, bad_value: str) -> None:
    """The raw ValueError (which echoes the value) is not attached to the ConfigError."""
    env = {**_base_env(), key: bad_value}

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    exc = exc_info.value
    assert exc.__cause__ is None
    assert exc.__context__ is None


def test_observation_chars_less_than_page_chars_raises() -> None:
    """max_observation_chars < max_page_chars raises ConfigError."""
    env = {
        **_base_env(),
        "MAX_OBSERVATION_CHARS": "5000",
        "MAX_PAGE_CHARS": "6000",
    }

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert "MAX_OBSERVATION_CHARS" in str(exc_info.value)


def test_repr_hides_api_keys() -> None:
    """repr(settings) contains neither the LLM key nor the search key."""
    env = {**_base_env(), "SEARCH_API_KEY": "secret-search-key"}
    settings = load_settings(env)

    rendered = repr(settings)
    assert "test-llm-key" not in rendered
    assert "secret-search-key" not in rendered


def test_explicit_env_never_touches_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """With an explicit env mapping, load_dotenv is never called (hermetic)."""
    calls: list[str] = []

    def fake_load_dotenv(*args: object, **kwargs: object) -> bool:
        calls.append("called")
        return False

    monkeypatch.setattr("assistant.config.load_dotenv", fake_load_dotenv)

    settings = load_settings(_base_env())

    assert calls == []
    assert settings.llm_api_key == "test-llm-key"


def test_load_settings_reads_os_environ_when_env_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With env=None, values set via monkeypatch.setenv are read and load_dotenv is called."""
    dotenv_called = False

    def fake_load_dotenv() -> bool:
        # Takes no arguments, so passing override=True would raise TypeError.
        nonlocal dotenv_called
        dotenv_called = True
        return False

    monkeypatch.setattr("assistant.config.load_dotenv", fake_load_dotenv)
    monkeypatch.setenv("LLM_API_KEY", "env-llm-key")
    monkeypatch.setenv("MODEL_NAME", "env-model")
    # Clear every optional variable so the test does not depend on the developer's shell.
    for name in _OPTIONAL_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)

    settings = load_settings()

    assert dotenv_called is True
    assert settings.llm_api_key == "env-llm-key"
    assert settings.model_name == "env-model"
    assert settings.search_api_key is None
    assert settings.max_iterations == MAX_ITERATIONS
    assert settings.llm_timeout_seconds == LLM_TIMEOUT_SECONDS
