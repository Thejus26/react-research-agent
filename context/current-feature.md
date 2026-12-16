# Current Feature: shared-models

## Status
In Progress

## Goals
Spec: `context/specs/shared-models.md` (S1-T4, Sprint 1 Foundation, ~1.5h). Depends on S1-T1 `project-environment` (done). Branch: `feature/shared-models`.

The data types that flow between the loop, the LLM client, the tools and the CLI live in one stdlib-only module, so no layer imports another just to get a type.

### Deliverables
1. `src/assistant/models.py`
2. `tests/test_models.py`

### Key Signatures
```python
Role = Literal["user", "assistant", "tool"]

@dataclass(frozen=True)
class ToolRequest:
    id: str                      # provider-issued call id; non-empty
    name: str                    # non-empty
    arguments: Any               # parsed JSON; may be non-object or raw string (registry validates)

@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str            # equals ToolRequest.id
    name: str
    content: str                 # text the model reads (result or "Error: ...")
    is_error: bool = False

@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()   # only on assistant messages
    tool_result: ToolResult | None = None         # only on tool messages

    @classmethod
    def user(cls, text: str) -> "Message": ...
    @classmethod
    def assistant(cls, text: str, tool_requests: Sequence[ToolRequest] = ()) -> "Message": ...
    @classmethod
    def tool(cls, result: ToolResult) -> "Message": ...

@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]   # JSON Schema of type "object"

@dataclass(frozen=True)
class LLMResponse:
    text: str = ""
    tool_requests: tuple[ToolRequest, ...] = ()
    stop_reason: str | None = None
    @property
    def has_tool_requests(self) -> bool: ...

@dataclass(frozen=True)
class TraceStep:                 # one ReAct step
    index: int                   # 1-based
    thought: str = ""            # model text beside its tool requests
    actions: tuple[ToolRequest, ...] = ()
    observations: tuple[ToolResult, ...] = ()
    final_answer: str | None = None
    @property
    def is_final(self) -> bool: ...
```

### Errors
`ValueError` only, raised from `__post_init__` for invalid construction (programming errors, never shown to the model). No `AssistantError` subclass is used or imported.

Validation rules:
- `ToolRequest.id` and `.name` are non-empty strings.
- `Message.role` is one of the three roles. A `tool` message must have `tool_result`; `user` and `assistant` must not. Only `assistant` messages may have `tool_requests`.
- `ToolSchema.parameters` is a dict with `"type": "object"`.
- `TraceStep.index >= 1`; a final step has `final_answer` set and no `actions`.

### Test Scenarios (Definition of Done)
No LLM or fake client needed; pure construction and validation tests in `tests/test_models.py`.
1. `Message.user("hi")`, `.assistant("x", [req])`, `.tool(result)` build expected fields; `tool_requests` becomes a tuple.
2. Equal field values give equal messages; assigning to a field raises `dataclasses.FrozenInstanceError`. (No hash test.)
3. Invalid role, `tool` message without result, `user` message with result, `assistant` message with result each raise `ValueError`.
4. `ToolRequest` with empty `id` or empty `name` raises `ValueError`.
5. `ToolSchema` with `parameters` that is not an object schema raises `ValueError`.
6. `LLMResponse().has_tool_requests` is `False`; with one request it is `True`.
7. `TraceStep(index=0)` raises; a final step with actions raises; `is_final` is true only when `final_answer` is set.
8. `mypy --strict` passes on the module (tests are not type-checked).

### Subtasks
- [x] S1-T4.1 Define the message and tool-call types.
- [x] S1-T4.2 Define `LLMResponse` and `TraceStep`.
- [x] S1-T4.3 Write the tests.

## Notes
### Boundaries
- **Imports: standard library only** (`dataclasses`, `typing`, `collections.abc`). `models.py` imports nothing from `assistant.*`; every other layer (agent, llm, tools, trace, cli) may import from it.
- **Provider-neutral**: one tool result is one `Message` with role `"tool"`. The LLM client (S2-T1) translates to provider formats; the loop and tests never see them.
- **Immutable**: frozen dataclasses and tuples. The `assistant` constructor converts any `Sequence` of requests to a tuple (`tuple(tool_requests)`); `LLMResponse` and `TraceStep` fields are tuples too.
- **`ToolRequest.arguments: Any` on purpose**: models sometimes send non-object or raw-string arguments. Keep them as received so the registry can reject them with `InvalidArgumentsError` for the model to read and fix. Do not validate them here.
- **No behavior** beyond construction and validation. No config values, timeouts, or iteration limits are involved.
- Defaults are immutable (`()`, `None`, `""`), so no `field(default_factory=...)` is needed. Import `Sequence` from `collections.abc`.
- `Message.role` validation must work at runtime even though `Role` is a `Literal` (check against `typing.get_args(Role)`).
- Tool schema / tool-call example: not a tool feature, so no tool schema; `ToolSchema` is the type the registry will later use to describe tools.

### Out of Scope
JSON serialization (S5-T2 trace output), provider message formats (S2-T1), and any logic that uses the types.

### Verification (via `.venv`, see `.claude/rules/build.md`)
`.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src` (strict config comes from `pyproject.toml`; confirm it is set).

### Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Only the constructors convert a `Sequence` of requests to a tuple | `Message`, `LLMResponse` and `TraceStep` also coerce `tool_requests`/`actions`/`observations` to tuples in `__post_init__` | Direct construction with a list would otherwise leave a mutable field on a frozen object |
| D2 | `ToolRequest.id`/`.name` "non-empty strings"; `TraceStep.index >= 1` | Both also reject non-`str` / non-`int` (and `bool`) values with `ValueError` | Keeps the "invalid construction raises ValueError" contract instead of leaking `TypeError` |

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **config-loading** (2026-12-16): Added `src/assistant/config.py` (`Settings`, `load_settings()`, default constants), `tests/test_config.py`, pinned `python-dotenv==1.2.4` in `requirements.txt`, and updated `.env.example`; all 4 quality gates passing (37 tests).
- **error-hierarchy** (2026-12-16): Added `src/assistant/errors.py` exception hierarchy (`AssistantError`, `ToolError`, `LLMError`, `MaxIterationsError`, `ConfigError`), `tests/test_errors.py`, and updated `context/coding-standards.md` diagram to `LLMTimeoutError`; all 4 quality gates passing.
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
