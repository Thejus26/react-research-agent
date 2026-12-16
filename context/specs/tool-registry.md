# Spec S2-T2: Tool Registry

- **Task**: S2-T2 `tool-registry` · Sprint 2 LLM Client & Tool Registry · ~2.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T2 `error-hierarchy`, S1-T4 `shared-models`
- **Branch**: `feature/tool-registry`

## Goal
A registry that holds each tool's schema and function, validates the model's arguments against the schema, runs the tool, and turns every failure into a `ToolError` the loop can hand back to the model.

## Deliverables
1. `src/assistant/tools/__init__.py` (empty for now; `build_default_registry` arrives in S4-T5)
2. `src/assistant/tools/registry.py`
3. `tests/test_registry.py`
4. `jsonschema` and `types-jsonschema` pinned in the requirements files

## Key Signatures
```python
ToolFunction = Callable[..., str]      # called as function(**arguments); returns the observation text

class ToolRegistry:
    def register(self, schema: ToolSchema, function: ToolFunction) -> None: ...
    def schemas(self) -> list[ToolSchema]: ...        # in registration order
    def names(self) -> list[str]: ...
    def execute(self, name: str, arguments: Any) -> str: ...
```

## Behavior / Design Notes
- **Validation library:** `jsonschema` (`Draft202012Validator`). This is the choice for the "jsonschema or pydantic" option in `code-build.md`; it validates the same JSON Schema the model is shown.
- `register`:
  - checks the schema with `Draft202012Validator.check_schema(schema.parameters)`;
  - rejects a duplicate name. Both problems are programming errors, so they raise `ValueError`.
- `execute(name, arguments)` runs these steps in order:
  1. unknown name -> `UnknownToolError(f"unknown tool '{name}'. Available tools: a, b")`;
  2. `arguments` is not a `dict` (for example a list, or the raw string left by a malformed-JSON reply) -> `InvalidArgumentsError("arguments for 'x' must be a JSON object")`;
  3. schema errors -> `InvalidArgumentsError(f"invalid arguments for 'x': {first_error_message}")`. The message names the field path and the rule (for example `'url' is a required property`). It does not echo argument values.
  4. call `function(**arguments)`;
  5. the function raises a `ToolError` -> re-raise it unchanged (tools raise `ToolExecutionError` with safe messages);
  6. the function raises any other exception -> `ToolExecutionError(f"tool 'x' failed: {type(exc).__name__}") from exc`. The message uses the exception **type** only, because `str(exc)` can contain URLs or keys;
  7. the function returns a non-string -> `ToolExecutionError("tool 'x' returned a non-text result")`.
- Schemas should set `"additionalProperties": false` so the model cannot pass unknown fields. Tools get it in their own specs.
- No logging in this task. S3-T6 adds the `tool_call` log line here.
- Imports: `models`, `errors`, `jsonschema`. Not `agent`, `llm`, or any tool module.

## Errors
`UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError` (all `ToolError`). `ValueError` for registration mistakes.

## Test Scenarios (Definition of Done)
Use small local functions as tools.
1. Register two tools; `schemas()` and `names()` return them in order.
2. A valid call returns the function's text.
3. Duplicate names and an invalid parameter schema raise `ValueError`.
4. An unknown tool raises `UnknownToolError`; the message lists the available names.
5. Arguments that are a list, a string, `None` all raise `InvalidArgumentsError`.
6. A missing required field, a wrong type and an extra field (with `additionalProperties: false`) each raise `InvalidArgumentsError`; the message names the field and does not contain the value.
7. A tool that raises `ValueError("secret-token")` becomes `ToolExecutionError` whose message has `ValueError` but not `secret-token`, and `__cause__` is the original.
8. A tool that raises `ToolExecutionError("boom")` is re-raised unchanged.
9. A tool that returns `None` raises `ToolExecutionError`.

## Subtasks
- [ ] S2-T2.1 Define `ToolFunction` and the registry class.
- [ ] S2-T2.2 Implement schema validation with `jsonschema`.
- [ ] S2-T2.3 Implement `execute` with error wrapping.
- [ ] S2-T2.4 Write the tests.

## Out of Scope
Catching `ToolError` in the loop (S3-T3), logging and timing (S3-T6), registering the real tools (S4-T5), and timeouts for a tool function itself (each tool applies its own network timeout).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
