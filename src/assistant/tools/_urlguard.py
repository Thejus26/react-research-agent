"""SSRF guard for validating model-supplied URLs before fetching.

``check_url`` validates one canonical host and returns the URL it validated (rebuilt from the
parsed parts, fragment removed), so the text that is checked is the text that is fetched.

Known limit: DNS rebinding. The host name is resolved here and again by ``httpx``
when connecting; pinning the connection to the checked IP is out of scope.
Mitigations: public pages only, redirects re-checked, and byte/time caps.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from urllib.parse import urlsplit, urlunsplit

from assistant.errors import ToolExecutionError

Resolver = Callable[[str], Sequence[str]]

MAX_URL_LENGTH = 2048
DNS_TIMEOUT_SECONDS = 5.0
_ALLOWED_SCHEMES = frozenset({"http", "https"})
_BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain"})
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")
_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")
# All-numeric dotted forms that legacy ``inet_aton`` accepts: 127.1, 0x7f000001, 0177.0.0.1 ...
_LEGACY_IPV4 = re.compile(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}")

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def default_resolver(host: str, timeout: float = DNS_TIMEOUT_SECONDS) -> list[str]:
    """Resolve a host name to all IP address strings, giving up after *timeout* seconds."""
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(socket.getaddrinfo, host, None)
    try:
        infos = future.result(timeout=timeout)
    except FutureTimeoutError as exc:
        raise OSError("DNS lookup timed out") from exc
    finally:
        # A stuck lookup cannot be cancelled; do not wait for its thread.
        executor.shutdown(wait=False)
    addresses: list[str] = []
    for info in infos:
        addr = info[4][0]
        if isinstance(addr, str) and addr not in addresses:
            addresses.append(addr)
    return addresses


def _parse_legacy_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """Parse ``inet_aton``-style IPv4 spellings without depending on the platform."""
    if not _LEGACY_IPV4.fullmatch(host):
        return None
    values: list[int] = []
    for part in host.split("."):
        try:
            if part.startswith("0x"):
                values.append(int(part, 16))
            elif len(part) > 1 and part.startswith("0"):
                values.append(int(part, 8))
            else:
                values.append(int(part))
        except ValueError:  # e.g. "09" is not valid octal
            return None
    *head, last = values
    if any(v > 255 for v in head) or last >= 256 ** (4 - len(head)):
        return None
    number = last + sum(v << (24 - 8 * i) for i, v in enumerate(head))
    return ipaddress.IPv4Address(number)


def _parse_ip_literal(host: str) -> IPAddress | None:
    """Return an IP address if *host* is an IP literal (in any spelling), else ``None``."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return _parse_legacy_ipv4(host)


def _check_ip_public(ip: IPAddress) -> None:
    """Raise ``ToolExecutionError`` if *ip* is not a globally routable public address."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            _check_ip_public(ip.ipv4_mapped)
            return
        if ip.sixtofour is not None:
            _check_ip_public(ip.sixtofour)
        if ip.is_site_local:
            raise ToolExecutionError("URL not allowed: site-local address")

    if ip.is_unspecified:
        raise ToolExecutionError("URL not allowed: unspecified address")
    if ip.is_loopback:
        raise ToolExecutionError("URL not allowed: loopback address")
    if ip.is_link_local:
        raise ToolExecutionError("URL not allowed: link-local address")
    if ip.is_multicast:
        raise ToolExecutionError("URL not allowed: multicast address")
    if ip.is_private or (isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NETWORK):
        raise ToolExecutionError("URL not allowed: private address")
    if ip.is_reserved:
        raise ToolExecutionError("URL not allowed: reserved address")
    if not ip.is_global:
        raise ToolExecutionError("URL not allowed: non-public address")


def _canonical_host(host: str) -> str:
    """Return *host* as lowercase ASCII without a trailing dot, or raise if it is invalid."""
    if ":" in host:  # IPv6 literal (brackets already removed by urlsplit)
        return host
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ToolExecutionError("URL not allowed: invalid host") from exc
    canonical = ascii_host.rstrip(".").lower()
    if not canonical:
        raise ToolExecutionError("URL not allowed: missing host")
    return canonical


def check_url(url: str, *, resolver: Resolver = default_resolver) -> str:
    """Validate *url* against SSRF rules and return it with any fragment removed."""
    if not url or not url.strip():
        raise ToolExecutionError("URL not allowed: empty URL")
    if len(url) > MAX_URL_LENGTH:
        raise ToolExecutionError("URL not allowed: URL exceeds maximum length")
    # urlsplit silently drops tabs/newlines and strips leading control characters, so the
    # guard would validate different text than an HTTP client parses. Refuse them outright.
    if any(ord(ch) < 0x21 or ord(ch) == 0x7F or ch == "\\" for ch in url):
        raise ToolExecutionError("URL not allowed: invalid characters")

    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise ToolExecutionError("URL not allowed: invalid URL") from exc

    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise ToolExecutionError("URL not allowed: unsupported scheme")

    if parsed.username is not None or parsed.password is not None:
        raise ToolExecutionError("URL not allowed: credentials in URL")

    try:
        _ = parsed.port  # raises ValueError for a non-numeric or out-of-range port
        raw_host = parsed.hostname
    except ValueError as exc:
        raise ToolExecutionError("URL not allowed: invalid port") from exc
    if not raw_host:
        raise ToolExecutionError("URL not allowed: missing host")

    host = _canonical_host(raw_host)
    clean_url = urlunsplit(parsed._replace(fragment=""))

    literal_ip = _parse_ip_literal(host)
    if literal_ip is not None:
        _check_ip_public(literal_ip)
        return clean_url
    if ":" in host:
        raise ToolExecutionError("URL not allowed: invalid host")

    if (
        host in _BLOCKED_HOSTNAMES
        or host.endswith(_BLOCKED_SUFFIXES)
        or "." not in host  # single-label intranet names such as "metadata"
    ):
        raise ToolExecutionError("URL not allowed: blocked host")

    try:
        addresses = resolver(host)
    except Exception as exc:  # any resolver failure means "cannot prove it is public"
        raise ToolExecutionError("URL not allowed: host could not be resolved") from exc

    if not addresses:
        raise ToolExecutionError("URL not allowed: host could not be resolved")

    for addr in addresses:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise ToolExecutionError("URL not allowed: host could not be resolved") from exc
        _check_ip_public(ip)

    return clean_url
