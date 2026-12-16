# Current Feature: test-harness

## Status
In Progress

## Goals
Spec: `context/specs/test-harness.md` (S1-T5, Sprint 1, ~2h). Branch: `feature/test-harness`. Depends on S1-T4 `shared-models` (done).

Scripted fakes and helpers used by every later test: a fake LLM, a history validator, a mock HTTP client, and a guard that blocks real network access in default tests.

### Deliverables
1. `tests/fakes.py` - `LLMCall`, `FakeLLM`, response builders, `assert_history_valid`, HTTP helpers
2. `tests/conftest.py` - autouse network-block fixture + call-id counter reset
3. `tests/test_fakes.py` - harness tests
4. `httpx` pinned in `requirements.txt` (first runtime import of it; PyPI latest is 0.29.0, 0.28.1 is the previous stable - pick one and pin exactly, then `pip install -r requirements.txt` in `.venv`)

### Key Signatures
Existing types (`src/assistant/models.py`, all frozen dataclasses): `ToolRequest(id, name, arguments)`, `ToolResult(tool_call_id, name, content, is_error=False)`, `Message(role, content="", tool_requests=(), tool_result=None)` with `Message.user/assistant/tool`, `ToolSchema(name, description, parameters)`, `LLMResponse(text="", tool_requests=(), stop_reason=None)`.

```python
@dataclass(frozen=True)
class LLMCall:                       # one recorded call to FakeLLM.send
    messages: tuple[Message, ...]    # a snapshot, not the live list
    tools: tuple[ToolSchema, ...]
    system: str

class FakeLLM:
    calls: list[LLMCall]
    def __init__(self, script: Iterable[LLMResponse | Exception]) -> None: ...
    def send(self, messages: Sequence[Message], *, tools: Sequence[ToolSchema] = (),
             system: str = "") -> LLMResponse: ...

# Response builders
def final_answer(text: str) -> LLMResponse: ...
def tool_call(name: str, arguments: Any, *, thought: str = "", call_id: str | None = None) -> LLMResponse: ...
def tool_calls(*requests: ToolRequest, thought: str = "") -> LLMResponse: ...   # several in one turn
def request(name: str, arguments: Any, call_id: str | None = None) -> ToolRequest: ...

def assert_history_valid(messages: Sequence[Message]) -> None: ...

# HTTP
Route = httpx.Response | Callable[[httpx.Request], httpx.Response]
def make_transport(routes: Mapping[tuple[str, str], Route]) -> httpx.MockTransport: ...
def make_client(routes: Mapping[tuple[str, str], Route], **kwargs: Any) -> httpx.Client: ...
```

### Errors
Helpers raise plain `AssertionError` (not `AssistantError`) for: script exhausted (`"FakeLLM script exhausted"`), invalid history (message names the id/position), unexpected request (`"unexpected request: GET https://..."`). Scripted `Exception` items are raised from `send` as-is (e.g. `APIError`, `LLMTimeoutError` from `assistant.errors`). Helpers never swallow exceptions.

### Test Scenarios (Definition of Done)
1. `FakeLLM` returns scripted responses in order and records each call's `messages`, `tools`, `system`.
2. Recorded `messages` do not change when the caller appends to its list afterward.
3. An `Exception` in the script is raised from `send`; a call past the end raises `AssertionError`.
4. `tool_call` builds a response with one request and a generated id; `tool_calls` builds several in one response.
5. `assert_history_valid` passes for: user, assistant (no tools); user, assistant (two requests), two tool results in order, assistant.
6. `assert_history_valid` fails (`pytest.raises(AssertionError)`) for: a request with no result; a wrong id; two results in the wrong order; a stray tool message.
7. `make_client` serves a canned `httpx.Response`; a callable route can inspect the request; an unknown URL raises `AssertionError`.
8. Network-block fixture: opening a socket to a public host in a normal test raises `RuntimeError`.

### Subtasks
- [ ] S1-T5.1 Write `FakeLLM` and the response builders.
- [ ] S1-T5.2 Write `assert_history_valid`.
- [ ] S1-T5.3 Write the `MockTransport` helpers and the `conftest.py` fixtures.
- [ ] S1-T5.4 Write `tests/test_fakes.py`.

## Notes
- **Snapshot, not live ref**: `FakeLLM.send` stores `tuple(messages)` per call. The real agent keeps appending to one list (`agent-loop-core.md` test 3 inspects `fake.calls[1].messages`).
- **Exceptions in script** are raised instead of returned; a call after the script ends raises `AssertionError("FakeLLM script exhausted")`.
- **Call ids**: `tool_call`/`tool_calls`/`request` generate `call_1`, `call_2`, ... from a module-level counter when no id is given; `conftest.py` resets it before each test (autouse) so tests are deterministic.
- **`assert_history_valid`** checks across the whole list: each assistant message with `tool_requests` is followed immediately by one `tool` message per request; `tool_call_id`s match request ids in the same order; no `tool` message without a preceding request and none repeated; the list does not end between a request and its results. `AssertionError` message says which id/position is wrong.
- **`make_transport`**: keys are `(METHOD, url)`. Unmatched request raises `AssertionError("unexpected request: GET https://...")`. Key matches the URL without query unless the key contains `?`.
- **Network guard** (`conftest.py`, autouse): patch `socket.socket.connect` and `socket.getaddrinfo` to raise `RuntimeError("network access is blocked in tests")`, except for tests marked `live`. `live` marker already registered in `pyproject.toml` (`addopts = "-m 'not live' --strict-markers"`). Use `monkeypatch` so patches are undone per test.
- **Boundaries**: test-only code; lives under `tests/` and imports `assistant.models` (pythonpath = `src`). `tests/` has an `__init__.py`, so import as `from tests.fakes import ...` or `from .fakes import ...` - check how existing tests import before choosing; keep it consistent for later specs.
- **Standards**: type hints on all signatures, one-line docstrings on public items, ruff line length 100, mypy runs on `src` only. No real LLM/network; any optional live test must be `@pytest.mark.live`.
- **Out of scope**: module-specific fixtures, canned search/HTML payloads (S4-T6), the real LLM client.
- **Deviations table**: record in `context/specs/test-harness.md` after implementation if anything differs.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **shared-models** (2026-12-16): Added `src/assistant/models.py` (stdlib-only immutable dataclasses `ToolRequest`, `ToolResult`, `Message`, `ToolSchema`, `LLMResponse`, `TraceStep` with `ValueError` validation) and `tests/test_models.py`; all 4 quality gates passing (63 tests).
- **config-loading** (2026-12-16): Added `src/assistant/config.py` (`Settings`, `load_settings()`, default constants), `tests/test_config.py`, pinned `python-dotenv==1.2.4` in `requirements.txt`, and updated `.env.example`; all 4 quality gates passing (37 tests).
- **error-hierarchy** (2026-12-16): Added `src/assistant/errors.py` exception hierarchy (`AssistantError`, `ToolError`, `LLMError`, `MaxIterationsError`, `ConfigError`), `tests/test_errors.py`, and updated `context/coding-standards.md` diagram to `LLMTimeoutError`; all 4 quality gates passing.
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
