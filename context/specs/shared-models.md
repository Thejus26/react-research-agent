# Spec S1-T4: Shared Models

- **Task**: S1-T4 `shared-models` · Sprint 1 Foundation · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T1 `project-environment`
- **Branch**: `feature/shared-models`

## Goal
The data types that flow between the loop, the LLM client, the tools and the CLI live in one stdlib-only module, so no layer imports another just to get a type.

## Deliverables
1. `src/assistant/models.py`
2. `tests/test_models.py`

## Key Signatures
```python
Role = Literal["user", "assistant", "tool"]

@dataclass(frozen=True)
class ToolRequest:
    id: str                      # provider-issued call id; non-empty
    name: str                    # non-empty
    arguments: Any               # parsed JSON; may be a non-object or the raw string if the
                                 # model sent malformed JSON (the registry validates it)

@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str            # equals ToolRequest.id
    name: str
    content: str                 # text the model will read (result or "Error: ...")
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
    thought: str = ""            # the model's text beside its tool requests
    actions: tuple[ToolRequest, ...] = ()
    observations: tuple[ToolResult, ...] = ()
    final_answer: str | None = None
    @property
    def is_final(self) -> bool: ...
```

## Behavior / Design Notes
- **Provider-neutral.** One tool result is one `Message` with role `"tool"`. The real client (S2-T1) translates that to whatever the provider needs (some want all results of a turn in one message). The loop and tests never see provider formats.
- **Immutable.** Frozen dataclasses and tuples, so a history snapshot cannot be changed by accident. The constructors convert any `Sequence` of requests into a tuple.
- **Validation in `__post_init__`**, raising `ValueError`:
  - `ToolRequest.id` and `.name` are non-empty strings.
  - `Message.role` is one of the three roles. A `tool` message must have `tool_result`. `user` and `assistant` messages must not. Only `assistant` messages may have `tool_requests`.
  - `ToolSchema.parameters` must be a dict with `"type": "object"`.
  - `TraceStep.index >= 1`; a final step has `final_answer` set and no `actions`.
- `ToolRequest.arguments` is `Any` on purpose. Models sometimes send arguments that are not a JSON object. Keeping them as received lets the registry reject them with `InvalidArgumentsError`, which the model can read and correct.
- No behavior beyond construction and validation. Imports: standard library only.

## Errors
`ValueError` for invalid construction (programming errors, never shown to the model).

## Test Scenarios (Definition of Done)
1. `Message.user("hi")`, `.assistant("x", [req])` and `.tool(result)` build the expected fields; `tool_requests` becomes a tuple.
2. Equality: two messages with the same fields are equal; messages are hashable only if they hold hashable data (no hash test needed), and assignment to a field raises `FrozenInstanceError`.
3. Invalid role, a `tool` message without a result, a `user` message with a result, and an `assistant` message with a result all raise `ValueError`.
4. `ToolRequest` with empty `id` or `name` raises `ValueError`.
5. `ToolSchema` with `parameters` that is not an object schema raises `ValueError`.
6. `LLMResponse().has_tool_requests` is `False`; with one request it is `True`.
7. `TraceStep(index=0)` raises; a final step with actions raises; `is_final` is true only when `final_answer` is set.
8. `mypy --strict` passes (the test file is not type-checked, but the module is).

## Subtasks
- [ ] S1-T4.1 Define the message and tool-call types.
- [ ] S1-T4.2 Define `LLMResponse` and `TraceStep`.
- [ ] S1-T4.3 Write the tests.

## Out of Scope
Serialization to JSON (S5-T2 handles trace output), provider message formats (S2-T1), and any logic that uses the types.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
