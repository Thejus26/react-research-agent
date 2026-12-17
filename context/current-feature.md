# Current Feature: html-to-text

## Status
In Progress

## Goals
Spec: `context/specs/html-to-text.md` (S4-T2, Sprint 4, ~2 h). Branch: `feature/html-to-text`. Depends on S2-T3 `text-cleaning` (done).

A pure function that turns downloaded HTML into the readable text a model needs (title, headings, paragraphs, lists, tables) without scripts, styles or page furniture.

### Deliverables
1. `src/assistant/tools/_html.py`
2. `tests/test_html.py`
3. Library decision recorded in the `_html.py` module docstring (`requirements.txt` only if a library turns out to be needed)

### Key Signatures
```python
@dataclass(frozen=True)
class ExtractedPage:
    title: str
    text: str

def extract_text(html: str) -> ExtractedPage: ...
```
Consumer: `fetch` (S4-T3) calls `extract_text`, then `clean_text(text, max_chars)` from `assistant.tools._text` (applies the length cap and removes control and invisible characters). `extract_text` does neither.

### Behavior
- **Library**: standard-library `html.parser.HTMLParser` with `convert_charrefs=True`. Add `beautifulsoup4` (pinned) only if the table tests show the standard parser cannot cope, and record why.
- **Dropped with contents** (tracked by tag depth, so an unclosed tag does not hide the rest of the page): `script`, `style`, `noscript`, `template`, `svg`, `iframe`, `nav`, `footer`, `aside`, `form`, `head` (except `title`), HTML comments.
- **Kept**: `<title>` text as `title`; all other visible text.
- **Layout**: `p`, `div`, `section`, `article`, `br`, `li`, `h1`..`h6`, `tr`, `pre` start a new line; `li` lines begin with `- `; headings are plain lines; each table row is one line with cells joined by ` | `.
- **Never raises** on bad markup (unclosed tags, stray end tags, binary junk). Empty or text-free page returns `ExtractedPage(title="", text="")`. Non-string input may raise `TypeError`.

### Errors
None for content. `TypeError` for non-string input only (programming error). No `AssistantError` subclass is involved; failures to fetch are `fetch`'s concern.

### Test Scenarios (Definition of Done) — `tests/test_html.py`, offline, no fakes needed
1. Simple page: title and paragraph text extracted, tags gone.
2. `script`, `style`, `noscript`, `nav`, `footer` contents absent; an inline `onclick` attribute value never appears.
3. Headings, paragraphs and list items each on their own line; list items start with `- `.
4. Population-style table (header + 3 data rows) becomes 4 lines with ` | ` between cells.
5. Entities decoded (`&amp;`, `&nbsp;`, `&#8217;`).
6. Broken markup (unclosed `<p>`, stray `</div>`, `<script>` never closed) does not raise and returns the text before the break.
7. Empty string and script-only page give empty title and text.
8. `<div style="display:none">` text is **kept**; the test documents that CSS is not evaluated and the defense is treating all tool output as data (S4-T6).

### Subtasks
- [ ] S4-T2.1 Implement the extractor.
- [ ] S4-T2.2 Record the dependency decision (standard library or a pinned library).
- [ ] S4-T2.3 Write the tests.

## Notes
- **Imports**: standard library only (`html.parser`, `dataclasses`). No `httpx`, no `models`, no other `tools` modules, no network or file access.
- **Boundaries**: sits beside `_text.py` and `_urlguard.py` in `src/assistant/tools/`; underscore prefix marks it as an internal helper, not a registered tool. It must not import `_text` (the caller composes them).
- **Logging**: none needed (pure function). No `print`.
- **Standards**: type hints everywhere, docstrings on public items, ruff line length 100, `mypy src`, no bare `except`. `HTMLParser` subclass methods need full signatures for mypy.
- **Quality gates** (all through `.venv`): `-m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`. Baseline before this feature: 332 tests.
- **Out of scope**: JavaScript, rendering, PDF/other formats, content-scoring boilerplate removal, CSS evaluation.
- **Next after this**: `fetch-tool` (S4-T3).
- **Deviations**: fill in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **url-guard** (2026-12-17): Added `default_resolver` and `check_url` SSRF guard in `src/assistant/tools/_urlguard.py` and hostile-URL unit tests in `tests/test_urlguard.py`; all 4 quality gates passing (332 tests).
- **live-llm-smoke-test** (2026-12-16): Added opt-in `@pytest.mark.live` smoke tests (`test_live_llm_returns_text`, `test_live_llm_returns_tool_request`) in `tests/test_live_llm.py`, verified live run against `openai/gpt-oss-120b` (2 passed), and recorded the run in `README.md`; all 4 quality gates passing (299 tests).
- **search-api-decision** (2026-12-16): Chose Tavily Search API in `docs/search-api.md`, added `context/research/search-api-choice.md`, `tests/fixtures/search_sample.json` & `search_empty.json`, and updated `.env.example`, `config-loading.md`, `project-overview.md`, and `spec-roadmap.md`; all 4 quality gates passing (297 tests).
- **text-cleaning** (2026-12-16): Added `clean_text` and `truncation_marker` in `src/assistant/tools/_text.py` and `tests/test_text.py` (14 tests); all 4 quality gates passing (297 tests).
- **loop-logging** (2026-12-16): Added structured `tool_call` logging and `_summarize_arguments` in `src/assistant/tools/registry.py`, `react_step` / `react_thought` / `llm_error` logging in `src/assistant/agent.py`, and `tests/test_logging.py`; all 4 quality gates passing (244 tests).
