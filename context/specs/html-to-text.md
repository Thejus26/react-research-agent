# Spec S4-T2: HTML to Text

- **Task**: S4-T2 `html-to-text` · Sprint 4 Research Tools · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S2-T3 `text-cleaning`
- **Branch**: `feature/html-to-text`

## Goal
Turn a downloaded HTML page into the readable text a model needs (title, headings, paragraphs, lists, tables) without scripts, styles or page furniture.

## Deliverables
1. `src/assistant/tools/_html.py`
2. `tests/test_html.py`
3. A note in the module docstring (and `requirements.txt` only if needed) recording the library decision

## Key Signatures
```python
@dataclass(frozen=True)
class ExtractedPage:
    title: str
    text: str

def extract_text(html: str) -> ExtractedPage: ...
```

## Behavior / Design Notes
- **Library decision:** start with the standard library `html.parser.HTMLParser`. It needs no new dependency (`ai-interaction.md`: every package needs a reason). Add a library (for example `beautifulsoup4`) only if the tests on real-looking pages (especially tables) show the standard parser cannot do the job; if so, record why in the docstring and pin it.
- **Dropped with their contents:** `script`, `style`, `noscript`, `template`, `svg`, `iframe`, `nav`, `footer`, `aside`, `form`, `head` (except `title`), and HTML comments. Tracking is by tag depth, so an unclosed tag does not hide the rest of the page.
- **Kept:** the `<title>` text as `title`; all visible text elsewhere.
- **Structure for readability:**
  - block elements (`p`, `div`, `section`, `article`, `br`, `li`, `h1`..`h6`, `tr`, `pre`) start a new line;
  - list items begin with `- `;
  - headings are kept as plain lines (no Markdown markers needed);
  - **table rows become one line each, cells separated by ` | `**. This matters for questions like "compare the populations of the three largest cities", where the answer sits in a table.
- Character references (`&amp;`, `&#8217;`) are decoded (`convert_charrefs=True`).
- **Never raises** on bad HTML: unclosed tags, stray end tags, nesting errors and binary junk produce best-effort text. An empty or text-free page returns `ExtractedPage(title="", text="")`.
- The function does **not** apply the final length cap or character cleaning; `fetch` calls `clean_text` on the result (S4-T3).
- Pure function: no network, no file access. Imports: standard library only.

## Errors
None raised for content. `TypeError` for non-string input is acceptable (programming error).

## Test Scenarios (Definition of Done)
1. A simple page: the title and the paragraph text are extracted; tags are gone.
2. `script`, `style`, `noscript`, `nav` and `footer` contents are absent; an inline `onclick` attribute text never appears.
3. Headings, paragraphs and list items each land on their own lines; list items start with `- `.
4. A table with a header row and three data rows becomes four lines with ` | ` between cells (use a population-style table).
5. Entities are decoded (`&amp;`, `&nbsp;`, `&#8217;`).
6. Broken markup (unclosed `<p>`, stray `</div>`, a dropped tag left open such as `<script>` without a close) does not raise and still returns the text before the break.
7. An empty string and a page with only scripts return empty title and text.
8. Hidden-instruction pattern: text inside `<div style="display:none">` is **kept** (the parser does not evaluate CSS) and the test documents this; the defense is the loop treating all tool output as data (S4-T6).

## Subtasks
- [ ] S4-T2.1 Implement the extractor.
- [ ] S4-T2.2 Record the dependency decision (standard library or a pinned library).
- [ ] S4-T2.3 Write the tests.

## Out of Scope
Executing JavaScript, rendering, PDF or other formats, boilerplate removal by content scoring, and evaluating CSS.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
