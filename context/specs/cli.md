# Spec S5-T3: CLI

- **Task**: S5-T3 `cli` · Sprint 5 CLI, Questions & Delivery · ~2.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S5-T1 `research-system-prompt`, S5-T2 `trace-rendering`, S4-T5 `default-registry`, S3-T6 `loop-logging`, S2-T1 `llm-client`
- **Branch**: `feature/cli`

## Goal
`python -m assistant "<question>"` prints the answer. Options show or save the reasoning trace, and every expected failure ends with a clear message and a non-zero exit code, never a traceback or a secret.

## Deliverables
1. `src/assistant/cli.py`
2. `src/assistant/__main__.py` (`raise SystemExit(main())`)
3. `tests/test_cli.py`

## Key Signatures
```python
def main(argv: Sequence[str] | None = None, *, llm: LLMClient | None = None,
         registry: ToolRegistry | None = None) -> int: ...
```
`llm` and `registry` are injection points for tests; real runs leave them `None` and `main` builds them from the settings.

## Behavior / Design Notes
- **Usage:** `python -m assistant [question] [--trace] [--save-trace PATH] [-v | -vv]`.
  - With a `question`: run once, print the answer.
  - Without one: a small interactive prompt (`> `). Each line is a question on the **same** agent (history persists); an empty line, `exit`, `quit` or end-of-input ends it.
  - `--trace`: print the rendered trace after the run.
  - `--save-trace PATH`: save the trace with `save_trace` (text, or JSON if the path ends in `.json`). Refuses to overwrite an existing file (reports it, exit code 1).
  - `-v` sets log level INFO, `-vv` DEBUG; the default is WARNING.
- **Streams:** the **answer goes to stdout**; the trace, log lines and error messages go to **stderr**. So `python -m assistant "q" > answer.txt` captures only the answer.
- **Wiring** (the only module that does this): `load_settings()` -> `build_llm_client(settings)` -> `build_default_registry(settings)` -> `Agent(llm, registry, max_iterations=settings.max_iterations, max_observation_chars=settings.max_observation_chars)`.
- **Logging** is configured here and nowhere else: `logging.basicConfig(level=..., stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s %(message)s")`. It runs once per `main`.
- **`print` is allowed only in this module** (the per-file ruff ignore for `T20`).
- **Exit codes:**
  | Code | When |
  |---|---|
  | 0 | an answer was printed |
  | 1 | `LLMError` (message names the class and status, no body or key), `MaxIterationsError` (says the step limit was reached), a trace file that already exists |
  | 2 | `ConfigError` (message from the error, tells the user to check `.env`), usage errors (argparse) |
  | 130 | `KeyboardInterrupt` |
  Unexpected exceptions are not caught (a traceback for a real bug is correct), except that the settings error path never prints values.
- **On `MaxIterationsError`**, if `--trace` or `--save-trace` was given, the trace carried by the exception is still printed or saved. This is the case you most want to read.
- Empty or whitespace-only question on the command line: usage error, exit 2.
- The interactive mode keeps going after a `MaxIterationsError` or `LLMError` (prints the message, continues); the agent's atomic-run rule (S3-T3) leaves the history valid.

## Errors
Maps `ConfigError`, `LLMError`, `MaxIterationsError` as above. `ToolError` never reaches the CLI (the loop converts it to observations).

## Test Scenarios (Definition of Done)
Use `FakeLLM`, a registry built on `MockTransport` and `capsys`/`caplog`. No real settings or `.env` (monkeypatch the environment and `load_settings` input).
1. `main(["what is 2+2"], llm=fake, registry=reg)` returns 0 and stdout is exactly the final answer plus a newline.
2. `--trace` prints the rendered trace to stderr and not to stdout.
3. `--save-trace tmp/t.txt` writes the file; running again without removing it returns 1 and the file is unchanged; a `.json` path writes valid JSON.
4. A scripted `APIError` returns 1, prints a clear message to stderr, and prints no traceback and no key.
5. A scripted never-ending tool loop returns 1 with the step-limit message; with `--trace` the partial trace is still shown.
6. Missing `LLM_API_KEY` returns 2 with a message that names the variable and does not contain any value.
7. An empty question argument returns 2.
8. Interactive mode (feed input lines with monkeypatched `input`): two questions are answered on one agent (the second LLM call sees the first exchange in `messages`); `exit` ends with 0.
9. `-vv` makes DEBUG records appear on stderr; the default level hides INFO.
10. `print(` appears in no module other than `cli.py` (read the source files in the test and check).

## Subtasks
- [ ] S5-T3.1 Implement argument parsing and wiring.
- [ ] S5-T3.2 Implement logging setup and error-to-exit-code mapping.
- [ ] S5-T3.3 Add `__main__.py` and the CLI tests.

## Out of Scope
Streaming output, a TUI, colors, config files, and a `--model` override (use `.env`).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | `--save-trace PATH` works in every mode | Interactive mode (no question) rejects `--save-trace` with exit 2; `--trace` still works there | Every question would save to the same path and the second would hit the no-overwrite rule |
| D2 | Interactive prompt via `input("> ")` | The `> ` prompt is printed to stderr, then `input()` is called with no argument | `input(prompt)` writes to stdout when not a TTY, which would break "answer only on stdout" |
| D3 | Unspecified | `main` sets `errors="replace"` on stdout/stderr | A non-cp1252 answer on redirected Windows stdout would crash with `UnicodeEncodeError` after a full run |
| D4 | Existing trace file → exit 1 (checked after the run) | The existence check also runs before the LLM call; every `OSError` from saving (incl. `NotADirectoryError`) → exit 1, message shows only the exception class | Fail fast without a wasted run; no traceback or path echoes on `PermissionError` etc. |
| D5 | `KeyboardInterrupt` → 130 | Also at the interactive prompt (EOF still ends with 0); prints "Interrupted." to stderr | Consistent exit code in both places |
| D6 | Unspecified | `httpx` and `httpcore` loggers are held at WARNING | `-v` would log full request URLs with model-chosen query strings |
| D7 | `llm`/`registry` injected → no settings needed | If only one is injected, `load_settings()` still runs for the other (unchanged) | Deferred (audit F8, low impact; no test uses a half-injected setup) |
| D8 | Unspecified | Terminal control characters in answers/traces are not stripped | Deferred (audit F9); candidate follow-up |
