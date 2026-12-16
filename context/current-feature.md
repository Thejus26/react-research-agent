# Current Feature: llm-client

## Status
In Progress

## Goals
Spec: [`context/specs/llm-client.md`](specs/llm-client.md) (S2-T1, Sprint 2, ~3h). Branch: `feature/llm-client`.
Depends on (all done): error-hierarchy, config-loading, shared-models, test-harness.

**Goal**: the `LLMClient` protocol, a real HTTP client for the chosen provider, and a bounded retry wrapper, so the agent loop depends only on the protocol and tests swap in `FakeLLM`.

### Deliverables
1. `src/assistant/llm.py`: `LLMClient` (Protocol), `HttpLLMClient` (rename to the provider, e.g. `AnthropicClient`), `RetryingLLMClient`, `build_llm_client`.
2. `tests/test_llm_client.py`
3. `docs/tool-use-message-format.md`: research notes from S2-T1.1 (request and result shapes, stop reasons, error codes, source URLs, date). Produce via `/research`.
4. Provider choice recorded in `context/specs/config-loading.md` and `.env.example` (add a base-URL setting only if the provider needs one; that means a new `Settings` field, `load_settings` parsing, and a `test_config.py` case).

### Key Signatures
```python
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], *, tools: Sequence[ToolSchema] = (),
             system: str = "") -> LLMResponse: ...

class HttpLLMClient:                      # rename to the provider
    def __init__(self, settings: Settings, *, client: httpx.Client | None = None) -> None: ...
    def send(self, messages, *, tools=(), system="") -> LLMResponse: ...

class RetryingLLMClient:
    def __init__(self, inner: LLMClient, *, max_attempts: int = 3,
                 backoff_seconds: float = 1.0, sleep: Callable[[float], None] = time.sleep) -> None: ...
    def send(self, messages, *, tools=(), system="") -> LLMResponse: ...

def build_llm_client(settings: Settings) -> LLMClient:   # real client wrapped in the retry wrapper
```

### Existing types to build on (verified in code)
- `models.py`: `Message(role, content, tool_requests, tool_result)` with `Message.user/assistant/tool`; `ToolRequest(id, name, arguments: Any)`; `ToolResult(tool_call_id, name, content, is_error)`; `ToolSchema(name, description, parameters: dict)`; `LLMResponse(text, tool_requests, stop_reason: str | None)`.
- `config.py`: `Settings` has `llm_api_key` (repr hidden), `model_name`, `llm_timeout_seconds` (default 60.0). It has **no** base URL or provider field.
- `errors.py`: `LLMError` > `APIError(message, *, status_code=None)`, `RateLimitError`, `LLMTimeoutError`.
- `tests/fakes.py`: `FakeLLM`, `make_transport(routes)`, `make_client(routes, **kwargs)` (httpx.MockTransport helpers). `tests/conftest.py` has an autouse network block.

### Errors
| Condition | Raised | Surfaced to |
|---|---|---|
| `httpx.TimeoutException` | `LLMTimeoutError` | user via `cli.py` (agent loop does not catch it) |
| HTTP 429 | `RateLimitError` | user (after retries are exhausted) |
| Other 4xx/5xx | `APIError(status_code=...)` | user |
| Other `httpx.HTTPError` (connection failure) | `APIError` (no status) | user |
| Non-JSON body or unexpected shape | `APIError("malformed reply")` | user |

Map from status or exception **type**, never from `str(exc)` (can contain URLs). `ConfigError` comes from `load_settings`, not here.

## Notes

### Provider (open decision, roadmap Open Question 3)
Not yet chosen. S2-T1.1 reads the official tool-use docs (use `/research`), chooses the provider, writes `docs/tool-use-message-format.md`, and records the choice. Everything below the protocol is provider-specific; everything above it is not. Do not write request or response code before the doc exists.

