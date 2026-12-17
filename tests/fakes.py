"""Scripted fakes and test helpers for the ReAct research agent."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema

_call_counter: int = 0


def reset_call_ids() -> None:
    """Reset the deterministic tool-call id counter."""
    global _call_counter
    _call_counter = 0


def _next_call_id() -> str:
    global _call_counter
    _call_counter += 1
    return f"call_{_call_counter}"


@dataclass(frozen=True)
class LLMCall:
    """One recorded call to FakeLLM.send."""

    messages: tuple[Message, ...]
    tools: tuple[ToolSchema, ...]
    system: str


class FakeLLM:
    """Scripted fake LLM client that records calls and returns canned responses."""

    def __init__(self, script: Iterable[LLMResponse | Exception]) -> None:
        """Initialize with an iterable of scripted responses or exceptions."""
        self._script = iter(script)
        self.calls: list[LLMCall] = []

    def send(
        self,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSchema] = (),
        system: str = "",
    ) -> LLMResponse:
        """Record the call snapshot and return or raise the next scripted item."""
        self.calls.append(
            LLMCall(
                messages=tuple(messages),
                tools=tuple(tools),
                system=system,
            )
        )
        try:
            item = next(self._script)
        except StopIteration as exc:
            raise AssertionError("FakeLLM script exhausted") from exc
        if isinstance(item, Exception):
            raise item
        return item


def request(name: str, arguments: Any, call_id: str | None = None) -> ToolRequest:
    """Build a ToolRequest with an explicit or auto-generated call id."""
    resolved_id = call_id if call_id is not None else _next_call_id()
    return ToolRequest(id=resolved_id, name=name, arguments=arguments)


def tool_call(
    name: str,
    arguments: Any,
    *,
    thought: str = "",
    call_id: str | None = None,
) -> LLMResponse:
    """Build an LLMResponse containing a single tool request."""
    req = request(name, arguments, call_id=call_id)
    return LLMResponse(text=thought, tool_requests=(req,), stop_reason="tool_use")


def tool_calls(*requests: ToolRequest, thought: str = "") -> LLMResponse:
    """Build an LLMResponse containing multiple tool requests in one turn."""
    return LLMResponse(text=thought, tool_requests=tuple(requests), stop_reason="tool_use")


def final_answer(text: str) -> LLMResponse:
    """Build an LLMResponse representing a final answer with no tool calls."""
    return LLMResponse(text=text, tool_requests=(), stop_reason="end_turn")


def assert_history_valid(messages: Sequence[Message]) -> None:
    """Assert that every tool request is immediately followed by matching tool results."""
    idx = 0
    total = len(messages)
    while idx < total:
        msg = messages[idx]
        if msg.role == "tool":
            call_id = msg.tool_result.tool_call_id if msg.tool_result else None
            raise AssertionError(f"stray tool message at position {idx} (tool_call_id={call_id!r})")
        if msg.role == "assistant" and msg.tool_requests:
            expected_ids = [req.id for req in msg.tool_requests]
            for offset, expected_id in enumerate(expected_ids, start=1):
                pos = idx + offset
                if pos >= total:
                    raise AssertionError(
                        f"history ended before tool result for id {expected_id!r} "
                        f"(expected at position {pos})"
                    )
                follow = messages[pos]
                if follow.role != "tool" or follow.tool_result is None:
                    raise AssertionError(
                        f"expected tool result for id {expected_id!r} at position {pos}, "
                        f"got role {follow.role!r}"
                    )
                actual_id = follow.tool_result.tool_call_id
                if actual_id != expected_id:
                    raise AssertionError(
                        f"tool result id mismatch at position {pos}: "
                        f"expected {expected_id!r}, got {actual_id!r}"
                    )
            idx += 1 + len(expected_ids)
            continue
        idx += 1


Route = httpx.Response | Callable[[httpx.Request], httpx.Response]


_RouteKey = tuple[str, str, str, int | None, str, bytes]


def _route_key(method: str, url: httpx.URL, *, with_query: bool) -> _RouteKey:
    """Normalise a method and URL so key spelling (case, trailing slash) does not matter."""
    query = url.query if with_query else b""
    return (method.upper(), url.scheme, url.host, url.port, url.path or "/", query)


def make_transport(routes: Mapping[tuple[str, str], Route]) -> httpx.MockTransport:
    """Build an httpx.MockTransport from (METHOD, url) routes.

    A key without ``?`` matches the request URL ignoring its query; a key with ``?`` must match
    the query exactly. Method case and an empty versus ``/`` path are normalised.
    """
    exact: dict[_RouteKey, Route] = {}
    ignoring_query: dict[_RouteKey, Route] = {}
    for (route_method, route_url), candidate in routes.items():
        with_query = "?" in route_url
        key = _route_key(route_method, httpx.URL(route_url), with_query=with_query)
        (exact if with_query else ignoring_query)[key] = candidate

    def handler(req: httpx.Request) -> httpx.Response:
        route = exact.get(_route_key(req.method, req.url, with_query=True))
        if route is None:
            route = ignoring_query.get(_route_key(req.method, req.url, with_query=False))
        if route is None:
            raise AssertionError(f"unexpected request: {req.method.upper()} {req.url}")

        if callable(route):
            return route(req)
        raw = route.content if hasattr(route, "_content") else route.read()
        return httpx.Response(
            status_code=route.status_code,
            headers=route.headers,
            stream=httpx.ByteStream(raw),
        )

    return httpx.MockTransport(handler)


def make_client(routes: Mapping[tuple[str, str], Route], **kwargs: Any) -> httpx.Client:
    """Build an httpx.Client backed by a MockTransport for the given routes."""
    return httpx.Client(transport=make_transport(routes), **kwargs)
