# Spec S3-T2: Agent Tool Dispatch

- **Task**: S3-T2 `agent-tool-dispatch` · Sprint 3 ReAct Loop · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Legacy ref**: 4.2
- **Depends on**: S3-T1 `agent-loop-core`, S2-T2 `tool-registry`
- **Branch**: `feature/agent-tool-dispatch`

## Goal
When the model asks for tools, the agent runs every request, feeds the results back in the right order, and calls the model again, until the model answers without a tool request.

## Deliverables
1. `src/assistant/agent.py` (extends the S3-T1 `Agent`)
2. `tests/test_agent_dispatch.py`
3. The S3-T1 test for the `NotImplementedError` placeholder deleted

## Key Signatures
```python
class Agent:
    def __init__(self, llm: LLMClient, registry: ToolRegistry | None = None, *,
                 system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None: ...
    def run(self, user_input: str) -> str: ...
```
`registry=None` means an empty `ToolRegistry()`, so `tools` passed to the LLM is `[]` as in S3-T1.

## Behavior / Design Notes
- Loop shape (one pass = one "iteration"):
  1. `response = llm.send(history, tools=registry.schemas(), system=system_prompt)`
  2. No tool requests -> append `Message.assistant(response.text)` and return the text.
  3. Tool requests -> append `Message.assistant(response.text, response.tool_requests)` **first**.
  4. For each request, **in order**: `content = registry.execute(req.name, req.arguments)`; append `Message.tool(ToolResult(tool_call_id=req.id, name=req.name, content=content))`.
  5. Go back to step 1.
- This keeps the history valid ([`coding-standards.md`](../coding-standards.md) section 5, rules 3 and 4): the assistant turn, then exactly one result per request with matching ids in the same order, all before the next model call. `assert_history_valid` runs in every test.
- Several requests in one reply are executed one after another (no threads). All of them run even if an earlier one is slow.
- The text that comes with tool requests (the model's reasoning) is kept in the assistant message content.
- **Bounded from the first commit.** The loop is `for _ in range(MAX_ITERATIONS)` using the constant from `config.py`. If the loop ends without a final answer, raise `MaxIterationsError("no final answer after N iterations")`. S3-T3 makes the limit a constructor argument and adds the full guard tests, so there is never an unbounded intermediate state.
- **Until S3-T3**, exceptions from `registry.execute` are not caught here and propagate. That is deliberate and temporary (like the S3-T1 placeholder).
- The history still persists across `run` calls and `history` is still a read-only tuple (S3-T1 behavior).

## Errors
`ToolError` subclasses propagate in this task (caught in S3-T3). `MaxIterationsError` is raised if the loop runs out (tested properly in S3-T3).

## Test Scenarios (Definition of Done)
Use `FakeLLM` and a registry with tiny local tools (for example `echo` and `add`).
1. Single tool call: script `[tool_call("echo", {...}), final_answer("done")]`. The run returns `"done"`, the tool ran once, and the history is `user, assistant(with request), tool, assistant`.
2. Consecutive calls: two tool turns, then an answer. The LLM is called three times and each later call sees the earlier results.
3. Several requests in one turn (`tool_calls(a, b)`): both executed, results appended in request order, ids match.
4. The `tools` argument sent to the LLM equals `registry.schemas()` on every call; the `system` argument is the configured prompt.
5. The text beside the tool requests is stored in the assistant message.
6. `assert_history_valid(agent.history)` passes after every scenario above.
7. A script that always asks for a tool runs out and raises `MaxIterationsError` after `MAX_ITERATIONS` model calls (one quick check; details in S3-T3).
8. The S3-T1 tests that do not involve tools still pass.

## Subtasks
- [ ] S3-T2.1 Pass registry schemas to the LLM and parse tool requests.
- [ ] S3-T2.2 Implement the dispatch-and-append cycle.
- [ ] S3-T2.3 Write tests for single, consecutive and multiple-in-one-turn calls.

## Out of Scope
Catching tool errors (S3-T3), configurable iteration limit and history rollback (S3-T3), truncation (S3-T4), trace (S3-T5), logging (S3-T6).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
