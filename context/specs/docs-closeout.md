# Spec S5-T6: Docs Close-Out

- **Task**: S5-T6 `docs-closeout` · Sprint 5 CLI, Questions & Delivery · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S5-T5 `live-traces`
- **Branch**: `feature/docs-closeout`

## Goal
Finish the project deliverables: the README notes on what failed and what was learned, context docs that match the real code, and a fresh-clone run proving everything works from nothing.

## Deliverables
1. `README.md`: setup, usage, and the "Notes: what failed / what I learned" section filled in
2. Updated `context/project-structure.md`, `context/code-build.md`, `context/project-overview.md` (Status), and the roadmap (open questions closed)
3. `context/current-feature.md` and `context/feature-history.md` up to date
4. A record of the fresh-clone check (commands and result) in the README or the PR description

## Behavior / Design Notes
- **README notes** cover the three things the project exists to teach (`project-overview.md`, "What you'll learn"):
  - *Reasoning traces:* what a Thought looks like in practice, steps where it was empty or unhelpful, and how reading traces found bugs.
  - *Stopping conditions:* how often the loop ended by answer vs. step limit, and what changed `MAX_ITERATIONS`.
  - *Handling tool errors:* which failures happened (empty search, 404, blocked URL, oversized page) and how the model recovered or did not.
  Plus: the search API choice and its limits, the prompt-injection and SSRF defenses and their known gaps (for example DNS rebinding, `display:none` text kept), and what to do differently next time. Link to the traces in `docs/traces/`.
- **Usage section:** the setup commands from `code-build.md` section 2, the run commands (with `--trace`), and the `.env` variables (names only, no values).
- **Sync the context docs with reality:** compare `project-structure.md` section 2 and 3 with `src/assistant/` (`list-components` skill helps); fix any file, import rule or command that changed during the build. Fix `code-build.md` commands and the `pyproject.toml` snippet if the real file differs. Update `project-overview.md` Status to complete and answer its two open questions with the decisions made. Remove closed items from the roadmap's Open Questions.
- **Tracker:** per `ai-interaction.md` workflow steps 10 and 11, mark the work done in `context/current-feature.md` and move older entries to `feature-history.md`.
- **Fresh-clone check** (in a new empty folder outside the project, PowerShell):
  1. `git clone <repo> check` and `cd check`;
  2. `python -m venv .venv` and the install commands from `code-build.md` section 2 (including `pip install -e .`);
  3. run the four gates through `.\.venv\Scripts\python.exe -m ...`;
  4. `git ls-files` shows no `.env`, `.venv/`, caches or keys.
  Delete the check folder afterward.
- Keep the stale `ai-interaction.md` wording (project 01 examples) on the list: fix it here if it was not fixed earlier. Never delete files without asking (project rule).

## Errors
Not applicable. A gate that fails on the fresh clone is a defect to fix before closing.

## Test Scenarios (Definition of Done)
1. `README.md` has setup, usage, and a Notes section that covers traces, stopping conditions and tool errors, with at least one real failure described.
2. `project-structure.md` matches the file tree (`git ls-files src tests` compared against section 2).
3. `project-overview.md` Status is updated and its open questions are answered.
4. Fresh clone: `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` all pass with a new `.venv`.
5. `git ls-files` contains no `.env`, `.venv/`, `__pycache__/` or key-like strings (search for the patterns used in S5-T5).
6. `current-feature.md` and `feature-history.md` reflect the finished work.

## Subtasks
- [ ] S5-T6.1 Write the README notes and usage section.
- [ ] S5-T6.2 Sync the context docs with the final code.
- [ ] S5-T6.3 Do a fresh-clone run of setup and the gates.

## Out of Scope
Adding CI (optional and later per `code-build.md`), new features, and cleanup of unrelated modules.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Close the roadmap's open questions | Closed 8 of 10; kept Q5 (legacy task numbers, mapping unconfirmed) and Q10 (optional CI, not added) | They are still undecided, and CI is out of scope for this task |
| D2 | `code-build.md` `pyproject.toml` snippet "if the real file differs" | Replaced the suggested snippet with the real file (adds `[build-system]`, `[project]`, `ruff format` exclude, `--strict-markers`, `T201` for `cli.py`) | The suggested snippet had drifted (`T20` ignore on `cli.py` does not match the rule ruff reports, `T201`) |
| D3 | README env vars "names only" | First draft listed `LLM_BASE_URL`, `LLM_MODEL`, `TAVILY_API_KEY`; corrected to `LLM_API_KEY`, `MODEL_NAME`, `SEARCH_API_KEY` plus the optional limits | Found in review: the first names did not exist in `config.py` or `.env.example` |
