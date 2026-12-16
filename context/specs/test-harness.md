# Spec S1-T5: Test Harness

- **Task**: S1-T5 `test-harness` · Sprint 1 Foundation · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T4 `shared-models`
- **Branch**: `feature/test-harness`

## Goal
The scripted fakes and helpers that every later test uses: a fake LLM, a history validator, a mock HTTP client, and a guard that makes sure no default test can reach the network.

## Deliverables
1. `tests/fakes.py`
2. `tests/conftest.py`
3. `tests/test_fakes.py`
4. `httpx` pinned in `requirements.txt` (first runtime import of it)

## Key Signatures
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

## Behavior / Design Notes
- `FakeLLM` **records a snapshot** of `messages` (a tuple) on each call. The real agent keeps appending to one list, so a live reference would make `fake.calls[0].messages` change after the fact. (`agent-loop-core.md` test 3 inspects `fake.calls[1].messages`.)
- Script items that are `Exception` instances are **raised** instead of returned, so tests can script an `APIError` or `LLMTimeoutError` mid-run. A call after the script ends raises `AssertionError("FakeLLM script exhausted")` so a runaway loop fails loudly.
- `tool_call` / `tool_calls` generate ids `call_1`, `call_2`, ... from a counter when none is given (reset per test by a fixture), so tests are deterministic.
- `assert_history_valid` checks, for the whole list:
  - every assistant message with `tool_requests` is followed immediately by one `tool` message per request;
  - the `tool_call_id`s match the request ids **in the same order**;
  - no `tool` message appears without a preceding request, and none is repeated;
  - the list does not end between a request and its results.
  It raises `AssertionError` with a message that says which id or position is wrong.
- `make_transport` takes `{(METHOD, url): Route}`. A request that matches no route raises `AssertionError("unexpected request: GET https://...")`, so code under test can never fall through to a real server. The route key matches the URL without query unless the key contains `?`.
- `conftest.py` provides an **autouse fixture that blocks real network access**: it patches `socket.socket.connect` and `socket.getaddrinfo` to raise `RuntimeError("network access is blocked in tests")`, except for tests marked `live`. This enforces "tests never call a real LLM or website" mechanically.
- `conftest.py` also resets the call-id counter before each test.

## Errors
The helpers raise `AssertionError` for script exhaustion, an invalid history and unexpected requests. They never swallow exceptions.

## Test Scenarios (Definition of Done)
1. `FakeLLM` returns scripted responses in order and records each call's `messages`, `tools` and `system`.
2. The recorded `messages` do not change when the caller appends to its list afterward.
3. An `Exception` in the script is raised from `send`; a call past the end raises `AssertionError`.
4. `tool_call` builds a response with one request and a generated id; `tool_calls` builds several in one response.
5. `assert_history_valid` passes for: user, assistant (no tools); user, assistant (two requests), two tool results in order, assistant.
6. `assert_history_valid` fails (`pytest.raises(AssertionError)`) for: a request with no result; a wrong id; two results in the wrong order; a stray tool message.
7. `make_client` serves a canned `httpx.Response`; a callable route can inspect the request; an unknown URL raises `AssertionError`.
8. The network-block fixture: opening a socket to a public host in a normal test raises `RuntimeError`.

## Subtasks
- [x] S1-T5.1 Write `FakeLLM` and the response builders.
- [x] S1-T5.2 Write `assert_history_valid`.
- [x] S1-T5.3 Write the `MockTransport` helpers and the `conftest.py` fixtures.
- [x] S1-T5.4 Write `tests/test_fakes.py` (the harness tests).

## Out of Scope
Fixtures that are specific to one module, canned search or HTML payloads (S4-T6), and the real LLM client.

## Deviations
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Only `fakes.py`, `conftest.py`, `test_fakes.py` and the `httpx` pin were listed. | Added a public `reset_call_ids()` in `tests/fakes.py`; `conftest.py` calls it from an autouse fixture. | The id counter is module state, so the fixture needs an explicit reset hook. |
| D2 | The network guard patches `socket.socket.connect` and `socket.getaddrinfo`. | It also patches `socket.socket.connect_ex`, `socket.socket.sendto`, `socket.gethostbyname` and `socket.gethostbyname_ex`. | Those calls reach the network or DNS without going through the two named entry points. |
| D3 | The guard is a single autouse fixture. | The patching and the `live` check are public helpers in `conftest.py` (`install_network_block`, `is_live`); the fixture calls them. | Lets `test_fakes.py` test the undo and the `live` exemption without a pytester setup. |
| D4 | A route key matches the URL without its query unless the key contains `?`. | Keys are also normalised: the method is upper-cased and an empty path equals `/`. A key with `?` still needs an exact query match. | `("GET", "https://e.com")` otherwise never matched a request to `https://e.com/`. |
| D5 | `FakeLLM` records a snapshot on each call. | A call made after the script is exhausted is still recorded before `AssertionError` is raised. | A runaway loop's last call stays visible in `calls`. |
