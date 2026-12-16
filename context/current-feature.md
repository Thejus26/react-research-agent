# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **test-harness** (2026-12-16): Added `tests/fakes.py` (`LLMCall`, `FakeLLM`, response builders, `assert_history_valid`, `make_transport`, `make_client`), `tests/conftest.py` (autouse network-block and call-id reset fixtures), `tests/test_fakes.py`, and pinned `httpx==0.28.1` in `requirements.txt`; all 4 quality gates passing (88 tests).
- **shared-models** (2026-12-16): Added `src/assistant/models.py` (stdlib-only immutable dataclasses `ToolRequest`, `ToolResult`, `Message`, `ToolSchema`, `LLMResponse`, `TraceStep` with `ValueError` validation) and `tests/test_models.py`; all 4 quality gates passing (63 tests).
- **config-loading** (2026-12-16): Added `src/assistant/config.py` (`Settings`, `load_settings()`, default constants), `tests/test_config.py`, pinned `python-dotenv==1.2.4` in `requirements.txt`, and updated `.env.example`; all 4 quality gates passing (37 tests).
- **error-hierarchy** (2026-12-16): Added `src/assistant/errors.py` exception hierarchy (`AssistantError`, `ToolError`, `LLMError`, `MaxIterationsError`, `ConfigError`), `tests/test_errors.py`, and updated `context/coding-standards.md` diagram to `LLMTimeoutError`; all 4 quality gates passing.
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
