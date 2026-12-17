# Current Feature

## Status
Not Started

## Goals
<!-- Populated by /feature load -->

## Notes
<!-- Populated by /feature load -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **question-set** (2026-12-17): Added `docs/questions.md` (3 synthetic multi-hop questions: `kerala-cities`, `older-landmark`, `failure-path`), canned Tavily search JSON and HTML fixtures in `tests/fixtures/questions/`, and parametrized offline replay tests in `tests/test_questions.py`; all 4 quality gates passing (589 tests).
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
- **research-system-prompt** (2026-12-17): Replaced `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py` with the 7-point ReAct research prompt and added 5 offline tests in `tests/test_agent_prompt.py`; all 4 quality gates passing (524 tests).
- **loop-e2e-tests** (2026-12-17): Added 11 offline end-to-end ReAct loop test scenarios (13 cases) in `tests/test_agent_research.py` with canned Tavily search JSON and HTML page fixtures using `build_default_registry`, `FakeLLM`, and `make_client`; all 4 quality gates passing (518 tests).
