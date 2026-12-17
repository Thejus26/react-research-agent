# Current Feature

## Status
Not Started

## Goals
<!-- Run /feature load to load a feature spec -->

## Notes

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
- **research-system-prompt** (2026-12-17): Replaced `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py` with the 7-point ReAct research prompt and added 5 offline tests in `tests/test_agent_prompt.py`; all 4 quality gates passing (524 tests).
- **loop-e2e-tests** (2026-12-17): Added 11 offline end-to-end ReAct loop test scenarios (13 cases) in `tests/test_agent_research.py` with canned Tavily search JSON and HTML page fixtures using `build_default_registry`, `FakeLLM`, and `make_client`; all 4 quality gates passing (518 tests).
- **default-registry** (2026-12-17): Added `build_default_registry` in `src/assistant/tools/__init__.py` wiring `search` and `fetch` with a shared `httpx.Client` and fail-fast `ConfigError` on missing `SEARCH_API_KEY`, plus 6 offline tests in `tests/test_default_registry.py`; all 4 quality gates passing (499 tests).
- **search-tool** (2026-12-17): Added `SEARCH_SCHEMA`, `SearchHit`, `parse_response`, and `make_search_tool` in `src/assistant/tools/search.py` (Tavily Search API) and offline tests in `tests/test_search.py`; all 4 quality gates passing (466 tests).
