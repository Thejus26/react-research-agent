"""Tests for SSRF URL guard in assistant.tools._urlguard."""

from __future__ import annotations

import socket
import time
from typing import Any

import pytest

from assistant.errors import ToolExecutionError
from assistant.tools._urlguard import MAX_URL_LENGTH, Resolver, check_url, default_resolver

PUBLIC = "93.184.216.34"


def _make_resolver(mapping: dict[str, list[str]]) -> Resolver:
    """Return a fake resolver backed by *mapping*."""

    def _resolve(host: str) -> list[str]:
        if host not in mapping:
            raise OSError(f"Unknown host: {host}")
        return mapping[host]

    return _resolve


def _recording_resolver() -> tuple[Resolver, list[str]]:
    """Return a resolver that answers with a public address and records every call."""
    calls: list[str] = []

    def _resolve(host: str) -> list[str]:
        calls.append(host)
        return [PUBLIC]

    return _resolve, calls


def _assert_rejected(url: str, reason: str, resolver: Resolver | None = None) -> ToolExecutionError:
    resolver = resolver or _make_resolver({"example.com": [PUBLIC]})
    with pytest.raises(ToolExecutionError, match=rf"^URL not allowed: {reason}$") as exc_info:
        check_url(url, resolver=resolver)
    return exc_info.value


# --- allowed URLs -------------------------------------------------------------------------


def test_allowed_https_and_http_urls_strip_fragment() -> None:
    resolver = _make_resolver({"example.com": [PUBLIC]})

    assert (
        check_url("https://example.com/page?q=1#section", resolver=resolver)
        == "https://example.com/page?q=1"
    )
    assert check_url("http://example.com/path", resolver=resolver) == "http://example.com/path"


def test_scheme_is_case_insensitive_and_returned_normalized() -> None:
    resolver = _make_resolver({"example.com": [PUBLIC]})
    assert check_url("HTTP://example.com/", resolver=resolver) == "http://example.com/"


def test_public_ip_literal_is_allowed_without_resolver() -> None:
    resolver, calls = _recording_resolver()
    assert check_url("http://93.184.216.34/#x", resolver=resolver) == "http://93.184.216.34/"
    assert calls == []


def test_resolver_receives_canonical_host() -> None:
    resolver, calls = _recording_resolver()
    check_url("https://EXAMPLE.com./a", resolver=resolver)
    assert calls == ["example.com"]


# --- scheme, credentials, host shape -------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "gopher://example.com/1",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "example.com/no-scheme",
        "://missing-scheme.com",
    ],
)
def test_disallowed_schemes_rejected(url: str) -> None:
    _assert_rejected(url, "unsupported scheme")


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pw@example.com/secret",
        "https://user@example.com/secret",
        "http://@127.0.0.1/",
        "http://a@127.0.0.1/",
    ],
)
def test_credentials_in_url_rejected(url: str) -> None:
    _assert_rejected(url, "credentials in URL")


@pytest.mark.parametrize("url", ["http:///path", "http://:80/"])
def test_missing_host_rejected(url: str) -> None:
    _assert_rejected(url, "missing host")


@pytest.mark.parametrize("url", ["http://example.com:99999/", "http://example.com:abc/"])
def test_invalid_port_rejected(url: str) -> None:
    _assert_rejected(url, "invalid port")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1\n.example.com/",
        "http://127.0.0.1\t.example.com/",
        "http://exa\x00mple.com/",
        " https://example.com/",
        "https://example.com/a b",
        "http://127.0.0.1\\@example.com/",
        "http://127.0.0.1\\/",
    ],
)
def test_control_whitespace_and_backslash_rejected(url: str) -> None:
    _assert_rejected(url, "invalid characters")


def test_lone_surrogate_host_is_rejected_not_crashed() -> None:
    _assert_rejected("http://\ud800.com/", "invalid host")


@pytest.mark.parametrize("url", ["http://[not:an:ip]/", "http://./", "http://a..b/"])
def test_unparseable_hosts_rejected(url: str) -> None:
    _assert_rejected(url, "invalid host")


# --- IP literals --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://127.0.0.1/", "loopback address"),
        ("http://127.1/", "loopback address"),
        ("http://2130706433/", "loopback address"),
        ("http://0x7f000001/", "loopback address"),
        ("http://0177.0.0.1/", "loopback address"),
        ("http://127.0.0.1./", "loopback address"),
        ("http://2130706433./", "loopback address"),
        ("http://[::1]/", "loopback address"),
        ("http://[::ffff:127.0.0.1]/", "loopback address"),
        ("http://[::ffff:7f00:1]/", "loopback address"),
        ("http://0.0.0.0/", "unspecified address"),
        ("http://[::]/", "unspecified address"),
        ("http://169.254.169.254/latest/meta-data/", "link-local address"),
        ("http://[fe80::1]/", "link-local address"),
        ("http://[fe80::1%25eth0]/", "link-local address"),
        ("http://10.0.0.5/", "private address"),
        ("http://192.168.1.1/", "private address"),
        ("http://172.16.0.1/", "private address"),
        ("http://100.64.0.1/", "private address"),
        ("http://[fc00::1]/", "private address"),
        ("http://[2002:0a00:0001::1]/", "private address"),
        ("http://[fec0::1]/", "site-local address"),
        ("http://224.0.0.1/", "multicast address"),
    ],
)
def test_blocked_ip_literals_rejected_without_calling_resolver(url: str, reason: str) -> None:
    resolver, calls = _recording_resolver()
    _assert_rejected(url, reason, resolver)
    assert calls == []


