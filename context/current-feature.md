# Current Feature: config-loading

## Status
In Progress

## Goals
Spec: `context/specs/config-loading.md` (S1-T3 · Sprint 1 Foundation · ~1.5h · branch `feature/config-loading`). Depends on S1-T1 `project-environment` and S1-T2 `error-hierarchy` (both done).

`config.py` loads secrets and settings from the environment (and `.env`), exposes the limits as named constants, and fails with a clear `ConfigError` when something is missing or invalid.

### Deliverables
1. `src/assistant/config.py`: constants, `Settings` dataclass, `load_settings()`.
2. `tests/test_config.py`: one module for `config.py`, offline, hermetic.
3. `.env.example` updated with all variable names (currently only `LLM_API_KEY`, `MODEL_NAME`).
4. `python-dotenv` pinned in `requirements.txt` (currently has no packages; pin an exact version).
5. Spec Deviations table filled in after implementation.

### Key Signatures
```python
# Defaults (starting values; tune in S5-T5)
MAX_ITERATIONS = 10
MAX_OBSERVATION_CHARS = 8000   # cap on any tool result entering the history
MAX_PAGE_CHARS = 6000          # cap on text returned by fetch
MAX_FETCH_BYTES = 1_000_000    # cap on bytes downloaded per page
MAX_REDIRECTS = 3
MAX_SEARCH_RESULTS = 5
LLM_TIMEOUT_SECONDS = 60.0
HTTP_TIMEOUT_SECONDS = 10.0

@dataclass(frozen=True)
class Settings:
    llm_api_key: str = field(repr=False)
    model_name: str
    search_api_key: str | None = field(default=None, repr=False)
    max_iterations: int = MAX_ITERATIONS
    max_observation_chars: int = MAX_OBSERVATION_CHARS
    max_page_chars: int = MAX_PAGE_CHARS
    max_fetch_bytes: int = MAX_FETCH_BYTES
    max_redirects: int = MAX_REDIRECTS
    max_search_results: int = MAX_SEARCH_RESULTS
    llm_timeout_seconds: float = LLM_TIMEOUT_SECONDS
    http_timeout_seconds: float = HTTP_TIMEOUT_SECONDS

def load_settings(env: Mapping[str, str] | None = None) -> Settings: ...
```
Note: `model_name` has no default and follows a field with `repr=False` only (no default), so field order is valid. `search_api_key` is the first defaulted field.

### Errors
`ConfigError` (from `assistant.errors`, subclass of `AssistantError`, already defined) for: a missing required variable, an invalid number, a failed cross-check. Surfaced to the **user** by `cli.py` (S4); never to the model. Messages name the variable and never print the value.

### Test Scenarios (Definition of Done)
Use a plain dict as `env`. No test reads a real `.env` or real key. No LLM involved, so no fake LLM client is needed here.
1. Minimal valid env (`LLM_API_KEY`, `MODEL_NAME`) returns default limits and `search_api_key is None`.
2. Each optional limit can be overridden and is parsed to the right type (ints vs floats).
3. Missing `LLM_API_KEY` or `MODEL_NAME` raises `ConfigError`; message names the variable.
4. Blank values count as missing (required) or unset (optional); blank `SEARCH_API_KEY` gives `None`.
5. Non-numeric, zero, negative, or non-integer values raise `ConfigError`; message does not contain the bad value.
6. `max_observation_chars < max_page_chars` raises `ConfigError`.
7. `repr(settings)` contains neither the LLM key nor the search key.
8. With `env=None`, values set via `monkeypatch.setenv` are read; `.env` loading is patched out (monkeypatch `load_dotenv` in `assistant.config`) or pointed at a temp file.

### Subtasks
- [ ] S1-T3.1 Define the constants and the `Settings` dataclass.
- [ ] S1-T3.2 Implement `load_settings()` with validation and `ConfigError`.
- [ ] S1-T3.3 Update `.env.example` and the spec with the final names; pin `python-dotenv`.
- [ ] S1-T3.4 Write the tests.

## Notes
### Behavior / design
- **Env variables** (provider-neutral): required `LLM_API_KEY`, `MODEL_NAME`. Optional `SEARCH_API_KEY` (name and whether it is required are confirmed in S2-T4). Optional overrides named like the constants: `MAX_ITERATIONS`, `MAX_OBSERVATION_CHARS`, `MAX_PAGE_CHARS`, `MAX_FETCH_BYTES`, `MAX_REDIRECTS`, `MAX_SEARCH_RESULTS`, `LLM_TIMEOUT_SECONDS`, `HTTP_TIMEOUT_SECONDS`.
- `load_settings(env=None)` calls `load_dotenv()` (does not override variables already set) and reads `os.environ`. With an explicit `env` mapping it reads **only** that mapping and never touches `.env`.
- Blank (empty or whitespace) values count as unset. `SEARCH_API_KEY` blank means `None`.
- Integer limits must be integers `>= 1`. Timeouts must be numbers `> 0`. Reject `nan`/`inf` for timeouts. A bad value raises `ConfigError` naming the variable but **never the value** (it could be a secret typed into the wrong field), so do not chain the original `ValueError` text into the message (use `from None`).
- Missing required variable message: `"Missing required setting LLM_API_KEY. Copy .env.example to .env and fill it in."`.
- Keys hidden from `repr` via `field(repr=False)`.
- Cross-check: `max_observation_chars >= max_page_chars`, else `ConfigError`.
- `MAX_PAGE_CHARS` is a fourth cap beyond the roadmap task; it names the middle of the three caps (bytes, page chars, observation chars) the roadmap risk table assumes.

### Module boundaries
- Imports: stdlib (`os`, `dataclasses`, `collections.abc.Mapping`), `dotenv.load_dotenv`, and `assistant.errors.ConfigError` only. `config.py` imports nothing else from `assistant`, so every other module can import it without cycles.
- Constants are module-level so other modules can use them as defaults. No `global` state. `load_settings` is called once, in `cli.py` (S4); library code receives `Settings` or the constants.
- No `print`, no logging of values. Secrets are never logged.
- Timeouts (`LLM_TIMEOUT_SECONDS`, `HTTP_TIMEOUT_SECONDS`) and limits defined here are consumed by `llm.py`, `tools/fetch.py`, `tools/search.py` and `agent.py` in later tasks.

### Out of scope
Logging configuration (S5-T3), per-provider settings such as a base URL (S2-T1 adds one only if needed), reading config files other than `.env`.

### Quality gates (all through `.venv`)
`.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`. Install the pinned `python-dotenv` into `.venv` via `requirements.txt` before running. Never run Python outside `.venv`.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **error-hierarchy** (2026-12-16): Added `src/assistant/errors.py` exception hierarchy (`AssistantError`, `ToolError`, `LLMError`, `MaxIterationsError`, `ConfigError`), `tests/test_errors.py`, and updated `context/coding-standards.md` diagram to `LLMTimeoutError`; all 4 quality gates passing.
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
