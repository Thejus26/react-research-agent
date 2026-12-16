# Spec S3-T3: Agent Loop Guards

- **Task**: S3-T3 `agent-loop-guards` · Sprint 3 ReAct Loop · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Legacy ref**: 4.3
- **Depends on**: S3-T2 `agent-tool-dispatch`
- **Branch**: `feature/agent-loop-guards`

## Goal
The loop always ends, tool failures become observations the model can react to, and a failed run leaves the conversation history valid.

## Deliverables
1. `src/assistant/agent.py` (guards added)
2. `tests/test_agent_guards.py`

## Key Signatures
```python
class Agent:
    def __init__(self, llm: LLMClient, registry: ToolRegistry | None = None, *,
                 system_prompt: str = DEFAULT_SYSTEM_PROMPT,
                 max_iterations: int = MAX_ITERATIONS) -> None: ...
```
`max_iterations < 1` raises `ValueError`.

## Behavior / Design Notes
- **Iteration = one model call plus the tool executions it asked for.** The loop runs at most `max_iterations` iterations. If the last allowed iteration still asked for tools, the tools are executed (so the history stays valid), and then `MaxIterationsError` is raised instead of calling the model again. This is the "step limit reached" stop condition. The model is never called more than `max_iterations` times.
- **Tool errors are observations.** `registry.execute` is wrapped:
  ```
  except ToolError as exc:
      content = f"Error: {exc}"; is_error = True
  ```
  The `ToolResult` has `is_error=True` and `content` like `Error: unknown tool 'x'. Available tools: search, fetch`, `Error: invalid arguments for 'fetch': 'url' is a required property`, or `Error: fetch failed: HTTP 404`. This is `coding-standards.md` section 4: the model reads the text and can try another query or URL.
- A failed call counts as a normal iteration. The loop never retries a failed call on its own; only the model decides to retry.
- **What is not caught:** `LLMError`, `ConfigError`, `MaxIterationsError`, and unexpected exceptions (bugs) propagate unchanged. Only `ToolError` is converted. The registry already wraps unexpected tool exceptions into `ToolExecutionError`, so no raw exception reaches the loop from a tool.
- **Atomic runs.** If `run()` exits with any exception (including `KeyboardInterrupt`), the history is restored to what it was before the call (the new user message and any partial turns are removed). So a failed question never leaves a half-finished turn that breaks the next call. Implemented with a snapshot of the message list taken at the start and a `try/finally` with a success flag.
- Empty input is still rejected with `ValueError` before anything is appended.
- The registry's error messages are safe to show the model (no values, keys or URLs; see S2-T2).

## Errors
- Raises `MaxIterationsError` (message states the limit; `trace` is attached in S3-T5).
- Converts `ToolError` (`UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`) to observations.
- Propagates `LLMError` (`APIError`, `RateLimitError`, `LLMTimeoutError`) and `ConfigError`.

## Test Scenarios (Definition of Done)
Covers scenarios 4 to 9 of `coding-standards.md` section 8.
1. Tool raises an exception: the run continues; the tool message content starts with `Error:`; `is_error` is true; the model's next reply (scripted) is the final answer.
2. Unknown tool name: observation names the tool and lists the available tools.
3. Malformed arguments (a string instead of an object) and schema-invalid arguments (missing field): each becomes an `Error:` observation, with no crash.
4. `max_iterations=3` with a script that always asks for a tool: `MaxIterationsError` is raised, the LLM was called exactly 3 times, and 3 sets of tool results were appended before the raise.
5. A model that answers on exactly the last allowed iteration returns normally (boundary).
6. `LLMError` subclasses scripted into `FakeLLM` propagate unchanged and leave the history as it was before `run()`.
7. After `MaxIterationsError`, `assert_history_valid(agent.history)` still passes (history rolled back), and the same agent can answer the next question.
8. A failed tool call is not retried by the agent (the tool function was called once).
9. `max_iterations=0` raises `ValueError`.

## Subtasks
- [ ] S3-T3.1 Add the `max_iterations` argument, the iteration counter and `MaxIterationsError`.
- [ ] S3-T3.2 Add the dispatch-boundary catch and error-to-text conversion.
- [ ] S3-T3.3 Add history rollback on failure.
- [ ] S3-T3.4 Write tests for tool raises, unknown tool, bad arguments, max iterations and API error.

## Out of Scope
Observation truncation (S3-T4), trace on the error (S3-T5), logging of failures (S3-T6), retrying LLM calls (that is the retry wrapper in S2-T1), and repeat-call detection (a follow-up only if live traces show a need; see the roadmap risks).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
