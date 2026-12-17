"""Offline tests for the guarded `fetch` tool."""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator

from assistant.errors import InvalidArgumentsError, ToolExecutionError
from assistant.tools.fetch import FETCH_SCHEMA, make_fetch_tool
from assistant.tools.registry import ToolFunction, ToolRegistry
from tests.fakes import make_client

_PUBLIC_IP = "93.184.216.34"
_PRIVATE_IP = "10.0.0.5"
_INTERNAL_HOST = "internal.example.com"


def _fake_resolver(host: str) -> list[str]:
    """Resolve hostnames offline: one internal name maps to a private IP, the rest to public."""
    try:
        return [str(ipaddress.ip_address(host))]
    except ValueError:
        return [_PRIVATE_IP] if host == _INTERNAL_HOST else [_PUBLIC_IP]


def _tool(client: httpx.Client, **overrides: Any) -> ToolFunction:
    """Build a fetch tool with the default test caps; keyword overrides replace them."""
    options: dict[str, Any] = {
        "max_bytes": 10_000,
        "max_redirects": 3,
        "max_chars": 6000,
        "resolver": _fake_resolver,
    }
    options.update(overrides)
    return make_fetch_tool(client, **options)


def test_fetch_normal_html_returns_title_url_and_body_without_scripts() -> None:
    html = (
        "<html><head><title>Example Page</title>"
        "<script>alert('xss')</script></head>"
        "<body><h1>Hello</h1><p>World</p><script>bad()</script></body></html>"
    )
    client = make_client(
        {
            ("GET", "https://example.com/article"): httpx.Response(
                200, text=html, headers={"Content-Type": "text/html; charset=utf-8"}
            )
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    result = fetch("https://example.com/article?utm_source=test")

    assert "Title: Example Page" in result
    assert "URL: https://example.com/article\n" in result
    assert "utm_source" not in result
    assert "Hello" in result
    assert "World" in result
    assert "alert" not in result
    assert "bad()" not in result


def test_fetch_text_plain_and_unsupported_content_type() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/notes.txt"): httpx.Response(
                200, text="Plain text line 1\nLine 2", headers={"Content-Type": "text/plain"}
            ),
            ("GET", "https://example.com/doc.pdf"): httpx.Response(
                200, content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"}
            ),
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    plain = fetch("https://example.com/notes.txt")
    assert "URL: https://example.com/notes.txt" in plain
    assert "Plain text line 1" in plain

    with pytest.raises(ToolExecutionError, match="unsupported content type 'application/pdf'"):
        fetch("https://example.com/doc.pdf")


@pytest.mark.parametrize("status", [404, 500])
def test_fetch_http_error_status_omits_query(status: int) -> None:
    client = make_client(
        {("GET", "https://example.com/missing"): httpx.Response(status, text="err")}
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError) as exc_info:
        fetch("https://example.com/missing?secret=token123")

    msg = str(exc_info.value)
    assert f"HTTP {status}" in msg
    assert "secret" not in msg
    assert "token123" not in msg


def test_fetch_timeout_and_connect_error() -> None:
    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connect failed", request=request)

    client = make_client(
        {
            ("GET", "https://example.com/slow"): raise_timeout,
            ("GET", "https://example.com/down"): raise_connect,
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError, match="fetch failed: timed out"):
        fetch("https://example.com/slow")

    with pytest.raises(ToolExecutionError, match="fetch failed: could not connect"):
        fetch("https://example.com/down")


def test_fetch_byte_cap_stops_stream_and_appends_cut_marker() -> None:
    yielded_bytes = 0

    class ChunkStream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            nonlocal yielded_bytes
            for _ in range(20):
                chunk = b"A" * 50
                yielded_bytes += len(chunk)
                yield chunk

    def stream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=ChunkStream(),
            headers={"Content-Type": "text/plain", "Content-Length": "1000"},
        )

    client = make_client({("GET", "https://example.com/big"): stream_handler})
    fetch = make_fetch_tool(
        client, max_bytes=120, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    result = fetch("https://example.com/big")

    assert result.endswith("[page cut at 120 bytes]")
    assert "A" * 120 in result
    assert "A" * 121 not in result
    assert yielded_bytes <= 150  # stopped right after hitting 120 bytes (3 chunks of 50)


def test_fetch_byte_cut_note_survives_char_truncation() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/big"): httpx.Response(
                200, content=b"word " * 400, headers={"Content-Type": "text/plain"}
            )
        }
    )
    fetch = _tool(client, max_bytes=1000, max_chars=100)

    result = fetch("https://example.com/big")

    assert "... [truncated, " in result
    assert result.endswith("[page cut at 1000 bytes]")


