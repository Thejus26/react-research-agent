# Spec S3-T4: Observation Truncation

- **Task**: S3-T4 `observation-truncation` · Sprint 3 ReAct Loop · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S3-T2 `agent-tool-dispatch`, S1-T3 `config-loading`
- **Branch**: `feature/observation-truncation`

## Goal
No single tool result can flood the model's context: anything longer than the limit is cut before it enters the history, with a visible marker saying how much was dropped.

## Deliverables
1. `src/assistant/agent.py` (helper and its use in the dispatch step)
2. `tests/test_agent_truncation.py`

## Key Signatures
```python
def truncate_observation(text: str, max_chars: int) -> str: ...

class Agent:
    def __init__(self, llm, registry=None, *, system_prompt=..., max_iterations=...,
                 max_observation_chars: int = MAX_OBSERVATION_CHARS) -> None: ...
```

## Behavior / Design Notes
- This is the second line of defense. `fetch` already caps the page text it returns (`MAX_PAGE_CHARS`); the loop cap applies to **every** tool, including future ones and error messages.
- `truncate_observation(text, max_chars)`:
  - `len(text) <= max_chars`: return it unchanged;
  - otherwise return `text[:max_chars].rstrip() + f"... [truncated, {dropped} more characters]"`, where `dropped = len(text) - max_chars`. The marker format is identical to `truncation_marker` in `tools/_text.py` (duplicated on purpose; the agent must not import tool modules).
  - `max_chars < 1` raises `ValueError`.
- Applied to the observation text **after** the tool runs (or after the error text is built) and **before** the `ToolResult` is created. So the history, and later the trace, hold what the model actually saw.
- When truncation happens, log one `WARNING`: `observation_truncated name=%s original_chars=%d kept_chars=%d`. No content in the log line.
- `max_observation_chars` comes from `Settings` via the constructor. `max_observation_chars < 1` raises `ValueError`.

## Errors
`ValueError` for a non-positive limit (programming error). No other errors.

## Test Scenarios (Definition of Done)
1. Text shorter than the limit and text exactly at the limit are unchanged.
2. Text one character over the limit ends with `... [truncated, 1 more characters]` (the wording is always "N more characters", even for 1, so the format is easy to match) and keeps the first `max_chars` characters.
3. A large result from a fake tool produces a tool message in `agent.history` that is the truncated text, never the original (assert the original's tail is absent).
4. An oversized error message is truncated the same way.
5. A `WARNING` log is emitted on truncation and none otherwise (`caplog`), and the log line does not contain the observation text.
6. `Agent(..., max_observation_chars=0)` raises `ValueError`.

## Subtasks
- [ ] S3-T4.1 Implement the helper and wire it into the dispatch step.
- [ ] S3-T4.2 Write tests for under, at and over the limit, and for the history content.

## Out of Scope
Smart summarization of long pages, token counting, and the fetch-level cap (S4-T3).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
