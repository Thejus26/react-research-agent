# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **default-registry** (2026-12-17): Added `build_default_registry` in `src/assistant/tools/__init__.py` wiring `search` and `fetch` with a shared `httpx.Client` and fail-fast `ConfigError` on missing `SEARCH_API_KEY`, plus 6 offline tests in `tests/test_default_registry.py`; all 4 quality gates passing (499 tests).
- **search-tool** (2026-12-17): Added `SEARCH_SCHEMA`, `SearchHit`, `parse_response`, and `make_search_tool` in `src/assistant/tools/search.py` (Tavily Search API) and offline tests in `tests/test_search.py`; all 4 quality gates passing (466 tests).
- **fetch-tool** (2026-12-17): Added `FETCH_SCHEMA` and `make_fetch_tool` in `src/assistant/tools/fetch.py` with SSRF/redirect/byte/char guards and offline tests in `tests/test_fetch.py`; all 4 quality gates passing (442 tests).
- **html-to-text** (2026-12-17): Added `ExtractedPage` and `extract_text` in `src/assistant/tools/_html.py` using stdlib `html.parser.HTMLParser` and unit tests in `tests/test_html.py`; all 4 quality gates passing (391 tests).
- **url-guard** (2026-12-17): Added `default_resolver` and `check_url` SSRF guard in `src/assistant/tools/_urlguard.py` and hostile-URL unit tests in `tests/test_urlguard.py`; all 4 quality gates passing (332 tests).
