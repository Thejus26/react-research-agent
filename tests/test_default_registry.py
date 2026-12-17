"""Offline wiring tests for ``build_default_registry``."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator

from assistant.config import Settings
from assistant.errors import ConfigError, ToolExecutionError
from assistant.tools import build_default_registry
from assistant.tools._text import truncation_marker
from tests.fakes import make_client

_FIXTURES = Path(__file__).parent / "fixtures"
_TAVILY = "https://api.tavily.com/search"
_MISSING_KEY_MESSAGE = "SEARCH_API_KEY is required for the search tool. See .env.example."


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "llm_api_key": "llm-test-key",
        "model_name": "test-model",
        "search_api_key": "tvly-test-key",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _fake_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


def _search_sample() -> dict[str, Any]:
    sample: dict[str, Any] = json.loads(
        (_FIXTURES / "search_sample.json").read_text(encoding="utf-8")
    )
    return sample


def test_build_default_registry_registers_search_then_fetch() -> None:
    client = make_client({})
    registry = build_default_registry(_settings(), client=client, resolver=_fake_resolver)
    assert registry.names() == ["search", "fetch"]


def test_build_default_registry_schemas_are_valid_and_closed() -> None:
    client = make_client({})
    registry = build_default_registry(_settings(), client=client, resolver=_fake_resolver)
    schemas = registry.schemas()
    assert len(schemas) == 2
    for schema in schemas:
        Draft202012Validator.check_schema(schema.parameters)
        assert schema.parameters.get("additionalProperties") is False


def test_build_default_registry_executes_search_and_fetch_through_mock_client() -> None:
    client = make_client(
        {
            ("POST", _TAVILY): httpx.Response(200, json=_search_sample()),
            ("GET", "https://example.com/page"): httpx.Response(
                200,
                text="<html><title>Page</title><body><p>Hello world</p></body></html>",
                headers={"Content-Type": "text/html"},
            ),
        }
    )
    registry = build_default_registry(_settings(), client=client, resolver=_fake_resolver)

    search_out = registry.execute("search", {"query": "x"})
    fetch_out = registry.execute("fetch", {"url": "https://example.com/page"})

    assert "Synthetic sample result A" in search_out
    assert "Hello world" in fetch_out


def test_build_default_registry_wires_the_search_key_and_resolver() -> None:
    search_requests: list[httpx.Request] = []
    fetch_requests: list[httpx.Request] = []

    def search_route(req: httpx.Request) -> httpx.Response:
        search_requests.append(req)
        return httpx.Response(200, json=_search_sample())

    def fetch_route(req: httpx.Request) -> httpx.Response:
        fetch_requests.append(req)
        return httpx.Response(200, text="should not be reached")

    client = make_client(
        {("POST", _TAVILY): search_route, ("GET", "https://example.com/page"): fetch_route}
    )
    registry = build_default_registry(_settings(), client=client, resolver=lambda _h: ["127.0.0.1"])

    registry.execute("search", {"query": "x"})
    assert search_requests[0].headers["Authorization"] == "Bearer tvly-test-key"

    # The fake resolver reports a loopback address, so fetch must refuse before any request.
    # Matching the loopback message proves the injected resolver (not a resolver failure) ran.
    with pytest.raises(ToolExecutionError, match="loopback address"):
        registry.execute("fetch", {"url": "https://example.com/page"})
    assert fetch_requests == []


def test_build_default_registry_passes_search_limit() -> None:
    bodies: list[dict[str, Any]] = []

    def search_route(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json=_search_sample())

    client = make_client({("POST", _TAVILY): search_route})
    registry = build_default_registry(
        _settings(max_search_results=1), client=client, resolver=_fake_resolver
    )

    out = registry.execute("search", {"query": "kerala"})

    assert bodies[0]["max_results"] == 1
    assert "1. Synthetic sample result A" in out
    assert "Synthetic sample result B" not in out


def test_build_default_registry_passes_fetch_byte_and_char_limits() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/long"): httpx.Response(
                200, text="A" * 200, headers={"Content-Type": "text/plain"}
            )
        }
    )
    registry = build_default_registry(
        _settings(max_fetch_bytes=50, max_page_chars=20, max_redirects=1),
        client=client,
        resolver=_fake_resolver,
    )

    out = registry.execute("fetch", {"url": "https://example.com/long"})

    # max_fetch_bytes=50 cuts the body to 50 characters; max_page_chars=20 keeps 20 of them.
    expected_tail = "A" * 20 + truncation_marker(30) + "\n\n[page cut at 50 bytes]"
    assert out.endswith(expected_tail)


def test_build_default_registry_passes_fetch_redirect_limit() -> None:
    def redirect(target: str) -> httpx.Response:
        return httpx.Response(302, headers={"Location": target})

    client = make_client(
        {
            ("GET", "https://example.com/a"): redirect("https://example.com/b"),
            ("GET", "https://example.com/b"): redirect("https://example.com/c"),
            ("GET", "https://example.com/c"): httpx.Response(
                200, text="done", headers={"Content-Type": "text/plain"}
            ),
        }
    )
    registry = build_default_registry(
        _settings(max_redirects=1), client=client, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError, match="too many redirects"):
        registry.execute("fetch", {"url": "https://example.com/a"})


def test_build_default_registry_search_uses_the_client_timeout() -> None:
    timeouts: list[dict[str, Any]] = []

    def search_route(req: httpx.Request) -> httpx.Response:
        timeouts.append(dict(req.extensions["timeout"]))
        return httpx.Response(200, json=_search_sample())

    client = make_client({("POST", _TAVILY): search_route}, timeout=12.5)
    registry = build_default_registry(_settings(), client=client, resolver=_fake_resolver)

    registry.execute("search", {"query": "x"})

    assert timeouts[0]["read"] == 12.5
    assert timeouts[0]["connect"] == 12.5


def test_build_default_registry_default_client_config(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[httpx.Client] = []
    real_client = httpx.Client

    def capture_client(*args: Any, **kwargs: Any) -> httpx.Client:
        c = real_client(*args, **kwargs)
        created.append(c)
        return c

    monkeypatch.setattr(httpx, "Client", capture_client)
    try:
        registry = build_default_registry(_settings(http_timeout_seconds=12.5))
        assert registry.names() == ["search", "fetch"]
        assert len(created) == 1
        client = created[0]
        assert client.timeout == httpx.Timeout(12.5)
        assert client.follow_redirects is False
        assert client.headers["User-Agent"] == "react-research-agent/0.1"
    finally:
        for c in created:
            c.close()


@pytest.mark.parametrize("blank_key", [None, "", "   "])
def test_build_default_registry_missing_search_key_fails_before_any_client(
    monkeypatch: pytest.MonkeyPatch, blank_key: str | None
) -> None:
    def fail_if_called(*_args: Any, **_kwargs: Any) -> httpx.Client:
        raise AssertionError("httpx.Client must not be created when the search key is missing")

    monkeypatch.setattr(httpx, "Client", fail_if_called)

    with pytest.raises(ConfigError) as exc_info:
        build_default_registry(_settings(search_api_key=blank_key))

    assert str(exc_info.value) == _MISSING_KEY_MESSAGE
    assert "llm-test-key" not in str(exc_info.value)