### Design
- **Prefer `httpx` directly** (pinned `httpx==0.28.1`). An SDK only if it accepts a custom `httpx.Client`/transport so tests stay offline.
- **Request building**: map `Message`s (including `tool` messages for results) to the provider format, `ToolSchema`s to tool definitions, `system` to the provider's system field. The API key goes in a **header, never the URL**.
- **Response parsing**: join text parts into `LLMResponse.text`; each tool-use block becomes a `ToolRequest` keeping the provider's call id, in order. If arguments arrive as a JSON string, parse them; on parse failure keep the raw string in `arguments` (the registry rejects it as invalid arguments, so the model can correct). Keep `stop_reason`.
- **Timeout**: every request uses `settings.llm_timeout_seconds`.
- **Retries** (`RetryingLLMClient`): retry only `RateLimitError`, `LLMTimeoutError`, and `APIError` with `status_code >= 500` or `None` (connection failure). At most `max_attempts` calls; sleep `backoff_seconds * 2**attempt` between attempts (no sleep after the last). 400/401/403 fail at once. After the last attempt re-raise the last error. Each retry logs `WARNING llm_retry attempt=%d error=%s` (use the exception class name, not `str(exc)`). Worst case is bounded by `max_attempts x timeout` plus backoff.
- **No secrets in logs**: log model name, message count, status code, duration only. Never headers, keys, or message text. DEBUG may log shapes (counts and roles).

### Boundaries
- `llm.py` imports only `config`, `errors`, `models`, `httpx`, stdlib. It must not import `agent`, `tools`, or `trace`.
- Library code does not `print`. Logger: `logging.getLogger(__name__)`.
- Tests never call a real LLM; any live test is S2-T5 and marked `@pytest.mark.live`.
- Out of scope: streaming, token counting and cost tracking, async, caching, multiple providers.

### Test Scenarios (Definition of Done), `tests/test_llm_client.py`
Use `httpx.MockTransport` (via `make_client`) for the provider and a fake `sleep` that records delays.
1. Text-only reply becomes an `LLMResponse` with that text and no requests.
2. Text plus one tool-use block becomes text plus one `ToolRequest` with the same id, name and parsed arguments.
3. Two tool-use blocks are both kept, in order.
4. Malformed-JSON arguments are kept as the raw string.
5. The outgoing request contains the system prompt, the messages (including a tool-result message) and the tool schemas in provider format; the key is in a header and not in the URL.
6. Timeout raises `LLMTimeoutError`; 429 raises `RateLimitError`; 401 and 500 raise `APIError` with the right `status_code`; a non-JSON body raises `APIError`.
7. `RetryingLLMClient`: succeeds after two failures (slept twice); stops after `max_attempts` and re-raises; does not retry a 401; backoff is exponential (e.g. `[1, 2]`). Drive it with `FakeLLM` scripted exceptions.
8. No log record from any scenario (`caplog`, including DEBUG) contains the API key or a header value.

### Subtasks
- [ ] S2-T1.1 Read provider docs with `/research`; write `docs/tool-use-message-format.md`; choose the provider.
- [ ] S2-T1.2 Define the protocol and the request builder.
- [ ] S2-T1.3 Implement response parsing and error mapping.
- [ ] S2-T1.4 Add the bounded retry wrapper and `build_llm_client`.
- [ ] S2-T1.5 Write the tests.

### After implementation
Fill the Deviations table in `context/specs/llm-client.md`. Quality gates: pytest, ruff check, ruff format --check, mypy src (all via `.venv`).

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **test-harness** (2026-12-16): Added `tests/fakes.py` (`LLMCall`, `FakeLLM`, response builders, `assert_history_valid`, `make_transport`, `make_client`), `tests/conftest.py` (autouse network-block and call-id reset fixtures), `tests/test_fakes.py`, and pinned `httpx==0.28.1` in `requirements.txt`; all 4 quality gates passing (88 tests).
- **shared-models** (2026-12-16): Added `src/assistant/models.py` (stdlib-only immutable dataclasses `ToolRequest`, `ToolResult`, `Message`, `ToolSchema`, `LLMResponse`, `TraceStep` with `ValueError` validation) and `tests/test_models.py`; all 4 quality gates passing (63 tests).
- **config-loading** (2026-12-16): Added `src/assistant/config.py` (`Settings`, `load_settings()`, default constants), `tests/test_config.py`, pinned `python-dotenv==1.2.4` in `requirements.txt`, and updated `.env.example`; all 4 quality gates passing (37 tests).
- **error-hierarchy** (2026-12-16): Added `src/assistant/errors.py` exception hierarchy (`AssistantError`, `ToolError`, `LLMError`, `MaxIterationsError`, `ConfigError`), `tests/test_errors.py`, and updated `context/coding-standards.md` diagram to `LLMTimeoutError`; all 4 quality gates passing.
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
