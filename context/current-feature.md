# Current Feature: error-hierarchy

## Status
In Progress

## Goals
Spec: `context/specs/error-hierarchy.md` (S1-T2, Sprint 1, ~1h). Branch: `feature/error-hierarchy`. Depends on S1-T1 (done).

One small exception tree in `src/assistant/errors.py` that every other module uses, so errors are explicit, catchable at the right boundary, and keep their causes.

### Deliverables
1. `src/assistant/errors.py`
2. `tests/test_errors.py`
3. Update the error-tree diagram in `context/coding-standards.md` section 4 (and keep `.claude/rules/python-standards.md` in agreement if it names the timeout class) to use `LLMTimeoutError`, in the same commit.

### Key Signatures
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

### Errors
This module defines the errors and raises none. How each is surfaced later:
- `ToolError` family: caught at the dispatch boundary (S3-T3) and returned to the model as the tool result text.
- `LLMError` family, `ConfigError`, `MaxIterationsError`: escape the loop to `cli.py` (S5-T3), which prints a clear message and exits non-zero.

### Test Scenarios (Definition of Done) in `tests/test_errors.py`
1. Each class subclasses its parent in the tree (`issubclass`), and all derive from `AssistantError`.
2. `ToolError` subclasses are not `LLMError`, and the reverse.
3. `raise ToolExecutionError("x") from original` keeps `__cause__ is original`.
4. `APIError("x", status_code=503).status_code == 503`; the default is `None`.
5. `MaxIterationsError("x", trace=[a, b]).trace == (a, b)`; the default is `()`.
6. `errors.py` has no imports from the `assistant` package (check `ast` imports in the test).

No LLM is involved, so no fake client is needed for this feature.

### Subtasks
- [ ] S1-T2.1 Write the classes with docstrings.
- [ ] S1-T2.2 Add the `trace` attribute to `MaxIterationsError` (filled in S3-T5).
- [ ] S1-T2.3 Write the hierarchy and chaining tests; fix the diagram in `coding-standards.md`.

### Definition of done
`pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` all pass through `.venv`.

## Notes
- Matches the tree in `coding-standards.md` section 4, with one deliberate rename: `LLMTimeoutError` instead of `TimeoutError`, so it does not shadow the built-in.
- `RateLimitError` and `APIError` are siblings under `LLMError`. The retry wrapper in S2-T1 decides what is retryable from the class and `status_code`.
- `MaxIterationsError.trace` element type is `Any` because `errors.py` must not import any other module in the package (`project-structure.md` section 3). The agent passes `TraceStep` objects. Store as a tuple so it cannot be mutated.
- Messages must be safe to show to the model and the user: no keys, headers or full prompts.
- Every class has a one-line docstring. No custom `__str__`.
- Import direction: `errors.py` is a leaf module. Everything else may import it, it imports nothing from `assistant`.
- Out of scope: retry logic (S2-T1), catching errors (S3-T3), exit-code mapping (S5-T3).
- The spec has a Deviations table to fill in after implementation.
- Graphify has no nodes for this module yet (new file).

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-environment** (2026-12-16): Created `.venv`, pinned `requirements-dev.txt`, added `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, and `README.md` Setup section; all 4 quality gates passing.
