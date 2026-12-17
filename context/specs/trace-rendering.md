# Spec S5-T2: Trace Rendering

- **Task**: S5-T2 `trace-rendering` · Sprint 5 CLI, Questions & Delivery · ~1.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S3-T5 `reasoning-trace`
- **Branch**: `feature/trace-rendering`

## Goal
Turn a trace (a sequence of `TraceStep`) into readable Thought / Action / Observation text and into JSON, and save either to a file without overwriting by accident. These are the "agent's traces" in the project deliverables.

## Deliverables
1. `src/assistant/trace.py`
2. `tests/test_trace.py`

## Key Signatures
```python
def render_trace(steps: Sequence[TraceStep], *, question: str | None = None,
                 max_observation_chars: int = 500) -> str: ...
def trace_to_json(steps: Sequence[TraceStep], *, question: str | None = None) -> str: ...
def save_trace(steps: Sequence[TraceStep], path: Path, *, question: str | None = None,
               as_json: bool = False, overwrite: bool = False) -> Path: ...
```

## Behavior / Design Notes
- **Text format** (one block per step):
  ```
  Question: Compare the populations of the three largest cities in Kerala.

  Step 1
  Thought: I need the list of the largest cities first.
  Action: search(query='largest cities in Kerala by population')
  Observation: 1. Largest cities of Kerala ...

  Step 2
  ...
  Final Answer: Kochi ...
  ```
  - A step with several actions prints each `Action:` followed by its own `Observation:` (matched by `tool_call_id`).
  - An empty Thought prints `Thought: (none)` so a missing Thought is visible when reviewing traces.
  - An error observation is prefixed `Observation (error):`.
  - Long observations are cut to `max_observation_chars` **for display only** (`... [shown N of M characters]`); the stored trace is not changed.
  - A trace that ends without a final step (step limit) ends with the line `(stopped: no final answer)`.
- **Action arguments** are printed as `name(key='value', ...)` with long values shortened. For URL values the query string is removed, as in the log summary (S3-T6).
- **JSON format:** `{"question": ..., "steps": [{"index", "thought", "actions": [{"id","name","arguments"}], "observations": [{"tool_call_id","name","content","is_error"}], "final_answer"}]}`, `indent=2`, `ensure_ascii=False`. Observations in JSON are the full stored text.
- `save_trace` creates parent directories, writes UTF-8, and returns the path. If the file exists and `overwrite` is false it raises `FileExistsError` (nothing is changed). It does not choose the folder; `cli.py` passes a path under `docs/traces/`.
- Pure functions plus one file write. Imports: `models` and the standard library only (not `agent`, `llm`, `tools`, `cli`).
- Traces contain model output and page text, not keys, so no redaction is needed here. The manual secret check before committing a trace is in S5-T5.

## Errors
`FileExistsError` from `save_trace` when the file exists and `overwrite=False`. `OSError` propagates for unwritable paths (the CLI reports it).

## Test Scenarios (Definition of Done)
1. A two-step trace (one tool step, one final step) renders the expected text exactly (compare with a literal).
2. Two actions in one step render two matched `Action:`/`Observation:` pairs in order.
3. An empty thought renders `Thought: (none)`; an error observation renders `Observation (error):`.
4. A long observation is shortened in the text output but the JSON output contains the full text.
5. A trace without a final step ends with the `(stopped: no final answer)` line.
6. `trace_to_json` produces valid JSON that round-trips the key fields; non-ASCII text (Malayalam, accents) is preserved.
7. An empty trace renders without error (just the question line, or an empty string).
8. `save_trace` writes the file and creates missing folders; a second call without `overwrite` raises `FileExistsError` and leaves the file unchanged; with `overwrite=True` it replaces it. Use `tmp_path`.
9. Rendering a URL argument with `?token=abc` does not show the query string.

## Subtasks
- [ ] S5-T2.1 Implement text and JSON rendering.
- [ ] S5-T2.2 Implement `save_trace`.
- [ ] S5-T2.3 Write the tests.

## Out of Scope
Colors, Markdown or HTML output, trace diffing, and loading traces back from JSON.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | Empty Thought prints `Thought: (none)` | A final step with an empty thought omits the `Thought:` line; tool steps keep `(none)` | The agent always creates final steps with an empty thought, and the spec's own example shows none. |
| D2 | Several actions each get their `Observation:` | An action with no observation prints `Observation: (none)`; observations that match no action (including duplicate ids and observations on a final step) print after the pairs | Nothing is silently dropped; pairing is by position, each observation used once. |
| D3 | Arguments print as `name(key='value', ...)` | Non-object arguments print `name(<non-object>)`; values are capped at 80 chars plus `...`; URL strings (any scheme case, leading space, nested in lists/dicts) lose query, fragment and userinfo (cut at the last `@`); an unparsable http(s) URL prints `<invalid-url>`; tool names and argument keys are flattened to one line | Rendering must never raise or echo credentials. |
| D4 | Text format shown for single-line text | Continuation lines of question, thought, observation and final answer are indented 4 spaces | Untrusted page text cannot forge a `Step N`, `Final Answer:` or `(stopped...)` line. |
| D5 | JSON "observations are the full stored text" (arguments not mentioned) | JSON keeps arguments exactly as stored, including URL query strings | Archive fidelity. A saved JSON trace can therefore hold tokens, so the S5-T5 secret scan must cover `docs/traces/*.json`. |
| D6 | `save_trace` raises `FileExistsError` if the file exists | Also raises `NotADirectoryError` if the parent path is a file; writes UTF-8 with LF newlines on every platform | Stops the CLI misreporting it as an overwrite problem; trace files are byte-identical across platforms. |
