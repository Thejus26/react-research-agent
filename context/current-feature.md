# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **tool-registry** (2026-12-16): Added `src/assistant/tools/__init__.py`, `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` and `types-jsonschema==4.26.0.20261006`; all 4 quality gates passing (167 tests).
- **agent-loop-core** (2026-12-16): Added `src/assistant/agent.py` (`Agent`, `DEFAULT_SYSTEM_PROMPT`, `history`, `reset`, `run` no-tool path) and `tests/test_agent_core.py`; all 4 quality gates passing (149 tests).
- **llm-client** (2026-12-16): Added `src/assistant/llm.py` (`LLMClient`, `GroqClient`, `RetryingLLMClient`, `build_llm_client`), `docs/tool-use-message-format.md`, and `tests/test_llm_client.py`; all 4 quality gates passing (103 tests).
- **test-harness** (2026-12-16): Added `tests/fakes.py` (`LLMCall`, `FakeLLM`, response builders, `assert_history_valid`, `make_transport`, `make_client`), `tests/conftest.py` (autouse network-block and call-id reset fixtures), `tests/test_fakes.py`, and pinned `httpx==0.28.1` in `requirements.txt`; all 4 quality gates passing (88 tests).
- **shared-models** (2026-12-16): Added `src/assistant/models.py` (stdlib-only immutable dataclasses `ToolRequest`, `ToolResult`, `Message`, `ToolSchema`, `LLMResponse`, `TraceStep` with `ValueError` validation) and `tests/test_models.py`; all 4 quality gates passing (63 tests).
