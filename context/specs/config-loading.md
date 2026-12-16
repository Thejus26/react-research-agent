# Spec S1-T3: Config Loading

- **Task**: S1-T3 `config-loading` · Sprint 1 Foundation · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T1 `project-environment`, S1-T2 `error-hierarchy`
- **Branch**: `feature/config-loading`

> This is the spec that `code-build.md` refers to as `specs/config-loading.md`. S2-T4 (search API) adds the final search variable name here.

## Goal
`config.py` loads secrets and settings from the environment (and `.env`), exposes the limits as named constants, and fails with a clear `ConfigError` when something is missing or invalid.

## Deliverables
1. `src/assistant/config.py`
2. `tests/test_config.py`
3. `.env.example` updated with all variable names
4. `python-dotenv` pinned in `requirements.txt`

## Key Signatures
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

## Behavior / Design Notes
- **Provider (chosen in S2-T1)**: Groq, via its OpenAI-compatible Chat Completions API (`docs/tool-use-message-format.md`). `LLM_API_KEY` is a Groq key and `MODEL_NAME` a Groq model id (default suggestion `llama-3.3-70b-versatile`). The endpoint is fixed in `llm.py`, so **no base-URL setting was added** and `Settings` is unchanged.
- **Environment variables** (provider-neutral names): required `LLM_API_KEY`, `MODEL_NAME`. `SEARCH_API_KEY` is optional in `Settings` at config-load time, and required for live `search` tool execution (Tavily Search API; see `docs/search-api.md`). Optional overrides named like the constants: `MAX_ITERATIONS`, `MAX_OBSERVATION_CHARS`, `MAX_PAGE_CHARS`, `MAX_FETCH_BYTES`, `MAX_REDIRECTS`, `MAX_SEARCH_RESULTS`, `LLM_TIMEOUT_SECONDS`, `HTTP_TIMEOUT_SECONDS`.
- `load_settings(env=None)` calls `load_dotenv()` (which does not override variables already set) and reads `os.environ`. With an explicit `env` mapping it reads **only** that mapping and never touches `.env`, so tests are hermetic.
- Blank values count as unset. `SEARCH_API_KEY` blank means `None`.
- Integer limits must be integers `>= 1`. Timeouts must be numbers `> 0`. A bad value raises `ConfigError` that names the variable but **never prints the value** (it could be a secret typed into the wrong field).
- Missing required variable: `"Missing required setting LLM_API_KEY. Copy .env.example to .env and fill it in."`.
- Keys are hidden from `repr` (`field(repr=False)`), so an accidental `print(settings)` or log line does not leak them.
- Cross-check: `max_observation_chars` must be `>= max_page_chars`, otherwise `fetch` output would always be cut again by the loop. Violating this raises `ConfigError`.
- `MAX_PAGE_CHARS` is a fourth cap beyond those listed in the roadmap task. The roadmap risk table already assumes three caps (bytes, page characters, observation characters); this names the middle one.
- Constants are module-level so other modules can use them as defaults. No `global` state, and `load_settings` is called once, in `cli.py`.

## Errors
`ConfigError` for a missing required variable, an invalid number, or a failed cross-check.

## Test Scenarios (Definition of Done)
Use a plain dict as `env`. No test reads a real `.env` or real key.
1. Minimal valid env (`LLM_API_KEY`, `MODEL_NAME`) returns the default limits and `search_api_key is None`.
2. Each optional limit can be overridden and is parsed to the right type.
3. Missing `LLM_API_KEY` or `MODEL_NAME` raises `ConfigError`, and the message names the variable.
4. Blank values count as missing (required) or unset (optional).
5. Non-numeric, zero, negative, or non-integer values raise `ConfigError`; the message does not contain the bad value.
6. `max_observation_chars < max_page_chars` raises `ConfigError`.
7. `repr(settings)` does not contain either key.
8. With `env=None`, values set via `monkeypatch.setenv` are read (and `.env` loading is patched out or pointed at a temp file).

## Subtasks
- [ ] S1-T3.1 Define the constants and the `Settings` dataclass.
- [ ] S1-T3.2 Implement `load_settings()` with validation and `ConfigError`.
- [ ] S1-T3.3 Update `.env.example` and this spec with the final names; pin `python-dotenv`.
- [ ] S1-T3.4 Write the tests.

## Out of Scope
Logging configuration (S5-T3), per-provider settings such as a base URL (S2-T1 adds one only if the provider needs it), and reading config files other than `.env`.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
