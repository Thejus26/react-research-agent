# Spec S2-T3: Text Cleaning

- **Task**: S2-T3 `text-cleaning` · Sprint 2 LLM Client & Tool Registry · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T1 `project-environment`
- **Branch**: `feature/text-cleaning`

## Goal
One shared function that cleans any text from outside services (search snippets, page text) before it reaches the model: no control or invisible characters, tidy whitespace, and a length cap with a visible marker.

## Deliverables
1. `src/assistant/tools/_text.py`
2. `tests/test_text.py`

## Key Signatures
```python
def truncation_marker(dropped: int) -> str: ...     # "... [truncated, 1234 more characters]"
def clean_text(text: str, max_chars: int) -> str: ...
```

## Behavior / Design Notes
- Steps, in order:
  1. Normalize line endings (`\r\n` and `\r` to `\n`).
  2. Drop characters in the Unicode categories `Cc` (control, except `\n` and `\t`), `Cf` (format: zero-width space and joiner, bidi override and isolate marks, BOM), `Cs` and `Co`. Invisible characters are a way to hide instructions from a human reader, so they are removed.
  3. Replace tabs and runs of spaces with one space; strip spaces at line ends.
  4. Collapse three or more newlines into two; strip the whole text.
  5. If longer than `max_chars`, keep the first `max_chars` characters (then strip trailing whitespace) and append `truncation_marker(dropped)`, where `dropped` is the number of characters removed. The result can be longer than `max_chars` by the marker length. This is documented so callers budget for it.
- `max_chars` must be `>= 1`; otherwise `ValueError`.
- Never changes the visible meaning of ordinary text. No Unicode normalization (NFKC would change characters such as `fi` ligatures and superscripts, which matters for numbers).
- The marker text is the same format the agent uses in S3-T4 (`agent.py` cannot import from `tools/`, so the format is duplicated on purpose and both are tested).
- Standard library only (`unicodedata`, `re`). Imports nothing else from the package.

## Errors
`ValueError` for `max_chars < 1`. It never raises for weird input; empty input returns `""`.

## Test Scenarios (Definition of Done)
1. Plain text is returned unchanged (except trimmed).
2. `\x00`, `\x1b[31m`-style escape characters and other control characters are removed; `\n` and `\t` handling follows the steps above.
3. Zero-width space (`​`), zero-width joiner, right-to-left override (`‮`) and BOM (`﻿`) are removed.
4. Runs of spaces and tabs collapse; blank-line runs collapse to one blank line; `\r\n` becomes `\n`.
5. Text of exactly `max_chars` is untouched; one character more gets the marker with the right count.
6. Empty and whitespace-only input return `""`.
7. `max_chars=0` raises `ValueError`.
8. Digits, accents and non-Latin text (for example Malayalam) survive unchanged.

## Subtasks
- [ ] S2-T3.1 Implement `clean_text` and `truncation_marker`.
- [ ] S2-T3.2 Write the tests.

## Out of Scope
HTML handling (S4-T2), URL checks (S4-T1), and the agent-level observation cap (S3-T4).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
