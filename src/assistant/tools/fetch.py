"""Guarded web page fetcher for the ReAct research agent."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from assistant.config import FETCH_TOTAL_TIMEOUT_SECONDS
from assistant.errors import ToolExecutionError
from assistant.models import ToolSchema
from assistant.tools._html import extract_text
from assistant.tools._text import clean_text
from assistant.tools._urlguard import Resolver, check_url, default_resolver
from assistant.tools.registry import ToolFunction

logger = logging.getLogger(__name__)

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_ALLOWED_MEDIA_TYPES = frozenset({"text/html", "application/xhtml+xml", "text/plain"})
_USER_AGENT = "react-research-agent/0.1"
_ACCEPT_HEADER = "text/html,text/plain;q=0.9"
# Ask for an uncompressed body: the byte cap then limits what is allocated (see _read_capped).
_ACCEPT_ENCODING = "identity"

FETCH_SCHEMA = ToolSchema(
    name="fetch",
    description=(
        "Download a web page and return its readable text. Use it to read a page "
        "found with search when the snippet is not enough."
    ),
    parameters={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Full http(s) URL of the page"},
        },
        "required": ["url"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True)
class _Download:
    """A downloaded (possibly cut) response body and the facts needed to decode it."""

    url: str
    status: int
    media_type: str
    charset: str
    body: bytes
    cut: bool


def _extract_charset(content_type: str) -> str:
    """Return the declared charset from a Content-Type header, defaulting to utf-8."""
    for part in content_type.split(";")[1:]:
        key, sep, value = part.strip().partition("=")
        if sep and key.strip().lower() == "charset":
            charset = value.strip().strip("\"'")
            if charset:
                return charset
    return "utf-8"


def _strip_query(url: str) -> str:
    """Return URL with its query string removed."""
    return urlunsplit(urlsplit(url)._replace(query=""))


def _read_capped(
    response: httpx.Response,
    max_bytes: int,
    deadline: float,
    clock: Callable[[], float],
) -> tuple[bytes, bool]:
    """Read at most *max_bytes* of the raw body; return the bytes and whether it was cut.

    Raw (not decoded) bytes are read so that a compressed body cannot expand past the cap
    before it is counted; the caller has already refused any content encoding.
    """
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_raw():
        if clock() > deadline:
            raise ToolExecutionError("fetch failed: timed out")
        if not chunk:
            continue
        remaining = max_bytes - total
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            return b"".join(chunks), True
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks), False


def _download(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
    max_redirects: int,
    resolver: Resolver,
    deadline: float,
    clock: Callable[[], float],
) -> _Download:
    """Fetch *url*, following up to *max_redirects* redirects with every hop re-checked."""
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": _ACCEPT_HEADER,
        "Accept-Encoding": _ACCEPT_ENCODING,
    }
    current = url
    for attempt in range(max_redirects + 1):
        if clock() > deadline:
            raise ToolExecutionError("fetch failed: timed out")
        try:
            with client.stream("GET", current, follow_redirects=False, headers=headers) as resp:
                status = resp.status_code
                if status in _REDIRECT_STATUSES:
                    location = resp.headers.get("Location")
                    if not location:
                        raise ToolExecutionError(f"fetch failed: HTTP {status}")
                    if attempt >= max_redirects:
                        raise ToolExecutionError("fetch failed: too many redirects")
                    current = check_url(urljoin(current, location), resolver=resolver)
                    continue

                if status >= 400:
                    raise ToolExecutionError(f"fetch failed: HTTP {status}")

                raw_ct = resp.headers.get("Content-Type", "")
                media_type = raw_ct.split(";", 1)[0].strip().lower() or "text/html"
                if media_type not in _ALLOWED_MEDIA_TYPES:
                    raise ToolExecutionError(
                        f"fetch failed: unsupported content type '{media_type}'"
                    )

                encoding = resp.headers.get("Content-Encoding", "").strip().lower()
                if encoding not in ("", "identity"):
                    raise ToolExecutionError("fetch failed: unsupported content encoding")

                body, cut = _read_capped(resp, max_bytes, deadline, clock)
                return _Download(
                    url=current,
                    status=status,
                    media_type=media_type,
                    charset=_extract_charset(raw_ct),
                    body=body,
                    cut=cut,
                )
        except httpx.TimeoutException as exc:
            raise ToolExecutionError("fetch failed: timed out") from exc
        except httpx.DecodingError as exc:
            raise ToolExecutionError("fetch failed: could not decode response") from exc
        except httpx.HTTPError as exc:
            raise ToolExecutionError("fetch failed: could not connect") from exc
    raise ToolExecutionError("fetch failed: too many redirects")


def make_fetch_tool(
    client: httpx.Client,
    *,
    max_bytes: int,
    max_redirects: int,
    max_chars: int,
    resolver: Resolver = default_resolver,
    total_timeout: float = FETCH_TOTAL_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> ToolFunction:
    """Build a guarded `fetch(url)` tool using the provided httpx client and caps."""

    def fetch(url: str) -> str:
        """Download a web page safely and return its cleaned, length-capped text."""
        start = clock()
        deadline = start + total_timeout
        first = check_url(url, resolver=resolver)
        page = _download(
            client,
            first,
            max_bytes=max_bytes,
            max_redirects=max_redirects,
            resolver=resolver,
            deadline=deadline,
            clock=clock,
        )

        parsed = urlsplit(page.url)
        logger.info(
            "fetch url_host=%s url_path=%s status=%d bytes=%d duration_ms=%.0f",
            parsed.netloc,
            parsed.path or "/",
            page.status,
            len(page.body),
            (clock() - start) * 1000,
        )

        try:
            body_text = page.body.decode(page.charset, errors="replace")
        except LookupError as exc:
            raise ToolExecutionError("fetch failed: unsupported text encoding") from exc
        if page.cut:
            # The cap may have split a multibyte character; drop the resulting U+FFFD tail.
            body_text = body_text.rstrip("�")

        if page.media_type == "text/plain":
            title = ""
            extracted_text = body_text
        else:
            extracted = extract_text(body_text)
            title = extracted.title
            extracted_text = extracted.text

        clean_url = _strip_query(page.url)
        # Clean first so a page of only invisible characters counts as empty.
        body = clean_text(extracted_text, max_chars)
        if not body.strip():
            logger.warning("fetch empty page url=%s", clean_url)
            return f"No readable text found at {clean_url}."

        header = f"Title: {title}\nURL: {clean_url}\n\n" if title else f"URL: {clean_url}\n\n"
        result = f"{header}{body}"
        if page.cut:
            result += f"\n\n[page cut at {max_bytes} bytes]"
        return result

    return fetch
