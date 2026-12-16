# Current Feature

## Status
Not Started

## Goals
<!-- Define measurable criteria and deliverables for the feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **live-llm-smoke-test** (2026-12-16): Added opt-in `@pytest.mark.live` smoke tests (`test_live_llm_returns_text`, `test_live_llm_returns_tool_request`) in `tests/test_live_llm.py`, verified live run against `openai/gpt-oss-120b` (2 passed), and recorded the run in `README.md`; all 4 quality gates passing (299 tests).
- **search-api-decision** (2026-12-16): Chose Tavily Search API in `docs/search-api.md`, added `context/research/search-api-choice.md`, `tests/fixtures/search_sample.json` & `search_empty.json`, and updated `.env.example`, `config-loading.md`, `project-overview.md`, and `spec-roadmap.md`; all 4 quality gates passing (297 tests).
- **text-cleaning** (2026-12-16): Added `clean_text` and `truncation_marker` in `src/assistant/tools/_text.py` and `tests/test_text.py` (14 tests); all 4 quality gates passing (297 tests).
- **loop-logging** (2026-12-16): Added structured `tool_call` logging and `_summarize_arguments` in `src/assistant/tools/registry.py`, `react_step` / `react_thought` / `llm_error` logging in `src/assistant/agent.py`, and `tests/test_logging.py`; all 4 quality gates passing (244 tests).
- **reasoning-trace** (2026-12-16): Added `Agent.trace`, per-step `TraceStep` recording in `src/assistant/agent.py`, `MaxIterationsError.trace` attachment, and `tests/test_agent_trace.py`; all 4 quality gates passing (228 tests).
