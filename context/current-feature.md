# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **text-cleaning** (2026-12-16): Added `clean_text` and `truncation_marker` in `src/assistant/tools/_text.py` and `tests/test_text.py` (14 tests); all 4 quality gates passing (297 tests).
- **loop-logging** (2026-12-16): Added structured `tool_call` logging and `_summarize_arguments` in `src/assistant/tools/registry.py`, `react_step` / `react_thought` / `llm_error` logging in `src/assistant/agent.py`, and `tests/test_logging.py`; all 4 quality gates passing (244 tests).
- **reasoning-trace** (2026-12-16): Added `Agent.trace`, per-step `TraceStep` recording in `src/assistant/agent.py`, `MaxIterationsError.trace` attachment, and `tests/test_agent_trace.py`; all 4 quality gates passing (228 tests).
- **observation-truncation** (2026-12-16): Added `truncate_observation` and `max_observation_chars` guard to `src/assistant/agent.py` with `WARNING` log on truncation, plus `tests/test_agent_truncation.py`; all 4 quality gates passing (212 tests).
- **agent-loop-guards** (2026-12-16): Added `max_iterations` parameter and validation to `Agent`, dispatch-boundary `ToolError` conversion to `ToolResult(is_error=True)`, atomic history rollback on failure, `tests/test_agent_guards.py`, and updated conflicting tests in `test_agent_core.py` and `test_agent_dispatch.py`; all 4 quality gates passing (197 tests).
