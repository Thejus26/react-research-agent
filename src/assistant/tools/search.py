"""Web search tool backed by the Tavily Search API."""

import logging
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

import httpx

from assistant.config import HTTP_TIMEOUT_SECONDS
from assistant.errors import ToolExecutionError
from assistant.logtext import safe_log
from assistant.models import ToolSchema
from assistant.tools._text import clean_text
from assistant.tools.registry import ToolFunction

logger = logging.getLogger(__name__)

_SEARCH_ENDPOINT = "https://api.tavily.com/search"
_MAX_TITLE_CHARS = 150
_MAX_SNIPPET_CHARS = 300
_MAX_QUERY_CHARS = 300
_MAX_URL_CHARS = 2000

SEARCH_SCHEMA = ToolSchema(
    name="search",
    description=(
        "Search the web. Returns a numbered list of results with title, URL and a short "
        "snippet. Use fetch to read a result in full."
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "minLength": 1,
                "maxLength": _MAX_QUERY_CHARS,
                "description": "Search keywords",
            }
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True)
class SearchHit:
    """One parsed search result item."""

    title: str
    url: str
    snippet: str


def parse_response(payload: Any) -> list[SearchHit]:
    """Parse a Tavily Search JSON payload into ``SearchHit`` items."""
    if not isinstance(payload, dict):
        raise ToolExecutionError("search failed: unexpected response")
    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        raise ToolExecutionError("search failed: unexpected response")

    hits: list[SearchHit] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str):
            continue
        url = url.strip()
        if not url or not _url_is_plain(url):
            continue
        title = item.get("title")
        content = item.get("content")
        hits.append(
            SearchHit(
                title=title if isinstance(title, str) else "",
                url=url,
                snippet=content if isinstance(content, str) else "",
            )
        )
    return hits


def _url_is_plain(url: str) -> bool:
    """Return True if *url* is bounded and has no whitespace or control/format characters."""
    if len(url) > _MAX_URL_CHARS:
        return False
    return all(not ch.isspace() and unicodedata.category(ch)[0] != "C" for ch in url)


def _one_line(text: str, max_chars: int) -> str:
    """Clean *text*, cap it at *max_chars* and flatten it onto a single line.

    Search results are untrusted: a title or snippet must not be able to start a new line
    that looks like another numbered result.
    """
    flat = " ".join(text.split())
    return " ".join(clean_text(flat, max_chars).split())


def _format_hits(hits: list[SearchHit]) -> str:
    """Format cleaned search hits as a numbered list, three lines per hit."""
    blocks: list[str] = []
    for idx, hit in enumerate(hits, start=1):
        title = _one_line(hit.title, _MAX_TITLE_CHARS)
        snippet = _one_line(hit.snippet, _MAX_SNIPPET_CHARS)
        blocks.append(f"{idx}. {title}\n   {hit.url}\n   {snippet}")
    return "\n".join(blocks)


def _raise_for_status(status: int) -> None:
    """Map an HTTP error status code to ``ToolExecutionError`` without leaking secrets."""
    if status == 429:
        raise ToolExecutionError("search failed: rate limited, try again later")
    if status in (401, 403):
        raise ToolExecutionError("search failed: not authorized (check SEARCH_API_KEY)")
    if status >= 400:
        raise ToolExecutionError(f"search failed: HTTP {status}")


def make_search_tool(
    client: httpx.Client,
    *,
    api_key: str | None,
    max_results: int,
) -> ToolFunction:
    """Build a ``search(query)`` tool bound to ``client`` and ``api_key``.

    A missing key does not fail here (startup validation lives in the default registry);
    the returned tool raises ``ToolExecutionError`` before sending any request.

    Raises:
        ValueError: if *max_results* is less than 1.
    """
    if max_results < 1:
        raise ValueError(f"max_results must be at least 1, got {max_results}")

    def search(query: str) -> str:
        """Search the web via Tavily and return a numbered list of results."""
        if not api_key:
            raise ToolExecutionError("search failed: SEARCH_API_KEY is not set")
        started = time.perf_counter()
        cleaned_query = " ".join(clean_text(query, _MAX_QUERY_CHARS).split())
        if not cleaned_query:
            raise ToolExecutionError("search failed: query is empty")
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        body = {
            "query": cleaned_query,
            "search_depth": "basic",
            "max_results": max_results,
        }

        try:
            resp = client.post(
                _SEARCH_ENDPOINT,
                headers=headers,
                json=body,
                timeout=HTTP_TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException as exc:
            raise ToolExecutionError("search failed: timed out") from exc
        except httpx.HTTPError as exc:
            raise ToolExecutionError("search failed: could not connect") from exc

        _raise_for_status(resp.status_code)

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ToolExecutionError("search failed: unexpected response") from exc

        hits = parse_response(payload)[:max_results]
        duration_ms = (time.perf_counter() - started) * 1000
        if not hits:
            safe_log(
                logger,
                logging.WARNING,
                "search query_chars=%d results=0 duration_ms=%.0f",
                len(cleaned_query),
                duration_ms,
            )
            return f"No results found for '{cleaned_query}'. Try different keywords."

        safe_log(
            logger,
            logging.INFO,
            "search query_chars=%d results=%d duration_ms=%.0f",
            len(cleaned_query),
            len(hits),
            duration_ms,
        )
        return _format_hits(hits)

    return search
