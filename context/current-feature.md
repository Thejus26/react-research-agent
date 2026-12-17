# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **fetch-tool** (2026-12-17): Added `FETCH_SCHEMA` and `make_fetch_tool` in `src/assistant/tools/fetch.py` with SSRF/redirect/byte/char guards and offline tests in `tests/test_fetch.py`; all 4 quality gates passing (442 tests).
- **html-to-text** (2026-12-17): Added `ExtractedPage` and `extract_text` in `src/assistant/tools/_html.py` using stdlib `html.parser.HTMLParser` and unit tests in `tests/test_html.py`; all 4 quality gates passing (391 tests).
- **url-guard** (2026-12-17): Added `default_resolver` and `check_url` SSRF guard in `src/assistant/tools/_urlguard.py` and hostile-URL unit tests in `tests/test_urlguard.py`; all 4 quality gates passing (332 tests).
- **live-llm-smoke-test** (2026-12-16): Added opt-in `@pytest.mark.live` smoke tests (`test_live_llm_returns_text`, `test_live_llm_returns_tool_request`) in `tests/test_live_llm.py`, verified live run against `openai/gpt-oss-120b` (2 passed), and recorded the run in `README.md`; all 4 quality gates passing (299 tests).
- **search-api-decision** (2026-12-16): Chose Tavily Search API in `docs/search-api.md`, added `context/research/search-api-choice.md`, `tests/fixtures/search_sample.json` & `search_empty.json`, and updated `.env.example`, `config-loading.md`, `project-overview.md`, and `spec-roadmap.md`; all 4 quality gates passing (297 tests).
