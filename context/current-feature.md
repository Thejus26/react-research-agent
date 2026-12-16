# Current Feature: live-llm-smoke-test

## Status
In Progress

## Goals
Spec: `context/specs/live-llm-smoke-test.md` (S2-T5, Sprint 2, depends on S2-T1 `llm-client`, branch `feature/live-llm-smoke-test`).

One opt-in test that proves the real LLM client works against the real provider. It never runs in the default `pytest -q`.

### Deliverables
1. `tests/test_live_llm.py` (new), with tests marked `@pytest.mark.live`.
2. A line in `README.md` under "Notes: what failed / what I learned": model name, date and result of the first successful run.

### Key Signatures
Existing (do not change):
```python
# src/assistant/config.py
def load_settings(env: Mapping[str, str] | None = None) -> Settings   # load_dotenv(), raises ConfigError if LLM_API_KEY / MODEL_NAME missing
# src/assistant/llm.py
def build_llm_client(settings: Settings) -> LLMClient                  # RetryingLLMClient(GroqClient(settings))
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], *, tools: Sequence[ToolSchema] = (), system: str = "") -> LLMResponse: ...
# src/assistant/models.py
Message.user(text) ; ToolSchema(name, description, parameters: dict with "type": "object")
LLMResponse(text: str = "", tool_requests: tuple[ToolRequest, ...] = (), stop_reason: str | None)
ToolRequest(id, name, arguments)
```
New:
```python
@pytest.mark.live
def test_live_llm_returns_text() -> None: ...

@pytest.mark.live   # optional, recommended
def test_live_llm_returns_tool_request() -> None: ...
```

### Errors
Not applicable. A real failure surfaces as the `LLMError` subclass raised by the client (the point of the test). Failures must show the error class and status code only.

### Test Scenarios (Definition of Done)
1. `pytest -q` collects zero live tests and reports them as deselected.
2. `pytest -q -m live` without a key shows the test as skipped, with a clear reason.
3. `pytest -q -m live` with a real key passes.
4. Neither run prints the key (check the captured output once).

### Subtasks
- [x] S2-T5.1 Write the live test with a skip when no key is set.
- [x] S2-T5.2 Run it once; note the model name and date in the README notes.

## Notes
### Behavior / design
- Marker `live` is already registered in `pyproject.toml` (`addopts = "-m 'not live' --strict-markers"`), so no config change is needed.
- `tests/conftest.py` already has `is_live(node)`, and its network-block fixture skips blocking for tests marked `live`, so these tests can use the network.
- Settings: call `load_settings()` (reads `.env`). If `LLM_API_KEY` is missing, `pytest.skip("LLM_API_KEY not set")`. Note `load_settings()` raises `ConfigError` when `LLM_API_KEY` or `MODEL_NAME` is missing, so catch `ConfigError` and skip with a clear reason that names the variable (never the value).
- Build the client with `build_llm_client(settings)` and send one tiny request, e.g. `Message.user("Reply with one short word.")`, no tools.
- Assert only `response.text.strip()` is non-empty. Do not assert exact wording.
- Optional second test (same marker): send one trivial `ToolSchema` and a prompt that asks the model to use it. Assert `len(response.tool_requests) == 1` and the name matches. This checks tool-use parsing before S3.
- Never print or log the key, headers or request body. Do not assert on or echo `settings`.

### Boundaries
- Test-only change plus one README line. No edits to `src/`.
- Imports: `assistant.config`, `assistant.llm`, `assistant.models` only. No agent loop, no registry.
- Timeouts come from `Settings.llm_timeout_seconds`; the client already applies them and bounded retries.
- Running with a real key (S2-T5.2) is the user's call: it needs `LLM_API_KEY` in `.env` and makes a real, billable request. Confirm before running it.
- Out of scope: live search or fetch tests (S5-T5), cost tracking, running live tests in CI.

### Deviations
None yet. Record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **search-api-decision** (2026-12-16): Chose Tavily Search API in `docs/search-api.md`, added `context/research/search-api-choice.md`, `tests/fixtures/search_sample.json` & `search_empty.json`, and updated `.env.example`, `config-loading.md`, `project-overview.md`, and `spec-roadmap.md`; all 4 quality gates passing (297 tests).
- **text-cleaning** (2026-12-16): Added `clean_text` and `truncation_marker` in `src/assistant/tools/_text.py` and `tests/test_text.py` (14 tests); all 4 quality gates passing (297 tests).
- **loop-logging** (2026-12-16): Added structured `tool_call` logging and `_summarize_arguments` in `src/assistant/tools/registry.py`, `react_step` / `react_thought` / `llm_error` logging in `src/assistant/agent.py`, and `tests/test_logging.py`; all 4 quality gates passing (244 tests).
- **reasoning-trace** (2026-12-16): Added `Agent.trace`, per-step `TraceStep` recording in `src/assistant/agent.py`, `MaxIterationsError.trace` attachment, and `tests/test_agent_trace.py`; all 4 quality gates passing (228 tests).
- **observation-truncation** (2026-12-16): Added `truncate_observation` and `max_observation_chars` guard to `src/assistant/agent.py` with `WARNING` log on truncation, plus `tests/test_agent_truncation.py`; all 4 quality gates passing (212 tests).
