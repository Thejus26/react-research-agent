# Spec S3-T6: Loop Logging

- **Task**: S3-T6 `loop-logging` · Sprint 3 ReAct Loop · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Legacy ref**: 6.2
- **Depends on**: S3-T5 `reasoning-trace`
- **Branch**: `feature/loop-logging`

## Goal
Each ReAct step and each tool call leaves one structured log line with names and timings, and no secrets or full prompts. Libraries create loggers only; `cli.py` configures them (S5-T3).

## Deliverables
1. `src/assistant/agent.py` (step and error log lines)
2. `src/assistant/tools/registry.py` (tool-call log line, argument summary)
3. `tests/test_logging.py`

## Key Signatures
```python
# agent.py and tools/registry.py
logger = logging.getLogger(__name__)

# registry.py (private)
def _summarize_arguments(arguments: Any, max_len: int = 80) -> str: ...
```

## Behavior / Design Notes
Log lines follow [`coding-standards.md`](../coding-standards.md) section 6.

| Level | Where | Line |
|---|---|---|
| INFO | `agent.py`, after each iteration | `react_step step=%d thought_chars=%d actions=%s` (`actions` is a comma-separated list of tool names, or `final` for the answering step) |
| INFO | `registry.py`, after each execution | `tool_call name=%s args=%s duration_ms=%.0f ok=%s result_chars=%d` |
| WARNING | `registry.py`, when a tool fails | the same fields with `ok=False` and `error=<ExceptionClassName>` |
| WARNING | `agent.py` | the `observation_truncated` line from S3-T4 |
| ERROR | `agent.py`, once when an `LLMError` escapes `run()` | `llm_error step=%d type=%s` |
| DEBUG | `agent.py` | full thought text for the step (never keys, headers or prompts) |

- **Division of work:** the registry times the tool (it runs the function), so it owns `tool_call`. The agent owns `react_step`, truncation and the LLM error line. The LLM client only logs retries at WARNING (S2-T1), so an API failure is logged at ERROR exactly once, by the agent.
- Tools log their own empty-result `WARNING` (for example "no results") in S4-T3 and S4-T4.
- `_summarize_arguments`: for a dict, `key=value` pairs separated by commas, each value cut to a few dozen characters. A string value that looks like a URL (`http://` or `https://`) has its **query string and fragment removed**, because they can carry tokens. Non-dict input becomes `<non-object>`. The whole summary is capped at `max_len`.
- Never log: API keys, request headers, full prompts or messages, tool result content, or the user's question beyond its length. Log lengths and names instead of content.
- Timing uses `time.perf_counter()`.
- No `print`, no `basicConfig` in library code.

## Errors
Logging must never raise or change behavior. A failing tool still raises as before; the log line is written before the exception is re-raised.

## Test Scenarios (Definition of Done)
Use `caplog` at `DEBUG`.
1. A two-step run (tool call, then answer) logs `react_step step=1 ... actions=echo` and `react_step step=2 ... actions=final`, and one `tool_call ... ok=True` line.
2. A failing tool logs a `tool_call ... ok=False` line at WARNING, with the exception class name but not the exception text.
3. Latency is present and numeric in the `tool_call` line.
4. `_summarize_arguments({"url": "https://example.com/a?token=abc#x"})` does not contain `token` or `abc`; long values are cut; non-dict input is handled.
5. No log record contains tool result text, the system prompt, the user's question, or a configured fake API key (run a scenario with a secret-looking string in the question and result, then assert absence).
6. An `LLMError` from the fake LLM produces exactly one ERROR record, and the exception still propagates.
7. Importing `assistant.agent` and `assistant.tools.registry` does not configure logging (root logger has no new handlers).

## Subtasks
- [ ] S3-T6.1 Add the log calls in `agent.py` and `registry.py`, and `_summarize_arguments`.
- [ ] S3-T6.2 Write the `caplog` tests, including the no-secrets check.

## Out of Scope
Configuring handlers, format or level (S5-T3), log files, and metrics.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
