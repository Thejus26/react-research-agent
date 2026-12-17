# Current Feature

## Status
Not Started

## Goals
<!-- Measurable criteria and deliverables for the active feature. -->

## Notes
<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements. -->

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **docs-closeout** (2026-12-17): Updated `README.md` with setup, CLI usage, and filled "Notes: what failed / what I learned"; synced `context/project-overview.md`, `context/project-structure.md`, and `context/current-feature.md`; verified all 4 quality gates (614 tests) and `git ls-files` hygiene.
- **live-traces** (2026-12-17): Ran all 3 questions in `docs/questions.md` live against `openai/gpt-oss-120b` (Groq free tier); 2 of 3 questions passed after the `Retry-After` (`487f8dc`) and `EmptyReplyError` (`1a18966`) fixes (`older-landmark`, `kerala-cities`), while `failure-path` hit `MAX_ITERATIONS=10`. Saved traces in `docs/traces/`, verified 0 secrets, documented findings in `docs/trace-review.md`, and updated `docs/questions.md`; all 4 quality gates passing (614 tests).
- **question-set** (2026-12-17): Added `docs/questions.md` (3 synthetic multi-hop questions: `kerala-cities`, `older-landmark`, `failure-path`), canned Tavily search JSON and HTML fixtures in `tests/fixtures/questions/`, and parametrized offline replay tests in `tests/test_questions.py`; all 4 quality gates passing (589 tests).
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
