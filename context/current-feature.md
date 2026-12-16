# Current Feature

## Status
Not Started

## Goals
<!-- Define measurable criteria and deliverables for the current feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **observation-truncation** (2026-12-16): Added `truncate_observation` and `max_observation_chars` guard to `src/assistant/agent.py` with `WARNING` log on truncation, plus `tests/test_agent_truncation.py`; all 4 quality gates passing (212 tests).
- **agent-loop-guards** (2026-12-16): Added `max_iterations` parameter and validation to `Agent`, dispatch-boundary `ToolError` conversion to `ToolResult(is_error=True)`, atomic history rollback on failure, `tests/test_agent_guards.py`, and updated conflicting tests in `test_agent_core.py` and `test_agent_dispatch.py`; all 4 quality gates passing (197 tests).
- **agent-tool-dispatch** (2026-12-16): Extended `src/assistant/agent.py` (`Agent` accepts optional `ToolRegistry`, dispatches `tool_requests` sequentially in `MAX_ITERATIONS` loop, raises `MaxIterationsError`), added `tests/test_agent_dispatch.py`, removed placeholder test from `tests/test_agent_core.py`; all 4 quality gates passing (184 tests).
- **tool-registry** (2026-12-16): Added `src/assistant/tools/__init__.py`, `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` and `types-jsonschema==4.26.0.20261006`; all 4 quality gates passing (167 tests).
- **agent-loop-core** (2026-12-16): Added `src/assistant/agent.py` (`Agent`, `DEFAULT_SYSTEM_PROMPT`, `history`, `reset`, `run` no-tool path) and `tests/test_agent_core.py`; all 4 quality gates passing (149 tests).
