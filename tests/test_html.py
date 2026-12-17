"""Tests for HTML-to-text extraction in assistant.tools._html."""

from __future__ import annotations

import pytest

from assistant.tools._html import ExtractedPage, extract_text


def test_simple_page_extracts_title_and_paragraph() -> None:
    html = (
        "<html><head><title>Hello World</title></head><body><p>First paragraph.</p></body></html>"
    )
    result = extract_text(html)

    assert result == ExtractedPage(title="Hello World", text="First paragraph.")


def test_dropped_tags_and_inline_attributes_excluded() -> None:
    html = """
    <html>
      <head><style>.a { color: red; }</style></head>
      <body>
        <nav>Home | About</nav>
        <script>console.log("secret_js");</script>
        <noscript>Enable JS</noscript>
        <p onclick="alert('evil_onclick')">Visible text</p>
        <footer>Copyright 2026</footer>
      </body>
    </html>
    """
    result = extract_text(html)

    assert result.text == "Visible text"
    for forbidden in ("secret_js", "color: red", "Enable JS", "Home | About", "Copyright", "evil"):
        assert forbidden not in result.text


def test_headings_paragraphs_and_list_items_layout() -> None:
    html = """
    <h1>Main Title</h1>
    <p>Intro paragraph.</p>
    <ul>
      <li>First item</li>
      <li>Second item</li>
    </ul>
    """
    result = extract_text(html)

    assert result.text == "Main Title\nIntro paragraph.\n- First item\n- Second item"


def test_table_rows_joined_with_pipe() -> None:
    html = """
    <table>
      <tr><th>City</th><th>Population</th></tr>
      <tr><td>Tokyo</td><td>14M</td></tr>
      <tr><td>Delhi</td><td>11M</td></tr>
      <tr><td>Paris</td><td>2M</td></tr>
    </table>
    """
    result = extract_text(html)

    assert result.text == "City | Population\nTokyo | 14M\nDelhi | 11M\nParis | 2M"


def test_html_entities_decoded() -> None:
    html = "<p>Tom &amp; Jerry&nbsp;It&#8217;s great</p>"
    result = extract_text(html)

    assert result.text == "Tom & Jerry It\u2019s great"


def test_broken_markup_does_not_raise_and_returns_text_before_unclosed_script() -> None:
    html = "<p>Before break</div><p>Still here<script>never closed"
    result = extract_text(html)

    assert result.text == "Before break\nStill here"
    assert "never closed" not in result.text


def test_empty_and_script_only_pages_return_empty() -> None:
    assert extract_text("") == ExtractedPage(title="", text="")
    assert extract_text("<script>var x = 1;</script>") == ExtractedPage(title="", text="")


def test_display_none_text_is_kept_because_css_is_not_evaluated() -> None:
    # CSS is not evaluated; defense against hidden prompt injection is treating
    # all tool output as untrusted data rather than instructions.
    html = '<div style="display:none">Hidden text</div><p>Visible</p>'
    result = extract_text(html)

    assert result.text == "Hidden text\nVisible"


def test_non_string_input_raises_type_error() -> None:
    with pytest.raises(TypeError):
        extract_text(b"<html></html>")  # type: ignore[arg-type]


# -- unclosed tags (HT-1) --------------------------------------------------------------------


def test_omitted_head_close_does_not_hide_body() -> None:
    result = extract_text("<html><head><title>x</title><body><p>Hello</p>")

    assert result == ExtractedPage(title="x", text="Hello")


def test_unclosed_head_ended_by_body_content_tag() -> None:
    result = extract_text("<head><title>x</title><p>Hello</p>")

    assert result == ExtractedPage(title="x", text="Hello")


def test_unclosed_title_ends_at_next_tag() -> None:
    result = extract_text("<title>Foo<body><p>text</p>")

    assert result == ExtractedPage(title="Foo", text="text")


def test_title_is_capped() -> None:
    result = extract_text("<title>" + "a" * 1000)

    assert len(result.title) == 300


def test_unclosed_nav_hides_text_up_to_body_end_but_not_text_after_it() -> None:
    # Known limit (see module docstring): an unclosed nav cannot be told from content.
    result = extract_text("<body><p>Before</p><nav>menu<p>inside</p></body><p>After</p>")

    assert result.text == "Before\nAfter"


def test_nested_and_stray_dropped_tags() -> None:
    result = extract_text("</nav><p>A</p><nav><nav>x</nav>y</nav><p>B</p></nav>")

    assert result.text == "A\nB"


