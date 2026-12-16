# Current Feature

## Status
Not Started

## Goals
<!-- Define measurable criteria and deliverables -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **agent-tool-dispatch** (2026-12-16): Extended `src/assistant/agent.py` (`Agent` accepts optional `ToolRegistry`, dispatches `tool_requests` sequentially in `MAX_ITERATIONS` loop, raises `MaxIterationsError`), added `tests/test_agent_dispatch.py`, removed placeholder test from `tests/test_agent_core.py`; all 4 quality gates passing (184 tests).
- **tool-registry** (2026-12-16): Added `src/assistant/tools/__init__.py`, `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` and `types-jsonschema==4.26.0.20261006`; all 4 quality gates passing (167 tests).
- **agent-loop-core** (2026-12-16): Added `src/assistant/agent.py` (`Agent`, `DEFAULT_SYSTEM_PROMPT`, `history`, `reset`, `run` no-tool path) and `tests/test_agent_core.py`; all 4 quality gates passing (149 tests).
- **llm-client** (2026-12-16): Added `src/assistant/llm.py` (`LLMClient`, `GroqClient`, `RetryingLLMClient`, `build_llm_client`), `docs/tool-use-message-format.md`, and `tests/test_llm_client.py`; all 4 quality gates passing (103 tests).
- **test-harness** (2026-12-16): Added `tests/fakes.py` (`LLMCall`, `FakeLLM`, response builders, `assert_history_valid`, `make_transport`, `make_client`), `tests/conftest.py` (autouse network-block and call-id reset fixtures), `tests/test_fakes.py`, and pinned `httpx==0.28.1` in `requirements.txt`; all 4 quality gates passing (88 tests).
