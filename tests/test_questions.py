"""Offline replay tests for the multi-hop question set in docs/questions.md.

Note: All fixture pages and search results use made-up numbers and synthetic text.
These tests verify the ReAct loop, tool dispatch, and trace shape, not real-world facts.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from assistant.agent import Agent
from assistant.config import Settings
from assistant.models import LLMResponse
from assistant.tools import build_default_registry
from tests.fakes import (
    FakeLLM,
    Route,
    assert_history_valid,
    final_answer,
    make_client,
    tool_call,
)

QUESTIONS_DIR = Path(__file__).parent / "fixtures" / "questions"
SEARCH_URL = "https://api.tavily.com/search"


def _load_json(slug: str, filename: str) -> dict[str, Any]:
    return json.loads((QUESTIONS_DIR / slug / filename).read_text(encoding="utf-8"))


def _html_response(slug: str, filename: str) -> httpx.Response:
    text = (QUESTIONS_DIR / slug / filename).read_text(encoding="utf-8")
    return httpx.Response(
        200,
        text=text,
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


def _fake_resolver(_host: str) -> list[str]:
    return ["93.184.216.34"]


def _settings() -> Settings:
    return Settings(
        llm_api_key="llm-test-key",
        model_name="test-model",
        search_api_key="tvly-test-key",
    )


def _sequential_search(
    slug: str, filenames: list[str]
) -> Callable[[httpx.Request], httpx.Response]:
    responses = iter(filenames)

    def _handler(_request: httpx.Request) -> httpx.Response:
        filename = next(responses)
        return httpx.Response(200, json=_load_json(slug, filename))

    return _handler


@dataclass(frozen=True)
class QuestionCase:
    """One offline multi-hop question replay case."""

    slug: str
    question: str
    llm_script: list[LLMResponse]
    routes: dict[tuple[str, str], Route]
    expected_actions: list[str]
    expected_answer_contains: list[str]
    expects_error_observation: bool = False


QUESTION_CASES: list[QuestionCase] = [
    QuestionCase(
        slug="kerala-cities",
        question="Compare the populations of the three largest cities in Kerala.",
        llm_script=[
            tool_call(
                "search",
                {"query": "largest cities in Kerala"},
                thought="Search for the three largest cities in Kerala.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/kerala/overview.html"},
                thought="Fetch the overview page to get the city links.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/kerala/thiruvananthapuram.html"},
                thought="Fetch Thiruvananthapuram's population.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/kerala/kochi.html"},
                thought="Fetch Kochi's population.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/kerala/kozhikode.html"},
                thought="Fetch Kozhikode's population.",
            ),
            final_answer(
                "The three largest cities in Kerala (by synthetic fixture figures) are "
                "Thiruvananthapuram (824,100), Kochi (712,400), and Kozhikode (548,900)."
            ),
        ],
        routes={
            ("POST", SEARCH_URL): httpx.Response(
                200, json=_load_json("kerala-cities", "search.json")
            ),
            ("GET", "https://example.test/kerala/overview.html"): _html_response(
                "kerala-cities", "overview.html"
            ),
            ("GET", "https://example.test/kerala/thiruvananthapuram.html"): _html_response(
                "kerala-cities", "thiruvananthapuram.html"
            ),
            ("GET", "https://example.test/kerala/kochi.html"): _html_response(
                "kerala-cities", "kochi.html"
            ),
            ("GET", "https://example.test/kerala/kozhikode.html"): _html_response(
                "kerala-cities", "kozhikode.html"
            ),
        },
        expected_actions=["search", "fetch", "fetch", "fetch", "fetch"],
        expected_answer_contains=[
            "Thiruvananthapuram",
            "Kochi",
            "Kozhikode",
            "824,100",
            "712,400",
            "548,900",
        ],
    ),
    QuestionCase(
        slug="older-landmark",
        question=(
            "Which is older: the Valiyathura Pier or the Beypore Lighthouse, and by how many years?"
        ),
        llm_script=[
            tool_call(
                "search",
                {"query": "Valiyathura Pier Beypore Lighthouse construction year"},
                thought="Search for construction years of both landmarks.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/landmarks/valiyathura.html"},
                thought="Fetch Valiyathura Pier details.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/landmarks/beypore.html"},
                thought="Fetch Beypore Lighthouse details.",
            ),
            final_answer(
                "Valiyathura Pier (completed in 1924) is older than Beypore Lighthouse "
                "(completed in 1961) by 37 years."
            ),
        ],
        routes={
            ("POST", SEARCH_URL): httpx.Response(
                200, json=_load_json("older-landmark", "search.json")
            ),
            ("GET", "https://example.test/landmarks/valiyathura.html"): _html_response(
                "older-landmark", "valiyathura.html"
            ),
            ("GET", "https://example.test/landmarks/beypore.html"): _html_response(
                "older-landmark", "beypore.html"
            ),
        },
        expected_actions=["search", "fetch", "fetch"],
        expected_answer_contains=["Valiyathura Pier", "1924", "1961", "37"],
    ),
    QuestionCase(
        slug="failure-path",
        question="What is the annual rainfall recorded at the Munnar Ridge Station?",
        llm_script=[
            tool_call(
                "search",
                {"query": "Munnar Ridge Station annual rainfall exact log"},
                thought="Search for Munnar Ridge Station annual rainfall.",
            ),
            tool_call(
                "search",
                {"query": "Munnar Ridge weather station rainfall"},
                thought="First search returned no results; rephrase and search again.",
            ),
            tool_call(
                "fetch",
                {"url": "https://example.test/weather/munnar_station.html"},
                thought="Fetch the Munnar Ridge Station weather summary.",
            ),
            final_answer("Munnar Ridge Station recorded an annual rainfall of 4,210 mm."),
        ],
        routes={
            ("POST", SEARCH_URL): _sequential_search(
                "failure-path", ["search_empty.json", "search_ok.json"]
            ),
            ("GET", "https://example.test/weather/munnar_station.html"): _html_response(
                "failure-path", "munnar_station.html"
            ),
        },
        expected_actions=["search", "search", "fetch"],
        expected_answer_contains=["Munnar Ridge Station", "4,210 mm"],
        expects_error_observation=True,
    ),
]


@pytest.mark.parametrize("case", QUESTION_CASES, ids=lambda c: c.slug)
def test_question_replay(case: QuestionCase) -> None:
    """Replay each multi-hop question offline and verify its trace shape and observations."""
    settings = _settings()
    llm = FakeLLM(case.llm_script)
    client = make_client(case.routes)
    registry = build_default_registry(settings, client=client, resolver=_fake_resolver)
    agent = Agent(
        llm,
        registry,
        max_iterations=settings.max_iterations,
        max_observation_chars=settings.max_observation_chars,
    )

    answer = agent.run(case.question)

    trace = agent.trace
    assert trace[-1].is_final
    actual_actions = [action.name for step in trace[:-1] for action in step.actions]
    assert actual_actions == case.expected_actions

    for expected_text in case.expected_answer_contains:
        assert expected_text in answer

    observations = [obs for step in trace[:-1] for obs in step.observations]
    has_error_or_empty = any(
        obs.is_error or obs.content.startswith(("Error:", "No results found"))
        for obs in observations
    )
    assert has_error_or_empty is case.expects_error_observation

    assert_history_valid(agent.history)