def test_void_elements_inside_dropped_tag_are_ignored() -> None:
    result = extract_text("<nav>a<br>b<img src=x>c</nav><p>Kept</p>")

    assert result.text == "Kept"


def test_uppercase_tags_and_comments() -> None:
    result = extract_text("<P>One</P><SCRIPT>x()</SCRIPT><!-- hidden comment --><P>Two</P>")

    assert result.text == "One\nTwo"


# -- never raises (HT-2) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "html",
    ["<![foo]>", "<![", "<!", "<", "<<>>", "\x00\xff<<>>", "<![CDATA[x", "<!DOCTYPE", "</", "<a "],
)
def test_malformed_input_never_raises(html: str) -> None:
    assert isinstance(extract_text(html), ExtractedPage)


def test_malformed_marked_section_keeps_following_text() -> None:
    assert extract_text("<![foo]><p>after</p>").text == "after"


def test_deeply_nested_dropped_tags_do_not_raise() -> None:
    assert extract_text("<nav>" * 5000 + "x").text == ""


# -- tables (HT-3, HT-4) ---------------------------------------------------------------------


def test_empty_cells_are_kept_so_columns_stay_aligned() -> None:
    result = extract_text("<table><tr><td>a</td><td></td><td>c</td></tr></table>")

    assert result.text == "a |  | c"


def test_fully_empty_row_is_skipped() -> None:
    result = extract_text("<table><tr><td></td><td> </td></tr><tr><td>x</td></tr></table>")

    assert result.text == "x"


def test_paragraphs_and_br_inside_a_cell_are_separated() -> None:
    result = extract_text("<table><tr><td><p>a</p><p>b</p></td><td>c<br>d</td></tr></table>")

    assert result.text == "a b | c d"


def test_cells_without_a_row_are_separated() -> None:
    assert extract_text("<td>a</td><td>b</td>").text == "a | b"


def test_text_between_row_and_cell_is_not_emitted_out_of_order() -> None:
    result = extract_text("<table><tr>stray<td>a</td></tr><tr><td>b</td></tr></table>")

    assert result.text == "stray | a\nb"


def test_nested_table_is_flattened_into_its_cell() -> None:
    html = (
        "<table><tr><td>outer<table><tr><td>in1</td><td>in2</td></tr></table></td>"
        "<td>z</td></tr></table>"
    )

    assert extract_text(html).text == "outer in1 in2 | z"


def test_table_text_follows_surrounding_paragraphs_on_separate_lines() -> None:
    result = extract_text("<p>Before</p><table><tr><td>a</td></tr></table>After")

    assert result.text == "Before\na\nAfter"


def test_list_inside_a_cell_stays_in_the_cell() -> None:
    result = extract_text("<table><tr><td><ul><li>x</li><li>y</li></ul></td></tr></table>")

    assert result.text == "- x - y"


def test_empty_list_item_leaves_no_marker_line() -> None:
    assert extract_text("<ul><li></li><li>x</li></ul>").text == "- x"


# -- titles (HT-5) ---------------------------------------------------------------------------


def test_title_inside_svg_does_not_leak_into_page_title() -> None:
    result = extract_text("<svg><title>Icon</title></svg><title>Real</title><p>hi</p>")

    assert result == ExtractedPage(title="Real", text="hi")


def test_only_first_title_is_used_and_later_ones_leave_no_text() -> None:
    result = extract_text("<title>One</title><title>Two</title><p>hi</p>")

    assert result == ExtractedPage(title="One", text="hi")


# -- layout (HT-6, HT-7) ---------------------------------------------------------------------


def test_definition_list_and_blockquote_are_separate_lines() -> None:
    result = extract_text("<dl><dt>A</dt><dd>B</dd></dl><blockquote>Q</blockquote>")

    assert result.text == "A\nB\nQ"


def test_pre_keeps_line_breaks_and_indentation() -> None:
    html = "<p>Code:</p><pre>def f():\n    return 1\n</pre><p>Done</p>"

    assert extract_text(html).text == "Code:\ndef f():\n    return 1\nDone"


def test_pre_with_inline_tags_stays_together() -> None:
    html = "<pre><code><span>a = </span><span>1</span>\nb = 2</code></pre>"

    assert extract_text(html).text == "a = 1\nb = 2"


def test_unclosed_pre_is_emitted() -> None:
    assert extract_text("<pre>x\n  y").text == "x\n  y"
