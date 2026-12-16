# Spec S3-T5: Reasoning Trace

- **Task**: S3-T5 `reasoning-trace` · Sprint 3 ReAct Loop · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S3-T3 `agent-loop-guards`, S1-T4 `shared-models`
- **Branch**: `feature/reasoning-trace`

## Goal
Every run records its Thought, Action and Observation for each step, in order, and exposes them as read-only data. This is the "reasoning trace" that `project-overview.md` asks the loop to produce.

## Deliverables
1. `src/assistant/agent.py` (trace recording)
2. `tests/test_agent_trace.py`
3. `MaxIterationsError` raised with `trace=` filled in

## Key Signatures
```python
class Agent:
    @property
    def trace(self) -> tuple[TraceStep, ...]: ...   # steps of the most recent run()
```
(`TraceStep` is defined in `shared-models.md`.)

## Behavior / Design Notes
- **Mapping from a tool-calling API to ReAct:**
  - **Thought** = the text the model writes beside its tool requests (`response.text`). Some models write none, so the Thought can be empty. The system prompt (S5-T1) asks for it.
  - **Action** = each `ToolRequest` in that reply.
  - **Observation** = each `ToolResult` appended for those requests (the truncated text the model saw, including `Error: ...` results).
- One `TraceStep` per iteration, `index` starting at 1:
  - tool iteration: `TraceStep(index, thought=text, actions=requests, observations=results)`;
  - final iteration: `TraceStep(index, final_answer=text)` with no actions and an empty thought. So the trace always ends with the final step for a successful run.
- The trace holds the steps of the **most recent `run()`**. `run()` clears it at the start; `reset()` clears it too. The conversation history may span several runs, but each answer has its own trace.
- The steps recorded before a failure are kept after the failure, so the caller can see what the agent tried. `MaxIterationsError.trace` is set to the same tuple (it contains no final step).
- Recording happens **after** the observations are known, so a step is complete or absent; a tool failure never leaves a half-built step. If the run fails in the middle of an iteration (for example `LLMError` on the next call), the completed steps remain.
- The trace is returned as a tuple (immutable snapshot); the library never prints it. `cli.py` and `trace.py` decide how to show it (S5-T2, S5-T3).

## Errors
`MaxIterationsError` now carries `trace` (tuple of `TraceStep`). No new exceptions.

## Test Scenarios (Definition of Done)
1. Direct answer: `trace` has one final step with `final_answer` equal to the reply and `index == 1`.
2. One tool call then an answer: step 1 has the thought text, one action and one observation (matching ids); step 2 is final.
3. Two requests in one turn: one step with two actions and two observations in request order.
4. A failed tool call: the step's observation has `is_error` true and the `Error: ...` text.
5. A truncated observation appears truncated in the trace (same text as the history).
6. `MaxIterationsError` from a never-ending script carries all completed steps, with no final step.
7. `reset()` clears the trace; a second `run()` starts a new trace at index 1.
8. The trace is read-only: it is a tuple and `TraceStep` is frozen.
9. After an `LLMError` on the second call, `agent.trace` still has the first completed step.

## Subtasks
- [ ] S3-T5.1 Add trace recording to the loop.
- [ ] S3-T5.2 Expose `trace` and attach it to `MaxIterationsError`.
- [ ] S3-T5.3 Write the trace tests.

## Out of Scope
Rendering or saving the trace (S5-T2), the `--trace` option (S5-T3), logging (S3-T6), and persisting traces across runs.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
