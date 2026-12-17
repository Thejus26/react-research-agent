# Current Feature: docs-closeout

## Status
In Progress

## Goals
Spec: `context/specs/docs-closeout.md` (S5-T6, branch `feature/docs-closeout`). Depends on `live-traces` (merged to `main`, but see the evidence gap in Notes). Docs-only task; no `src/` changes expected, and any gate that fails on the fresh clone is a defect to fix before closing.

### Deliverables
1. `README.md` (now 33 lines: Goal, You'll learn, Setup, a short "Notes" stub): setup, usage (`--trace`, `--save-trace`, `-v`; `.env` variable names only, no values) and the filled "Notes: what failed / what I learned" section.
2. Updated `context/project-structure.md` (184 lines), `context/code-build.md` (138 lines), `context/project-overview.md` (Status is still "Not started"; answer its two open questions) and the roadmap's Open Questions (closed items removed).
3. `context/current-feature.md` and `context/feature-history.md` up to date (workflow steps 10 and 11 in `ai-interaction.md`; keep the 3-5 newest entries here, archive older ones).
4. A record of the fresh-clone check (commands and result) in the README or the PR description.

### README notes: required content (real material to use)
- **Reasoning traces:** `Thought: (none)` on every tool step in every live run with `openai/gpt-oss-120b`, although the prompt asks for reasoning before each call; reading traces found the 429 backoff problem and the empty-answer bug.
- **Stopping conditions:** live outcomes by run: answer (`older-landmark`, `kerala-cities`), empty answer (run 9, fixed), step limit at 10 (`failure-path` after the fix), and 6 runs that died on a rate limit before the fix. `MAX_ITERATIONS` was not changed; the caps were not the cause (run 5 halved them, still 429).
- **Handling tool errors:** HTTP 403 and 404 on `fetch` recovered by changing query or page; the planned empty search never occurred live; one transient `ConnectError` retried. Not seen live: blocked URL, oversized page (offline tests only).
- **Two production fixes found by live runs:** `Retry-After` on 429 (`487f8dc`) and `EmptyReplyError` (`1a18966`, not reproduced live).
- **Also write:** search API choice and limits (Tavily, `docs/search-api.md`), prompt-injection and SSRF defences and known gaps (DNS rebinding, `display:none` text kept), what to do differently, and links to `docs/trace-review.md` and `docs/traces/`.

### Key facts for the sync (verified from the repo)
- `git ls-files src`: `__init__`, `__main__`, `agent`, `cli`, `config`, `errors`, `llm`, `logtext`, `models`, `trace`, `tools/{__init__,_html,_text,_urlguard,fetch,registry,search}`. Compare with `project-structure.md` sections 2-3 (`logtext.py` is probably missing there). 65 tracked files under `src/` and `tests/`.
- Quality gates: `-m pytest -q` (614 passed, 2 deselected), `-m ruff check .`, `-m ruff format --check .`, `-m mypy src` (all via `.venv`).
- Open question already answered in `project-overview.md`: search API = Tavily. Still open there: how to limit page content passed to the model (answer: `MAX_PAGE_CHARS` 6000, `MAX_OBSERVATION_CHARS` 8000, `MAX_FETCH_BYTES` 1_000_000; live evidence showed they were not the bottleneck).
- `ai-interaction.md` may still use project-01 examples (fix here if not fixed earlier). Never delete files without asking (project rule).

### Errors
None new. Test Scenarios (Definition of Done): (1) README has setup, usage and a Notes section covering traces, stopping conditions and tool errors, with at least one real failure; (2) `project-structure.md` matches `git ls-files src tests`; (3) `project-overview.md` Status updated and open questions answered; (4) fresh clone passes all four gates with a new `.venv` (`pip install -e .`); (5) `git ls-files` has no `.env`, `.venv/`, `__pycache__/` or key-like strings; (6) `current-feature.md` and `feature-history.md` reflect the finished work.

- **Step 0, evidence gap (resolved):** commit `800fa22` added the remaining traces and force-added the 5 `.log` files, so all 13 files in `docs/traces/` are tracked and a fresh clone has what `docs/trace-review.md` links to. The `.log` files stay ignored by the global `*.log` rule, so any new log needs `git add -f`.
- The `live-traces` History entry was corrected to the final outcome: 2 of 3 questions passed after the two fixes, `failure-path` did not.
- The `live-traces` entry in `## History` below reads "all 4 runs hit `RateLimitError`", which predates the fixes; it should say 2 of 3 questions passed after the two fixes (`older-landmark`, `kerala-cities`), `failure-path` did not.
- Subtasks: S5-T6.1 README notes and usage; S5-T6.2 sync context docs; S5-T6.3 fresh-clone run of setup and gates (new empty folder outside the project; delete it afterwards, and ask before deleting anything else).
- Fresh clone: `git clone <repo> check`, `python -m venv .venv` (the one allowed global-python use), install per `code-build.md` section 2, four gates via `.\.venv\Scripts\python.exe -m ...`, then `git ls-files` check. Clone from the repo's remote or local path; uncommitted files will not be in it, so commit first.
- Out of scope: CI, new features, cleanup of unrelated modules. The follow-ups from `docs/trace-review.md` (give-up behaviour on unanswerable questions, repeat-call guard, reasoning text, citation markers) go into the README "what to do differently", not into code.
- After implementation, fill the Deviations table in `context/specs/docs-closeout.md`.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **live-traces** (2026-12-17): Ran all 3 questions in `docs/questions.md` live against `openai/gpt-oss-120b` (Groq free tier); 2 of 3 questions passed after the `Retry-After` (`487f8dc`) and `EmptyReplyError` (`1a18966`) fixes (`older-landmark`, `kerala-cities`), while `failure-path` hit `MAX_ITERATIONS=10`. Saved traces in `docs/traces/`, verified 0 secrets, documented findings in `docs/trace-review.md`, and updated `docs/questions.md`; all 4 quality gates passing (614 tests).
- **question-set** (2026-12-17): Added `docs/questions.md` (3 synthetic multi-hop questions: `kerala-cities`, `older-landmark`, `failure-path`), canned Tavily search JSON and HTML fixtures in `tests/fixtures/questions/`, and parametrized offline replay tests in `tests/test_questions.py`; all 4 quality gates passing (589 tests).
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
- **research-system-prompt** (2026-12-17): Replaced `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py` with the 7-point ReAct research prompt and added 5 offline tests in `tests/test_agent_prompt.py`; all 4 quality gates passing (524 tests).