def test_fetch_requests_identity_encoding_and_rejects_compressed_body() -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Accept-Encoding"))
        # A hostile server ignores "identity" and sends a compressed body anyway.
        return httpx.Response(
            200,
            stream=httpx.ByteStream(b"\x1f\x8b not really gzip"),
            headers={"Content-Type": "text/html", "Content-Encoding": "gzip"},
        )

    fetch = _tool(make_client({("GET", "https://example.com/bomb"): handler}))

    with pytest.raises(ToolExecutionError, match="unsupported content encoding"):
        fetch("https://example.com/bomb")

    assert seen == ["identity"]


def test_fetch_total_deadline_stops_slow_drip_body() -> None:
    now = 0.0

    def clock() -> float:
        return now

    class SlowStream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            nonlocal now
            for _ in range(100):
                now += 9.0  # one byte every 9 s: never trips a per-read timeout
                yield b"x"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=SlowStream(), headers={"Content-Type": "text/plain"})

    fetch = _tool(
        make_client({("GET", "https://example.com/slow"): handler}),
        total_timeout=30.0,
        clock=clock,
    )

    with pytest.raises(ToolExecutionError, match="fetch failed: timed out"):
        fetch("https://example.com/slow")
    assert now < 100  # gave up after a handful of chunks, not all 100


def test_fetch_corrupt_encoded_body_reports_decode_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.DecodingError("bad body", request=request)

    fetch = _tool(make_client({("GET", "https://example.com/bad"): handler}))

    with pytest.raises(ToolExecutionError, match="could not decode response"):
        fetch("https://example.com/bad")


def test_fetch_missing_content_type_is_treated_as_html() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/bare"): httpx.Response(
                200, stream=httpx.ByteStream(b"<html><body><p>Bare page</p></body></html>")
            )
        }
    )

    result = _tool(client)("https://example.com/bare")

    assert "Bare page" in result
    assert "<p>" not in result


def test_fetch_quoted_charset_is_honoured() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/latin"): httpx.Response(
                200,
                content="caf\xe9".encode("iso-8859-1"),
                headers={"Content-Type": 'text/plain; charset="iso-8859-1"'},
            )
        }
    )

    assert "caf\xe9" in _tool(client)("https://example.com/latin")


def test_fetch_redirects_followed_and_loop_rejected() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/start"): httpx.Response(302, headers={"Location": "/mid"}),
            ("GET", "https://example.com/mid"): httpx.Response(
                301, headers={"Location": "https://example.com/final"}
            ),
            ("GET", "https://example.com/final"): httpx.Response(
                200, text="Arrived", headers={"Content-Type": "text/plain"}
            ),
            ("GET", "https://example.com/a"): httpx.Response(302, headers={"Location": "/b"}),
            ("GET", "https://example.com/b"): httpx.Response(302, headers={"Location": "/a"}),
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    result = fetch("https://example.com/start")
    assert "Arrived" in result
    assert "URL: https://example.com/final" in result

    with pytest.raises(ToolExecutionError, match="fetch failed: too many redirects"):
        fetch("https://example.com/a")


def test_fetch_zero_redirects_allowed_rejects_first_redirect() -> None:
    client = make_client(
        {("GET", "https://example.com/r"): httpx.Response(302, headers={"Location": "/x"})}
    )

    with pytest.raises(ToolExecutionError, match="too many redirects"):
        _tool(client, max_redirects=0)("https://example.com/r")


@pytest.mark.parametrize("status", [301, 302, 307])
def test_fetch_redirect_without_location_is_an_error(status: int) -> None:
    client = make_client(
        {
            ("GET", "https://example.com/moved"): httpx.Response(
                status,
                text="<html><body>Moved</body></html>",
                headers={"Content-Type": "text/html"},
            )
        }
    )

    with pytest.raises(ToolExecutionError, match=f"HTTP {status}"):
        _tool(client)("https://example.com/moved")


def test_fetch_redirect_to_hostname_resolving_privately_is_blocked() -> None:
    # The hostname is not an IP literal, so only the resolver can reveal it is internal.
    resolved: list[str] = []

    def recording_resolver(host: str) -> list[str]:
        resolved.append(host)
        return _fake_resolver(host)

    client = make_client(
        {
            ("GET", "https://example.com/redir"): httpx.Response(
                302, headers={"Location": f"https://{_INTERNAL_HOST}/secret"}
            )
        }
    )
    fetch = _tool(client, resolver=recording_resolver)

    with pytest.raises(ToolExecutionError, match="URL not allowed"):
        fetch("https://example.com/redir")

    assert _INTERNAL_HOST in resolved


