# Spec S1-T1: Project Environment

- **Task**: S1-T1 `project-environment` · Sprint 1 Foundation · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: None
- **Branch**: `feature/project-environment`

## Goal
A fresh clone builds a project-local `.venv`, installs the tools, and passes all four quality gates on an empty package skeleton. Every later task can then run the gates without setup work.

## Deliverables
1. `requirements.txt` and `requirements-dev.txt` (pinned)
2. `pyproject.toml` (build backend, ruff, mypy, pytest settings, `live` marker)
3. `src/assistant/__init__.py` (with `__version__`)
4. `tests/__init__.py` and `tests/test_package.py`
5. `.env.example` (placeholders only)
6. `.gitignore` check (already created; verify it covers everything below)
7. `README.md` "Setup" section with the working commands

## Behavior / Design Notes
- Commands come from [`code-build.md`](../code-build.md) sections 2 to 4. Everything runs through `.\.venv\Scripts\python.exe -m <tool>`. The global `python` is used once, for `python -m venv .venv`.
- **Add a dependency only when the task that first imports it needs it** (`ai-interaction.md`, "Code Changes"). So at this point:
  - `requirements-dev.txt`: `pytest`, `ruff`, `mypy`.
  - `requirements.txt`: only a comment line. `python-dotenv` arrives in S1-T3, `httpx` in S1-T5, `jsonschema` and `types-jsonschema` in S2-T2.
- **Pin exact versions** (`name==x.y.z`) using what `pip` installed on the day (`pip list`). Do not guess version numbers.
- `pyproject.toml`:
  - `[build-system]` with `setuptools`, `[project]` with `name = "react-research-agent"`, `version = "0.1.0"`, `requires-python = ">=3.10"`, and a `src` layout (`[tool.setuptools.packages.find] where = ["src"]`).
  - Tool settings exactly as in `code-build.md` section 4 (`select = ["E","F","I","B","UP","S","T20"]`, per-file ignores for `tests/**` and `cli.py`, `mypy strict`, `pythonpath = ["src"]`, `addopts = "-m 'not live'"`, `live` marker).
- **Why a smoke test**: `pytest` exits with code 5 when it collects no tests, which would fail the gate. `tests/test_package.py` imports `assistant` and checks `__version__` is a non-empty string, so the gate is green on an empty skeleton.
- `.env.example` holds placeholders only: `LLM_API_KEY=your-key-here`, `MODEL_NAME=your-model-name`. Search and limit variables are added by S1-T3 and S2-T4.
- `.gitignore` must contain `.venv/`, `.env`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`.
- Optional: if you want the knowledge graph, add `graphify` to `requirements-dev.txt` and install it into `.venv`. The `graphify-staleness` hook asks for a graph until `graphify-out/graph.json` exists. Skip this if you do not want it.

## Errors
Not applicable (configuration only). If a gate fails on the empty skeleton, fix the configuration, not the gate.

## Test Scenarios (Definition of Done)
1. `python -m venv .venv`, then both `pip install -r` commands and `pip install -e .`, succeed on a fresh clone.
2. `.\.venv\Scripts\python.exe -m pytest -q` passes (the smoke test runs; live tests are skipped).
3. `ruff check .`, `ruff format --check .` and `mypy src` all report nothing.
4. `import assistant` works from outside `src/` (editable install).
5. `git status` shows no `.venv/`, `.env` or cache directories as untracked.

## Subtasks
- [ ] S1-T1.1 Create `.venv` and the pinned requirements files.
- [ ] S1-T1.2 Add `pyproject.toml` and `src/assistant/__init__.py`; run `pip install -e .`.
- [ ] S1-T1.3 Add `.env.example`; confirm `.gitignore`.
- [ ] S1-T1.4 Run all four gates; record the commands that worked in `README.md`.

## Out of Scope
Any runtime dependency, `config.py`, CI, Docker, and `__main__.py` (S5-T3).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
