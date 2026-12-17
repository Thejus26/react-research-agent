"""Extract readable text and title from HTML documents.

Library decision: uses Python's standard-library ``html.parser.HTMLParser``
with ``convert_charrefs=True``. No third-party HTML parser (such as
``beautifulsoup4``) is needed for extracting titles, headings, paragraphs,
lists, and tables.

Behavior worth knowing:

* CSS is never evaluated, so text inside ``<div style="display:none">`` is kept.
  Fetched pages are untrusted data; the agent loop treats all tool output as data.
* Whitespace is collapsed with ``str.split()``, so ``&nbsp;`` becomes a plain
  space. Only ``<pre>`` blocks keep their line breaks and indentation.
* No length cap and no control or invisible character removal happens here;
  the caller (``fetch``) applies ``clean_text``.
* Recovery from unclosed tags: an unclosed ``<head>`` ends at the first body
  content, and an unclosed ``<title>`` ends at the next tag. Other dropped
  containers (``nav``, ``footer``, ``aside``, ``form``...) cannot be told apart
  from content, so an unclosed one hides text up to ``</body>`` or ``</html>``.
* Never raises on bad markup: parser failures return the text found so far.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from html.parser import HTMLParser

logger = logging.getLogger(__name__)

_MAX_TITLE_CHARS = 300

_DROPPED_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "iframe",
        "nav",
        "footer",
        "aside",
        "form",
        "head",
    }
)
# Tags that may legitimately appear inside <head>; any other start tag ends an unclosed head.
_HEAD_TAGS = frozenset(
    {"html", "head", "title", "meta", "link", "base", "style", "script", "noscript", "template"}
)
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "br",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "pre",
        # Beyond the spec list: without these, <dt>A</dt><dd>B</dd> runs together as "AB".
        "ul",
        "ol",
        "dl",
        "dt",
        "dd",
        "table",
        "caption",
        "blockquote",
        "figure",
        "figcaption",
        "header",
        "main",
        "address",
        "hr",
    }
)
_CELL_TAGS = frozenset({"td", "th"})


@dataclass(frozen=True)
class ExtractedPage:
    """Extracted title and readable text from an HTML page."""

    title: str
    text: str


class _HtmlTextExtractor(HTMLParser):
    """HTMLParser subclass that extracts title and readable block/table text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._drop_stack: list[str] = []
        self._title_open = False
        self._title_parts: list[str] = []
        self._title_target: list[str] = []
        self._lines: list[str] = []
        self._current_line: list[str] = []
        self._table_depth = 0
        self._in_tr = False
        self._in_cell = False
        self._cell_parts: list[str] = []
        self._row_cells: list[str] = []
        self._pre_depth = 0
        self._pre_parts: list[str] = []

    def parse_marked_section(self, i: int, report: bool = True) -> int:
        """Skip malformed ``<![...]>`` sections instead of raising ``AssertionError``."""
        try:
            return super().parse_marked_section(i, report)
        except AssertionError:
            end = self.rawdata.find(">", i)
            return end + 1 if end != -1 else -1

    # -- buffers ---------------------------------------------------------------------------

    def _flush_line(self) -> None:
        if self._current_line:
            line = " ".join("".join(self._current_line).split())
            if line and line != "-":  # an empty <li> leaves only its marker
                self._lines.append(line)
            self._current_line.clear()

    def _flush_cell(self) -> None:
        if self._in_cell:
            self._row_cells.append(" ".join("".join(self._cell_parts).split()))
            self._cell_parts.clear()
            self._in_cell = False

    def _flush_row(self) -> None:
        self._flush_cell()
        if any(self._row_cells):
            self._lines.append(" | ".join(self._row_cells).rstrip())
        self._row_cells.clear()
        self._in_tr = False

    def _emit_pre(self) -> None:
        text = "".join(self._pre_parts).replace("\r\n", "\n").replace("\r", "\n")
        self._pre_parts.clear()
        lines = [line.rstrip() for line in text.strip("\n").split("\n")]
        if any(lines):
            self._lines.extend(lines)

    def _end_pre(self) -> None:
        if self._pre_depth:
            self._pre_depth -= 1
            if not self._pre_depth:
                self._emit_pre()

    def _close_title(self) -> None:
        self._title_open = False

    def _break(self) -> None:
        """Start a new line (or, inside a table cell or <pre>, add a separator)."""
        if self._pre_depth:
            self._pre_parts.append("\n")
        elif self._in_cell:
            self._cell_parts.append(" ")
        else:
            if self._in_tr:
                self._flush_row()
            self._flush_line()

    # -- parser callbacks ------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        self._close_title()  # a title never contains tags, so any tag ends an unclosed one
        if tag == "body" or (self._drop_stack == ["head"] and tag not in _HEAD_TAGS):
            self._drop_stack.clear()  # the head was never closed

        if tag == "title":
            if not self._drop_stack or self._drop_stack == ["head"]:
                self._title_open = True
                # Only the first non-empty title counts; later ones are swallowed.
                self._title_target = [] if self._title_parts else self._title_parts
            return
        if tag in _DROPPED_TAGS:
            self._drop_stack.append(tag)
            return
        if self._drop_stack:
            return

        if tag == "table":
            self._table_depth += 1
            self._break()
        elif tag == "tr":
            if self._table_depth <= 1:
                self._flush_row()
                self._flush_line()
                self._in_tr = True
            else:
                self._break()
        elif tag in _CELL_TAGS:
            if self._table_depth <= 1:
                self._flush_cell()
                if not self._in_tr:  # cell outside a row: start an implicit row
                    self._flush_line()
                    self._in_tr = True
                self._in_cell = True
            else:
                self._break()
        elif tag == "li":
            self._break()
            marker = self._pre_parts if self._pre_depth else self._active_buffer()
            marker.append("- ")
        elif tag == "pre":
            self._break()
            if not self._in_cell:
                self._pre_depth += 1
        elif tag in _BLOCK_TAGS:
            self._break()

    def handle_endtag(self, tag: str) -> None:
        self._close_title()
        if tag in ("body", "html"):
            self._drop_stack.clear()
            return
        if self._drop_stack:
            if tag in self._drop_stack:
                idx = len(self._drop_stack) - 1 - self._drop_stack[::-1].index(tag)
                del self._drop_stack[idx:]
            return

        if tag == "table":
            if self._table_depth > 1:
                self._table_depth -= 1
                self._break()
            elif self._table_depth == 1:
                self._flush_row()
                self._table_depth = 0
                self._flush_line()
        elif tag == "tr":
            if self._table_depth <= 1:
                self._flush_row()
            else:
                self._break()
        elif tag in _CELL_TAGS:
            if self._table_depth <= 1:
                self._flush_cell()
            else:
                self._break()
        elif tag == "pre":
            self._end_pre()
            self._break()
        elif tag in _BLOCK_TAGS:
            self._break()

    def handle_data(self, data: str) -> None:
        if self._title_open:
            self._title_target.append(data)
        elif self._drop_stack:
            return
        elif self._pre_depth:
            self._pre_parts.append(data)
        elif self._in_cell:
            self._cell_parts.append(data)
        elif self._in_tr:
            if data.strip():  # text between <tr> and a cell becomes an implicit cell
                self._in_cell = True
                self._cell_parts.append(data)
        else:
            self._current_line.append(data)

    def _active_buffer(self) -> list[str]:
        return self._cell_parts if self._in_cell else self._current_line

    def result(self) -> ExtractedPage:
        """Finalize buffered text and return the ``ExtractedPage``."""
        self._close_title()
        if self._pre_depth:
            self._pre_depth = 0
            self._emit_pre()
        self._flush_row()
        self._flush_line()
        title = " ".join("".join(self._title_parts).split())[:_MAX_TITLE_CHARS].rstrip()
        return ExtractedPage(title=title, text="\n".join(self._lines))


def extract_text(html: str) -> ExtractedPage:
    """Extract the title and readable text from an HTML string.

    Pure and best-effort: malformed markup never raises, and a page with no readable
    text returns ``ExtractedPage(title="", text="")``. See the module docstring for how
    hidden (CSS) text, whitespace and unclosed tags are treated.

    Raises:
        TypeError: if ``html`` is not a ``str`` (a programming error).
    """
    if not isinstance(html, str):
        raise TypeError("html must be a str")
    if not html:
        return ExtractedPage(title="", text="")

    parser = _HtmlTextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        # HTMLParser can raise on rare malformed input; keep what was parsed so far.
        logger.debug("html parsing stopped early; returning partial text", exc_info=True)
    return parser.result()