# --- host names ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://LOCALHOST/admin",
        "http://localhost./admin",
        "http://localhost.localdomain/",
        "http://sub.localhost/admin",
        "http://printer.local/",
        "http://metadata.internal/computeMetadata/v1/",
        "http://metadata/",  # single-label intranet name
        "http://ｌｏｃａｌｈｏｓｔ/",  # fullwidth "localhost"
        "http://localhost。/",  # ideographic full stop as the trailing dot
        "http://printer.ｌｏｃａｌ/",  # fullwidth "local"
    ],
)
def test_blocked_hostnames_rejected_without_calling_resolver(url: str) -> None:
    resolver, calls = _recording_resolver()
    _assert_rejected(url, "blocked host", resolver)
    assert calls == []


def test_mixed_public_and_private_resolution_rejected() -> None:
    resolver = _make_resolver({"dual.example.com": [PUBLIC, "10.0.0.1"]})
    _assert_rejected("https://dual.example.com/data", "private address", resolver)


def test_resolver_returning_mapped_ipv6_private_address_rejected() -> None:
    resolver = _make_resolver({"mapped.example.com": ["::ffff:10.0.0.1"]})
    _assert_rejected("https://mapped.example.com/", "private address", resolver)


def test_empty_resolution_rejected() -> None:
    resolver = _make_resolver({"empty.example.com": []})
    _assert_rejected("https://empty.example.com/", "host could not be resolved", resolver)


def test_resolver_error_rejected_and_cause_chained() -> None:
    def _raising_resolver(host: str) -> list[str]:
        raise OSError("DNS timeout")

    error = _assert_rejected(
        "https://down.example.com/", "host could not be resolved", _raising_resolver
    )
    assert isinstance(error.__cause__, OSError)


def test_malformed_resolver_address_rejected() -> None:
    resolver = _make_resolver({"odd.example.com": ["not-an-ip"]})
    _assert_rejected("https://odd.example.com/", "host could not be resolved", resolver)


# --- length / emptiness -------------------------------------------------------------------


@pytest.mark.parametrize("url", ["", "   "])
def test_empty_urls_rejected(url: str) -> None:
    _assert_rejected(url, "empty URL")


def test_overlong_url_rejected() -> None:
    _assert_rejected("https://example.com/" + "a" * MAX_URL_LENGTH, "URL exceeds maximum length")


# --- no leakage ---------------------------------------------------------------------------

_SECRET = "token=super_secret_12345"


@pytest.mark.parametrize(
    "url",
    [
        f"ftp://example.com/?{_SECRET}",
        f"https://user:pw@example.com/?{_SECRET}",
        f"http://example.com:99999/?{_SECRET}",
        f"http://127.0.0.1\n/?{_SECRET}",
        f"http://127.0.0.1/?{_SECRET}",
        f"http://localhost/?{_SECRET}",
        f"https://internal.example.com/api?{_SECRET}",
        f"https://unknown.example.com/?{_SECRET}",
        f"https://example.com/?{_SECRET}" + "a" * MAX_URL_LENGTH,
    ],
)
def test_error_never_contains_query_string(url: str) -> None:
    resolver = _make_resolver({"internal.example.com": ["192.168.1.10"]})

    with pytest.raises(ToolExecutionError) as exc_info:
        check_url(url, resolver=resolver)

    error = exc_info.value
    for text in (str(error), repr(error), repr(error.args), repr(error.__cause__)):
        assert "super_secret_12345" not in text


# --- default_resolver ---------------------------------------------------------------------


def test_default_resolver_dedupes_and_keeps_only_string_addresses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fake_getaddrinfo(host: str, port: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, 0)),
            (socket.AF_INET, socket.SOCK_DGRAM, 17, "", (PUBLIC, 0)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800:220:1::1", 0, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", b"bytes-address"),  # non-str: ignored
        ]

    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo)
    assert default_resolver("example.com") == [PUBLIC, "2606:2800:220:1::1"]


def test_default_resolver_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    def _slow_getaddrinfo(host: str, port: Any) -> list[Any]:
        time.sleep(0.5)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", _slow_getaddrinfo)
    with pytest.raises(OSError, match="timed out"):
        default_resolver("slow.example.com", timeout=0.05)
