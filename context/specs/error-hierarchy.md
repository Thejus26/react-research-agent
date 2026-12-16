# Spec S1-T2: Error Hierarchy

- **Task**: S1-T2 `error-hierarchy` · Sprint 1 Foundation · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T1 `project-environment`
- **Branch**: `feature/error-hierarchy`

## Goal
One small exception tree (`src/assistant/errors.py`) that every other module uses, so errors are explicit, catchable at the right boundary, and keep their causes.

## Deliverables
1. `src/assistant/errors.py`
2. `tests/test_errors.py`

## Key Signatures
```python
class AssistantError(Exception): ...                 # base for everything below

class ToolError(AssistantError): ...                 # returned to the model as an observation
class UnknownToolError(ToolError): ...
class InvalidArgumentsError(ToolError): ...
class ToolExecutionError(ToolError): ...

class LLMError(AssistantError): ...                  # escapes the loop to cli.py
class APIError(LLMError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None: ...
    status_code: int | None
class RateLimitError(LLMError): ...
class LLMTimeoutError(LLMError): ...

class MaxIterationsError(AssistantError):            # step limit reached
    def __init__(self, message: str, *, trace: Sequence[Any] = ()) -> None: ...
    trace: tuple[Any, ...]

class ConfigError(AssistantError): ...               # escapes the loop to cli.py
```

## Behavior / Design Notes
- Matches the tree in [`coding-standards.md`](../coding-standards.md) section 4. One deliberate rename: the timeout class is `LLMTimeoutError`, not `TimeoutError`, so it does not shadow the built-in `TimeoutError`. **Update the diagram in `coding-standards.md` section 4 in the same commit.**
- `RateLimitError` and `APIError` are siblings under `LLMError` (as in the diagram). The retry wrapper in S2-T1 decides what is retryable from the class and `status_code`.
- `MaxIterationsError.trace` holds the trace steps so far. Its element type is `Any` because `errors.py` must not import any other module in the package (`project-structure.md` section 3). The agent passes `TraceStep` objects. It is stored as a tuple so it cannot be mutated.
- Messages must be safe to show to the model and the user: no keys, headers, or full prompts.
- Every class has a one-line docstring. No custom `__str__` is needed.

## Errors
This module defines the errors. It raises none.

## Test Scenarios (Definition of Done)
1. Each class is a subclass of its parent in the tree (`issubclass` checks, including that all derive from `AssistantError`).
2. `ToolError` subclasses are not `LLMError`, and the reverse (so the loop can catch one family without the other).
3. `raise ToolExecutionError("x") from original` keeps `__cause__ is original`.
4. `APIError("x", status_code=503).status_code == 503`; the default is `None`.
5. `MaxIterationsError("x", trace=[a, b]).trace == (a, b)`; the default is `()`.
6. `errors.py` has no imports from the `assistant` package (checked by reading `ast` imports in the test).

## Subtasks
- [ ] S1-T2.1 Write the classes with docstrings.
- [ ] S1-T2.2 Add the `trace` attribute to `MaxIterationsError` (filled in S3-T5).
- [ ] S1-T2.3 Write the hierarchy and chaining tests; fix the diagram in `coding-standards.md`.

## Out of Scope
Retry logic (S2-T1), catching errors (S3-T3), and exit-code mapping (S5-T3).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