@pytest.mark.parametrize(
    "target",
    ["http://169.254.169.254/latest/meta-data/", "http://127.0.0.1/admin"],
)
def test_fetch_redirect_to_private_host_blocked(target: str) -> None:
    client = make_client(
        {("GET", "https://example.com/redir"): httpx.Response(302, headers={"Location": target})}
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError, match="URL not allowed"):
        fetch("https://example.com/redir")


@pytest.mark.parametrize("blocked_url", ["file:///etc/passwd", "http://localhost/secret"])
def test_fetch_blocked_initial_url_makes_zero_requests(blocked_url: str) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="should not run")

    client = make_client({("GET", blocked_url): handler})
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError, match="URL not allowed"):
        fetch(blocked_url)

    assert calls == 0


def test_fetch_unknown_charset_raises_and_invalid_utf8_replaced() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/bad-charset"): httpx.Response(
                200, content=b"hello", headers={"Content-Type": "text/plain; charset=x-unknown"}
            ),
            ("GET", "https://example.com/bad-bytes"): httpx.Response(
                200,
                content=b"hello \xff\xfe world",
                headers={"Content-Type": "text/plain; charset=utf-8"},
            ),
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with pytest.raises(ToolExecutionError, match="fetch failed: unsupported text encoding"):
        fetch("https://example.com/bad-charset")

    result = fetch("https://example.com/bad-bytes")
    assert "hello" in result
    assert "world" in result


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<html><head><script>var x = 1;</script></head><body><style>p{}</style></body></html>",
    ],
)
def test_fetch_empty_or_scripts_only_page_returns_message_and_logs_warning(
    html: str, caplog: pytest.LogCaptureFixture
) -> None:
    client = make_client(
        {
            ("GET", "https://example.com/empty"): httpx.Response(
                200, text=html, headers={"Content-Type": "text/html"}
            )
        }
    )
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )

    with caplog.at_level(logging.WARNING):
        result = fetch("https://example.com/empty?foo=bar")

    assert result == "No readable text found at https://example.com/empty."
    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and r.name == "assistant.tools.fetch"
    ]
    assert warnings
    assert all("foo=bar" not in r.getMessage() for r in warnings)


def test_fetch_invisible_characters_only_page_counts_as_empty() -> None:
    client = make_client(
        {
            ("GET", "https://example.com/zw"): httpx.Response(
                200, text="​​\x00 ⁠", headers={"Content-Type": "text/plain"}
            ),
            ("GET", "https://example.com/zw-big"): httpx.Response(
                200, text="​" * 500, headers={"Content-Type": "text/plain"}
            ),
        }
    )
    fetch = _tool(client, max_bytes=100)

    assert fetch("https://example.com/zw") == "No readable text found at https://example.com/zw."
    # A cut page with no visible text must not gain a bare "[page cut ...]" note.
    assert fetch("https://example.com/zw-big").startswith("No readable text found")


def test_fetch_success_log_omits_query_string(caplog: pytest.LogCaptureFixture) -> None:
    client = make_client(
        {
            ("GET", "https://example.com/page"): httpx.Response(
                200, text="Hello", headers={"Content-Type": "text/plain"}
            )
        }
    )

    with caplog.at_level(logging.INFO, logger="assistant.tools.fetch"):
        _tool(client)("https://example.com/page?token=abc")

    assert "status=200" in caplog.text
    assert "url_host=example.com" in caplog.text
    assert "token" not in caplog.text
    assert "abc" not in caplog.text


def test_fetch_truncates_long_output_and_strips_control_chars() -> None:
    dirty_text = "Start\x00\u200b " + ("word " * 100)
    client = make_client(
        {
            ("GET", "https://example.com/long"): httpx.Response(
                200, text=dirty_text, headers={"Content-Type": "text/plain"}
            )
        }
    )
    max_chars = 80
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=max_chars, resolver=_fake_resolver
    )

    result = fetch("https://example.com/long")

    assert "\x00" not in result
    assert "\u200b" not in result
    assert "... [truncated, " in result
    assert result.endswith(" more characters]")


def test_fetch_schema_valid_and_registry_rejects_bad_args() -> None:
    Draft202012Validator.check_schema(FETCH_SCHEMA.parameters)

    client = make_client({})
    fetch = make_fetch_tool(
        client, max_bytes=10_000, max_redirects=3, max_chars=6000, resolver=_fake_resolver
    )
    registry = ToolRegistry()
    registry.register(FETCH_SCHEMA, fetch)

    with pytest.raises(InvalidArgumentsError):
        registry.execute("fetch", {})

    with pytest.raises(InvalidArgumentsError):
        registry.execute("fetch", {"url": "https://example.com", "extra": 1})
