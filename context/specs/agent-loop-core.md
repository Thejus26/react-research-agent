# Spec S3-T1: Agent Loop Core

- **Task**: S3-T1 `agent-loop-core` · Sprint 3 ReAct Loop · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Legacy ref**: 4.1 (Phase 4 Agent loop)
- **Depends on**: S1-T4 `shared-models`, S1-T5 `test-harness`, S2-T1 `llm-client` (legacy ref: 2.1)
- **Branch**: `feature/agent-loop-core`

## Goal
The smallest working `Agent`: it keeps a message history, sends it to the LLM, and returns the model's text when there is no tool request. This is the skeleton the next two tasks (S3-T2 tool dispatch, S3-T3 loop guards) grow into the full tool loop.

## Deliverables
1. `src/assistant/agent.py`
2. `tests/test_agent_core.py`

## Key Signatures
```python
DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful assistant. Use the provided tools when they help you answer. "
    "If a tool returns an error, read it and try a different approach or explain the problem."
)

class Agent:
    def __init__(self, llm: LLMClient, *, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None: ...

    @property
    def history(self) -> tuple[Message, ...]: ...      # read-only snapshot

    def run(self, user_input: str) -> str: ...
    def reset(self) -> None: ...                       # clear the history
```
These signatures only grow in later tasks, and existing calls keep working:
- S3-T2 adds a `registry` argument after `llm` (`Agent(llm, registry=None, *, system_prompt=...)`).
- S3-T3 adds `max_iterations`; S3-T4 adds `max_observation_chars`; S3-T5 adds the `trace` property.

## Behavior / Design Notes
- `run(user_input)`:
  1. append `Message.user(user_input)`;
  2. call `self._llm.send(tuple(self._messages), tools=[], system=self._system_prompt)`. The messages are passed as a **tuple snapshot**, not the live list, so a client (or fake) that keeps a reference cannot see later changes to the history;
  3. if the response has **no** tool requests: append `Message.assistant(response.text)` and return `response.text`;
  4. if it **has** tool requests: raise `NotImplementedError("Tool dispatch is added in S3-T2")`. This is a deliberate placeholder for this task only.
- The history **persists across `run` calls** on the same `Agent` (a conversation). `reset()` clears it.
- `history` returns a tuple copy so callers cannot mutate internal state.
- Empty or whitespace-only `user_input` raises `ValueError` before anything is appended.
- The agent depends only on the `LLMClient` protocol (no provider code, no registry yet).
- Log nothing at this stage (logging is S3-T6).
- **The default system prompt is generic on purpose.** The research prompt (reasoning before each call, search then fetch, treat web text as data) replaces it in S5-T1 `research-system-prompt`. Tests compare against the `DEFAULT_SYSTEM_PROMPT` constant by name, so they keep working when its text changes.

## Errors
`ValueError` for empty input. Errors from `llm.send` propagate unchanged in this task. Note that the user message stays in the history when the call fails; S3-T3 `agent-loop-guards` adds the rollback that restores the history after any failed `run()`.

## Test Scenarios (Definition of Done)
Use `FakeLLM` from `tests/fakes.py`.
1. Direct answer: `run("hi")` returns the scripted text; `fake.calls` has exactly one call.
2. History after one run is `[user("hi"), assistant(text)]` in that order.
3. Second `run` on the same agent sends the full earlier history to the LLM (inspect `fake.calls[1].messages`).
4. `system` argument passed to the LLM equals the configured system prompt; a custom prompt overrides the default.
5. `tools` passed to the LLM is empty in this task.
6. `reset()` empties the history.
7. `history` cannot be used to mutate agent state (tuple; mutating a copy has no effect).
8. Empty and whitespace-only input raise `ValueError` and leave the history unchanged.
9. A scripted response with tool requests raises `NotImplementedError` (this test is deleted in S3-T2).
10. The `messages` argument received by the LLM is a tuple, and `fake.calls[0].messages` does not change after a second `run()` appends to the history.

## Subtasks
- [ ] S3-T1.1 Implement `Agent.__init__`, `history` and `reset`.
- [ ] S3-T1.2 Implement `run` for the no-tool path (and the placeholder for tool requests).
- [ ] S3-T1.3 Write the test scenarios above.

## Out of Scope
Tool dispatch (S3-T2), iteration limit, error handling and history rollback (S3-T3), observation truncation (S3-T4), reasoning trace (S3-T5), logging (S3-T6), the research system prompt (S5-T1), streaming.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
