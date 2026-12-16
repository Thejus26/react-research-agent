# Spec S2-T1: LLM Client

- **Task**: S2-T1 `llm-client` · Sprint 2 LLM Client & Tool Registry · ~3h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Legacy ref**: 5.1 (inferred)
- **Depends on**: S1-T2 `error-hierarchy`, S1-T3 `config-loading`, S1-T4 `shared-models`, S1-T5 `test-harness`
- **Branch**: `feature/llm-client`

## Goal
The `LLMClient` protocol, a real client for the chosen provider, and a bounded retry wrapper, so the agent loop depends only on the protocol and tests can swap in `FakeLLM`.

## Deliverables
1. `src/assistant/llm.py`
2. `tests/test_llm_client.py`
3. `docs/tool-use-message-format.md` (research notes from S2-T1.1: request and result shapes, stop reasons, error codes, with source URLs and the date)
4. Provider choice recorded in `config-loading.md` and `.env.example` (and a base-URL setting only if the provider needs one)

## Key Signatures
```python
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], *, tools: Sequence[ToolSchema] = (),
             system: str = "") -> LLMResponse: ...

class HttpLLMClient:                      # rename to the provider, e.g. AnthropicClient
    def __init__(self, settings: Settings, *, client: httpx.Client | None = None) -> None: ...
    def send(...) -> LLMResponse: ...

class RetryingLLMClient:
    def __init__(self, inner: LLMClient, *, max_attempts: int = 3,
                 backoff_seconds: float = 1.0, sleep: Callable[[float], None] = time.sleep) -> None: ...
    def send(...) -> LLMResponse: ...

def build_llm_client(settings: Settings) -> LLMClient:   # real client wrapped in the retry wrapper
```

## Behavior / Design Notes
- **Provider is not yet chosen** (Open Question 3 in the roadmap). S2-T1.1 reads the official tool-use docs (use `/research`), picks the provider, and writes `docs/tool-use-message-format.md`. Everything below the protocol is provider-specific; everything above it is not.
- **Prefer `httpx` directly.** Then the client is tested with `httpx.MockTransport` like the tools. An SDK is acceptable only if it accepts a custom `httpx.Client`/transport, so tests stay offline.
- **Request building:** map `Message`s to the provider format (including `tool` messages for results), `ToolSchema`s to the provider's tool definitions, and `system` to the provider's system field. The key goes in a header, never in the URL.
- **Response parsing:** join text parts into `LLMResponse.text`; turn each tool-use block into a `ToolRequest` (keeping the provider's call id). If the arguments arrive as a JSON string, parse them. If parsing fails, keep the raw string in `arguments` (the registry will reject it as invalid arguments, which the model can correct). Keep `stop_reason`.
- **Error mapping** (from HTTP status and `httpx` errors, never from `str(exc)` because those can contain URLs):
  - `httpx.TimeoutException` -> `LLMTimeoutError`
  - 429 -> `RateLimitError`
  - other 4xx/5xx -> `APIError(status_code=...)`
  - other `httpx.HTTPError` (connection failure) -> `APIError`
  - a reply that is not valid JSON or has an unexpected shape -> `APIError("malformed reply")`
- **Timeout:** every request uses `settings.llm_timeout_seconds`.
- **Retries:** `RetryingLLMClient` retries only `RateLimitError`, `LLMTimeoutError` and `APIError` with `status_code >= 500` (or no status for connection failures). At most `max_attempts` calls, exponential backoff (`backoff_seconds * 2**attempt`). Other errors (400, 401, 403) fail at once. After the last attempt it re-raises the last error. Worst-case time is bounded by `max_attempts x timeout` plus backoff. Each retry logs a `WARNING` (`llm_retry attempt=%d error=%s`).
- **No secrets in logs.** Log the model name, message count, status code and duration only. Never headers, keys, or message text (DEBUG may log shapes: counts and roles).

## Errors
`LLMTimeoutError`, `RateLimitError`, `APIError` as above. `ConfigError` is raised by `load_settings`, not here.

## Test Scenarios (Definition of Done)
Use `httpx.MockTransport` for the provider and a fake `sleep`.
1. A reply with text only becomes an `LLMResponse` with that text and no requests.
2. A reply with text plus one tool-use block becomes text plus one `ToolRequest` with the same id, name and parsed arguments.
3. A reply with two tool-use blocks keeps both, in order.
4. Arguments that are malformed JSON are kept as the raw string.
5. The request contains the system prompt, the messages (including a tool-result message) and the tool schemas in the provider format, and the key is in a header, not the URL.
6. A timeout raises `LLMTimeoutError`; 429 raises `RateLimitError`; 401 and 500 raise `APIError` with the right `status_code`; a non-JSON body raises `APIError`.
7. `RetryingLLMClient`: succeeds after two failures (and slept twice), stops after `max_attempts` and re-raises, does not retry a 401, and backs off exponentially.
8. No log record from any scenario contains the API key or a header value (`caplog`).

## Subtasks
- [ ] S2-T1.1 Read the provider docs with `/research`; write `docs/tool-use-message-format.md`; choose the provider.
- [ ] S2-T1.2 Define the protocol and the request builder.
- [ ] S2-T1.3 Implement response parsing and error mapping.
- [ ] S2-T1.4 Add the bounded retry wrapper and `build_llm_client`.
- [ ] S2-T1.5 Write the tests.

## Out of Scope
Streaming, token counting and cost tracking, async calls, caching, and multiple providers. The live test is S2-T5.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
