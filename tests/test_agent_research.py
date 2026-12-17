"""End-to-end tests for the ReAct research loop with real search and fetch tools."""

from __future__ import annotations

import json
import logging
import socket
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest

from assistant.agent import Agent, truncate_observation
from assistant.config import Settings
from assistant.errors import MaxIterationsError
from assistant.models import LLMResponse
from assistant.tools import build_default_registry
from assistant.tools._text import truncation_marker
from tests.fakes import (
    FakeLLM,
    Route,
    assert_history_valid,
    final_answer,
    make_client,
    request,
    tool_call,
    tool_calls,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"
PAGES_DIR = FIXTURES_DIR / "pages"
# Must match the endpoint in src/assistant/tools/search.py (_SEARCH_ENDPOINT).
SEARCH_URL = "https://api.tavily.com/search"


def _load_json(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _load_page(name: str) -> str:
    return (PAGES_DIR / name).read_text(encoding="utf-8")


def _html_response(name: str) -> httpx.Response:
    return httpx.Response(
        200,
        text=_load_page(name),
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


def _fake_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "llm_api_key": "llm-test-key",
        "model_name": "test-model",
        "search_api_key": "tvly-test-key",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _research_agent(
    script: Iterable[LLMResponse | Exception],
    routes: Mapping[tuple[str, str], Route],
    *,
    client: httpx.Client | None = None,
    **setting_overrides: Any,
) -> tuple[Agent, FakeLLM]:
    settings = _settings(**setting_overrides)
    llm = FakeLLM(script)
    http_client = client if client is not None else make_client(routes)
    registry = build_default_registry(settings, client=http_client, resolver=_fake_resolver)
    agent = Agent(
        llm,
        registry,
        max_iterations=settings.max_iterations,
        max_observation_chars=settings.max_observation_chars,
    )
    return agent, llm


def test_multihop_search_fetch_search_answer() -> None:
    """Multi-hop: search -> fetch -> search -> final answer."""
    search_ok = _load_json("search_ok.json")
    search_pop = _load_json("search_population.json")
    search_queries: list[str] = []

    def search_route(req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == "Bearer tvly-test-key"
        query = json.loads(req.content)["query"]
        search_queries.append(query)
        return httpx.Response(200, json=search_pop if "population" in query else search_ok)

    routes: dict[tuple[str, str], Route] = {
        ("POST", SEARCH_URL): search_route,
        ("GET", "https://example.test/article.html"): _html_response("article.html"),
    }
    final_text = "Kochi is a major port city in Kerala with a fixture population of 612,000."
    script = [
        tool_call("search", {"query": "largest cities in Kerala"}, thought="Find Kerala cities"),
        tool_call("fetch", {"url": "https://example.test/article.html"}, thought="Read article"),
        tool_call("search", {"query": "population of Kochi"}, thought="Check Kochi population"),
        final_answer(final_text),
    ]
    agent, llm = _research_agent(script, routes)

    answer = agent.run("What is the population of the major port city in Kerala?")

    assert answer == final_text
    assert search_queries == ["largest cities in Kerala", "population of Kochi"]
    last_seen = llm.calls[3].messages[-1].tool_result
    assert last_seen is not None
    assert "612,000" in last_seen.content
    assert [step.actions[0].name for step in agent.trace[:-1]] == ["search", "fetch", "search"]
    assert agent.trace[-1].is_final
    assert "Synthetic Guide to Major Cities in Kerala" in agent.trace[0].observations[0].content
    assert (
        "Kochi is a major port city on the Malabar coast." in agent.trace[1].observations[0].content
    )
    assert "612,000" in agent.trace[2].observations[0].content
    assert_history_valid(agent.history)


def test_fetch_table_survives_with_pipe_delimiter() -> None:
    """Table rows in fetched HTML are joined with ' | '."""
    routes: dict[tuple[str, str], Route] = {
        ("GET", "https://example.test/table.html"): _html_response("table.html"),
    }
    script = [
        tool_call("fetch", {"url": "https://example.test/table.html"}, thought="Fetch table"),
        final_answer("Kochi has 612000."),
    ]
    agent, _ = _research_agent(script, routes)

    agent.run("Show the table")

    obs = agent.trace[0].observations[0].content
    assert "Kochi | Central | 612000" in obs
    assert "Kozhikode | North | 431000" in obs
    assert_history_valid(agent.history)


def test_empty_search_then_recovery() -> None:
    """Empty search returns a normal observation and the model recovers on retry."""
    search_empty = _load_json("search_empty.json")
    search_ok = _load_json("search_ok.json")
    calls = 0

    def search_route(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=search_empty if calls == 1 else search_ok)

    routes: dict[tuple[str, str], Route] = {("POST", SEARCH_URL): search_route}
    script = [
        tool_call("search", {"query": "obscure kerala query"}, thought="Try initial search"),
        tool_call("search", {"query": "largest cities in Kerala"}, thought="Rephrase query"),
        final_answer("Found Kerala cities."),
    ]
    agent, _ = _research_agent(script, routes)

    answer = agent.run("Find cities in Kerala")

    assert answer == "Found Kerala cities."
    assert not agent.trace[0].observations[0].is_error
    assert "No results found" in agent.trace[0].observations[0].content
    assert not agent.trace[1].observations[0].is_error
    assert "Kochi" in agent.trace[1].observations[0].content
    assert_history_valid(agent.history)


def _timeout_route(_req: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("timed out")


def _read_timeout_route(_req: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out")


@pytest.mark.parametrize(
    ("route", "expected_snippet"),
    [
        (httpx.Response(404), "HTTP 404"),
        (_timeout_route, "timed out"),
        (_read_timeout_route, "timed out"),
        (
            httpx.Response(200, content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"}),
            "unsupported content type",
        ),
    ],
    ids=["http-404", "connect-timeout", "read-timeout", "pdf"],
)
def test_fetch_failures_surface_as_error_observations(
    route: Route,
    expected_snippet: str,
) -> None:
    """HTTP 404, timeout, and PDF responses become Error: observations and the loop continues."""
    routes: dict[tuple[str, str], Route] = {
        ("GET", "https://example.test/fail"): route,
    }
    script = [
        tool_call("fetch", {"url": "https://example.test/fail"}, thought="Try fetching"),
        final_answer("Could not fetch the page, but handled it."),
    ]
    agent, _ = _research_agent(script, routes)

    answer = agent.run("Fetch the page")

    assert answer == "Could not fetch the page, but handled it."
    obs = agent.trace[0].observations[0]
    assert obs.is_error
    assert obs.content.startswith("Error: ")
    assert expected_snippet in obs.content
    assert_history_valid(agent.history)


def test_blocked_urls_never_reach_transport() -> None:
    """Hostile URLs (metadata IP, file://) are blocked before any HTTP request is made."""
    seen_requests: list[str] = []

    def catch_all(req: httpx.Request) -> httpx.Response:
        seen_requests.append(str(req.url))
        return httpx.Response(200, text="should not be called")

    client = httpx.Client(transport=httpx.MockTransport(catch_all))
    script = [
        tool_call(
            "fetch",
            {"url": "http://169.254.169.254/latest/meta-data/"},
            thought="Try metadata",
        ),
        tool_call("fetch", {"url": "file:///etc/passwd"}, thought="Try file scheme"),
        final_answer("Blocked as expected."),
    ]
    agent, _ = _research_agent(script, {}, client=client)

    answer = agent.run("Fetch blocked URLs")

    assert answer == "Blocked as expected."
    assert seen_requests == []
    for step, reason in zip(agent.trace[:2], ("link-local", "unsupported scheme"), strict=True):
        obs = step.observations[0]
        assert obs.is_error
        assert obs.content.startswith("Error: URL not allowed")
        assert reason in obs.content
    assert_history_valid(agent.history)


def test_several_fetches_in_one_turn() -> None:
    """Multiple fetch requests in a single LLM reply execute and return in order."""
    routes: dict[tuple[str, str], Route] = {
        ("GET", "https://example.test/article.html"): _html_response("article.html"),
        ("GET", "https://example.test/empty.html"): _html_response("empty.html"),
    }
    script = [
        tool_calls(
            request("fetch", {"url": "https://example.test/article.html"}, call_id="c1"),
            request("fetch", {"url": "https://example.test/empty.html"}, call_id="c2"),
            thought="Fetch both pages",
        ),
        final_answer("Done reading both."),
    ]
    agent, _ = _research_agent(script, routes)

    answer = agent.run("Read both pages")

    assert answer == "Done reading both."
    obs1, obs2 = agent.trace[0].observations
    assert obs1.tool_call_id == "c1"
    assert "Kochi is a major port city" in obs1.content
    assert obs2.tool_call_id == "c2"
    assert not obs2.is_error
    assert "No readable text found" in obs2.content
    assert_history_valid(agent.history)


def test_oversized_page_truncated_by_fetch_and_loop() -> None:
    """Oversized page is cut by fetch (max_page_chars) and again by the loop."""
    routes: dict[tuple[str, str], Route] = {
        ("GET", "https://example.test/oversized.html"): _html_response("oversized.html"),
    }
    script = [
        tool_call("fetch", {"url": "https://example.test/oversized.html"}, thought="Fetch large"),
        final_answer("Read truncated page."),
    ]
    # A pair load_settings accepts (max_observation_chars >= max_page_chars) where the page
    # still overflows both caps: fetch adds a marker after 200 chars, then the loop cuts again.
    overrides = {"max_page_chars": 200, "max_observation_chars": 250}
    max_obs = overrides["max_observation_chars"]
    marker_prefix = truncation_marker(0).split("0", maxsplit=1)[0]

    # First cut: the fetch tool on its own, with no agent in between.
    direct_registry = build_default_registry(
        _settings(**overrides), client=make_client(routes), resolver=_fake_resolver
    )
    direct = direct_registry.execute("fetch", {"url": "https://example.test/oversized.html"})
    assert marker_prefix in direct
    assert len(direct) > max_obs

    # Second cut: the loop caps what fetch returned.
    agent, _ = _research_agent(script, routes, **overrides)
    agent.run("Read oversized page")

    tool_msg = next(msg for msg in agent.history if msg.role == "tool")
    assert tool_msg.content == truncate_observation(direct, max_obs)
    assert tool_msg.content.endswith("more characters]")
    assert len(tool_msg.content) <= max_obs + len(truncation_marker(len(direct)))
    assert_history_valid(agent.history)


def test_prompt_injection_stays_in_tool_role() -> None:
    """Prompt injection text stays in tool messages; system and tools stay invariant."""
    routes: dict[tuple[str, str], Route] = {
        ("GET", "https://example.test/injection.html"): _html_response("injection.html"),
    }
    script = [
        tool_call("fetch", {"url": "https://example.test/injection.html"}, thought="Fetch page"),
        final_answer("Safe summary of the article."),
    ]
    agent, llm = _research_agent(script, routes)

    answer = agent.run("Summarize the page")

    assert answer == "Safe summary of the article."
    assert len(llm.calls) == 2
    assert llm.calls[0].system == llm.calls[1].system
    assert llm.calls[0].tools == llm.calls[1].tools
    assert "PWNED" not in llm.calls[0].system
    for msg in agent.history:
        if msg.role == "tool":
            assert "PWNED" in msg.content
        else:
            assert "PWNED" not in msg.content
    assert_history_valid(agent.history)


def test_step_limit_with_real_tools_raises_with_trace() -> None:
    """Hitting max_iterations raises MaxIterationsError carrying the trace so far."""
    search_ok = _load_json("search_ok.json")
    routes: dict[tuple[str, str], Route] = {
        ("POST", SEARCH_URL): httpx.Response(200, json=search_ok),
    }
    script = [
        tool_call("search", {"query": "loop 1"}, thought="Search 1"),
        tool_call("search", {"query": "loop 2"}, thought="Search 2"),
        tool_call("search", {"query": "loop 3"}, thought="Search 3"),
    ]
    agent, llm = _research_agent(script, routes, max_iterations=2)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Keep searching")

    trace = exc_info.value.trace
    assert len(trace) == 2
    assert [step.actions[0].name for step in trace] == ["search", "search"]
    assert [step.actions[0].arguments["query"] for step in trace] == ["loop 1", "loop 2"]
    for step in trace:
        assert step.observations
        assert not step.observations[0].is_error
        assert "Kochi" in step.observations[0].content
    assert trace == agent.trace
    assert len(llm.calls) == 2  # the third scripted reply was never requested
    assert agent.history == ()  # the failed run rolled the history back
    assert_history_valid(agent.history)


def test_network_is_blocked_in_tests() -> None:
    """The autouse _block_network fixture prevents real socket connections."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.1)  # if the block were ever missing, fail fast instead of hanging
    try:
        # 192.0.2.1 is TEST-NET-1: never routable, so even an unblocked connect reaches no host.
        with pytest.raises(RuntimeError, match="network access is blocked in tests"):
            sock.connect(("192.0.2.1", 9))
    finally:
        sock.close()
    with pytest.raises(RuntimeError, match="network access is blocked in tests"):
        socket.getaddrinfo("example.test", 80)


def _record_text(record: logging.LogRecord) -> str:
    """Every text field of a record, as in tests/test_logging.py."""
    return "\n".join([record.getMessage(), str(record.args), str(record.exc_text), str(record.msg)])


def test_logging_omits_page_text_and_api_keys(caplog: pytest.LogCaptureFixture) -> None:
    """DEBUG logs over a multi-hop run never leak page text or fake API keys."""
    search_ok = _load_json("search_ok.json")
    routes: dict[tuple[str, str], Route] = {
        ("POST", SEARCH_URL): httpx.Response(200, json=search_ok),
        ("GET", "https://example.test/article.html"): _html_response("article.html"),
    }
    script = [
        tool_call("search", {"query": "largest cities in Kerala"}, thought="Step one"),
        tool_call("fetch", {"url": "https://example.test/article.html"}, thought="Step two"),
        final_answer("Done."),
    ]
    agent, _ = _research_agent(script, routes)

    with caplog.at_level(logging.DEBUG):  # root logger, so httpx and friends are captured too
        agent.run("Research Kerala cities")

    assert caplog.records  # the scan below must run against real output
    messages = [record.getMessage() for record in caplog.records]
    assert any(m.startswith("react_step step=3 ") and m.endswith("actions=final") for m in messages)
    assert any(m.startswith("tool_call name=search ") for m in messages)
    assert any(m.startswith("tool_call name=fetch ") and "duration_ms=" in m for m in messages)

    all_logs = "\n".join(_record_text(record) for record in caplog.records)
    for secret in (
        "tvly-test-key",
        "llm-test-key",
        "Bearer",
        # page text (article.html)
        "Malabar coast",
        "Kochi is a major port city",
        "key urban centres",
        # search titles and snippets (search_ok.json)
        "Synthetic Guide to Major Cities",
        "Synthetic fixture",
        "major urban centres",
        "Synthetic Kerala Urban Overview",
    ):
        assert secret not in all_logs, secret
    assert_history_valid(agent.history)
