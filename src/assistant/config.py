"""Configuration loading and validation for the research assistant."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from dotenv import load_dotenv

from assistant.errors import ConfigError

# Defaults (starting values; tune in S5-T5)
MAX_ITERATIONS = 10
MAX_OBSERVATION_CHARS = 8000  # cap on any tool result entering the history
MAX_PAGE_CHARS = 6000  # cap on text returned by fetch
MAX_FETCH_BYTES = 1_000_000  # cap on bytes downloaded per page
MAX_REDIRECTS = 3
MAX_SEARCH_RESULTS = 5
LLM_TIMEOUT_SECONDS = 60.0
HTTP_TIMEOUT_SECONDS = 10.0
FETCH_TOTAL_TIMEOUT_SECONDS = 25.0


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for the research assistant."""

    llm_api_key: str = field(repr=False)
    model_name: str
    search_api_key: str | None = field(default=None, repr=False)
    max_iterations: int = MAX_ITERATIONS
    max_observation_chars: int = MAX_OBSERVATION_CHARS
    max_page_chars: int = MAX_PAGE_CHARS
    max_fetch_bytes: int = MAX_FETCH_BYTES
    max_redirects: int = MAX_REDIRECTS
    max_search_results: int = MAX_SEARCH_RESULTS
    llm_timeout_seconds: float = LLM_TIMEOUT_SECONDS
    http_timeout_seconds: float = HTTP_TIMEOUT_SECONDS


def _get_non_blank(source: Mapping[str, str], name: str) -> str | None:
    """Return the trimmed value for ``name`` if present and non-blank, else ``None``."""
    raw = source.get(name)
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped if stripped else None


def _require_str(source: Mapping[str, str], name: str) -> str:
    """Return a required non-blank setting or raise ``ConfigError``."""
    value = _get_non_blank(source, name)
    if value is None:
        raise ConfigError(
            f"Missing required setting {name}. Copy .env.example to .env and fill it in."
        )
    return value


def _parse_positive_int(source: Mapping[str, str], name: str, default: int) -> int:
    """Parse an optional integer setting that must be >= 1."""
    raw = _get_non_blank(source, name)
    if raw is None:
        return default
    parsed: int | None
    try:
        parsed = int(raw)
    except ValueError:
        parsed = None
    # Raised outside the except block so the raw ValueError (which echoes the value)
    # is never attached to the ConfigError as __context__.
    if parsed is None:
        raise ConfigError(f"Invalid integer for {name}: must be an integer >= 1.")
    value = parsed
    if value < 1:
        raise ConfigError(f"Invalid value for {name}: must be >= 1.")
    return value


def _parse_positive_float(source: Mapping[str, str], name: str, default: float) -> float:
    """Parse an optional finite float setting that must be > 0."""
    raw = _get_non_blank(source, name)
    if raw is None:
        return default
    parsed: float | None
    try:
        parsed = float(raw)
    except ValueError:
        parsed = None
    # Raised outside the except block so the raw ValueError never becomes __context__.
    if parsed is None:
        raise ConfigError(f"Invalid number for {name}: must be a finite positive number.")
    value = parsed
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"Invalid value for {name}: must be a finite positive number.")
    return value


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Load and validate settings from ``env`` or the process environment."""
    if env is None:
        load_dotenv()
        source: Mapping[str, str] = os.environ
    else:
        source = env

    llm_api_key = _require_str(source, "LLM_API_KEY")
    model_name = _require_str(source, "MODEL_NAME")
    search_api_key = _get_non_blank(source, "SEARCH_API_KEY")

    max_iterations = _parse_positive_int(source, "MAX_ITERATIONS", MAX_ITERATIONS)
    max_observation_chars = _parse_positive_int(
        source, "MAX_OBSERVATION_CHARS", MAX_OBSERVATION_CHARS
    )
    max_page_chars = _parse_positive_int(source, "MAX_PAGE_CHARS", MAX_PAGE_CHARS)
    max_fetch_bytes = _parse_positive_int(source, "MAX_FETCH_BYTES", MAX_FETCH_BYTES)
    max_redirects = _parse_positive_int(source, "MAX_REDIRECTS", MAX_REDIRECTS)
    max_search_results = _parse_positive_int(source, "MAX_SEARCH_RESULTS", MAX_SEARCH_RESULTS)
    llm_timeout_seconds = _parse_positive_float(source, "LLM_TIMEOUT_SECONDS", LLM_TIMEOUT_SECONDS)
    http_timeout_seconds = _parse_positive_float(
        source, "HTTP_TIMEOUT_SECONDS", HTTP_TIMEOUT_SECONDS
    )

    if max_observation_chars < max_page_chars:
        raise ConfigError("Invalid settings: MAX_OBSERVATION_CHARS must be >= MAX_PAGE_CHARS.")

    return Settings(
        llm_api_key=llm_api_key,
        model_name=model_name,
        search_api_key=search_api_key,
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
        max_page_chars=max_page_chars,
        max_fetch_bytes=max_fetch_bytes,
        max_redirects=max_redirects,
        max_search_results=max_search_results,
        llm_timeout_seconds=llm_timeout_seconds,
        http_timeout_seconds=http_timeout_seconds,
    )
