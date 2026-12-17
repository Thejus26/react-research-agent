# Current Feature

## Status
Not Started

## Goals
<!-- Populate with /feature load -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **research-system-prompt** (2026-12-17): Replaced `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py` with the 7-point ReAct research prompt and added 5 offline tests in `tests/test_agent_prompt.py`; all 4 quality gates passing (524 tests).
- **loop-e2e-tests** (2026-12-17): Added 11 offline end-to-end ReAct loop test scenarios (13 cases) in `tests/test_agent_research.py` with canned Tavily search JSON and HTML page fixtures using `build_default_registry`, `FakeLLM`, and `make_client`; all 4 quality gates passing (518 tests).
- **default-registry** (2026-12-17): Added `build_default_registry` in `src/assistant/tools/__init__.py` wiring `search` and `fetch` with a shared `httpx.Client` and fail-fast `ConfigError` on missing `SEARCH_API_KEY`, plus 6 offline tests in `tests/test_default_registry.py`; all 4 quality gates passing (499 tests).
- **search-tool** (2026-12-17): Added `SEARCH_SCHEMA`, `SearchHit`, `parse_response`, and `make_search_tool` in `src/assistant/tools/search.py` (Tavily Search API) and offline tests in `tests/test_search.py`; all 4 quality gates passing (466 tests).
- **fetch-tool** (2026-12-17): Added `FETCH_SCHEMA` and `make_fetch_tool` in `src/assistant/tools/fetch.py` with SSRF/redirect/byte/char guards and offline tests in `tests/test_fetch.py`; all 4 quality gates passing (442 tests).
