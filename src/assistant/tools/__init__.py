"""Default tool registry wiring for the research assistant."""

import httpx

from assistant.config import Settings
from assistant.errors import ConfigError
from assistant.tools._urlguard import Resolver, default_resolver
from assistant.tools.fetch import FETCH_SCHEMA, make_fetch_tool
from assistant.tools.registry import ToolRegistry
from assistant.tools.search import SEARCH_SCHEMA, make_search_tool

_USER_AGENT = "react-research-agent/0.1"


def build_default_registry(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
    resolver: Resolver = default_resolver,
) -> ToolRegistry:
    """Build a ``ToolRegistry`` with ``search`` and ``fetch`` wired to ``settings``."""
    if not settings.search_api_key or not settings.search_api_key.strip():
        raise ConfigError("SEARCH_API_KEY is required for the search tool. See .env.example.")

    http_client = (
        client
        if client is not None
        else httpx.Client(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": _USER_AGENT},
        )
    )

    registry = ToolRegistry()
    registry.register(
        SEARCH_SCHEMA,
        make_search_tool(
            http_client,
            api_key=settings.search_api_key,
            max_results=settings.max_search_results,
        ),
    )
    registry.register(
        FETCH_SCHEMA,
        make_fetch_tool(
            http_client,
            max_bytes=settings.max_fetch_bytes,
            max_redirects=settings.max_redirects,
            max_chars=settings.max_page_chars,
            resolver=resolver,
        ),
    )
    return registry
