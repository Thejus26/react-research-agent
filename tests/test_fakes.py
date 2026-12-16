"""Tests for the test harness fakes, validators, and network guard."""

from __future__ import annotations

import socket

import httpx
import pytest

from assistant.errors import APIError, LLMTimeoutError
from assistant.models import Message, ToolResult, ToolSchema
from tests.conftest import install_network_block, is_live
from tests.fakes import (
    FakeLLM,
    assert_history_valid,
    final_answer,
    make_client,
    request,
    tool_call,
    tool_calls,
)


def test_fake_llm_returns_scripted_responses_and_records_calls() -> None:
    schema = ToolSchema(
        name="search",
        description="Search the web",
        parameters={"type": "object", "properties": {"q": {"type": "string"}}},
    )
    resp1 = tool_call("search", {"q": "python"}, thought="Need to search")
    resp2 = final_answer("Python is a programming language.")
    fake = FakeLLM([resp1, resp2])

    msgs = [Message.user("What is Python?")]
    out1 = fake.send(msgs, tools=[schema], system="Be helpful.")
    out2 = fake.send(msgs, tools=[schema], system="Be concise.")

    assert out1 == resp1
    assert out2 == resp2
    assert len(fake.calls) == 2
    assert fake.calls[0].messages == tuple(msgs)
    assert fake.calls[0].tools == (schema,)
    assert fake.calls[0].system == "Be helpful."
    assert fake.calls[1].system == "Be concise."


def test_fake_llm_records_message_snapshot_not_live_reference() -> None:
    fake = FakeLLM([final_answer("ok")])
    msgs = [Message.user("hello")]

    fake.send(msgs)
    msgs.append(Message.assistant("ok"))

    assert len(fake.calls[0].messages) == 1
    assert fake.calls[0].messages[0] == Message.user("hello")


def test_fake_llm_raises_scripted_exception_and_exhaustion() -> None:
    fake = FakeLLM([APIError("rate limited"), LLMTimeoutError("timed out")])

    with pytest.raises(APIError, match="rate limited"):
        fake.send([Message.user("hi")])

    with pytest.raises(LLMTimeoutError, match="timed out"):
        fake.send([Message.user("hi")])

    with pytest.raises(AssertionError, match="FakeLLM script exhausted"):
        fake.send([Message.user("hi")])


def test_response_builders_generate_ids_and_requests() -> None:
    single = tool_call("search", {"q": "a"}, thought="thinking")
    assert single.text == "thinking"
    assert len(single.tool_requests) == 1
    assert single.tool_requests[0].id == "call_1"
    assert single.tool_requests[0].name == "search"
    assert single.tool_requests[0].arguments == {"q": "a"}

    multi = tool_calls(
        request("search", {"q": "b"}),
        request("fetch", {"url": "https://example.com"}, call_id="custom_9"),
        thought="two tools",
    )
    assert multi.text == "two tools"
    assert len(multi.tool_requests) == 2
    assert multi.tool_requests[0].id == "call_2"
    assert multi.tool_requests[1].id == "custom_9"


def test_assert_history_valid_passes_for_valid_histories() -> None:
    assert_history_valid(
        [
            Message.user("hi"),
            Message.assistant("hello"),
        ]
    )

    req1 = request("search", {"q": "a"})
    req2 = request("fetch", {"url": "https://example.com"})
    assert_history_valid(
        [
            Message.user("research"),
            Message.assistant("calling tools", tool_requests=(req1, req2)),
            Message.tool(ToolResult(tool_call_id=req1.id, name="search", content="hits")),
            Message.tool(ToolResult(tool_call_id=req2.id, name="fetch", content="page")),
            Message.assistant("done"),
        ]
    )


def test_assert_history_valid_fails_on_invalid_histories() -> None:
    req1 = request("search", {"q": "a"})
    req2 = request("fetch", {"url": "https://example.com"})

    # Request with no result (history ends)
    with pytest.raises(AssertionError, match=req1.id):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req1,)),
            ]
        )

    # Wrong id
    with pytest.raises(AssertionError, match=req1.id):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req1,)),
                Message.tool(ToolResult(tool_call_id="wrong_id", name="search", content="ok")),
            ]
        )

    # Two results in the wrong order
    with pytest.raises(AssertionError, match=req1.id):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req1, req2)),
                Message.tool(ToolResult(tool_call_id=req2.id, name="fetch", content="page")),
                Message.tool(ToolResult(tool_call_id=req1.id, name="search", content="hits")),
            ]
        )

    # Stray tool message
    with pytest.raises(AssertionError, match="stray tool message"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.tool(ToolResult(tool_call_id="call_99", name="search", content="hits")),
            ]
        )


def test_make_client_serves_canned_and_callable_routes_and_rejects_unknown() -> None:
    seen_queries: list[str] = []

    def inspect_search(req: httpx.Request) -> httpx.Response:
        seen_queries.append(req.url.params.get("q", ""))
        return httpx.Response(200, json={"ok": True})

    client = make_client(
        {
            ("GET", "https://example.com/page"): httpx.Response(200, text="hello"),
            ("GET", "https://api.example.com/search"): inspect_search,
        }
    )

    page_resp = client.get("https://example.com/page")
    assert page_resp.status_code == 200
    assert page_resp.text == "hello"

    search_resp = client.get("https://api.example.com/search", params={"q": "react"})
    assert search_resp.status_code == 200
    assert search_resp.json() == {"ok": True}
    assert seen_queries == ["react"]

    with pytest.raises(AssertionError, match="unexpected request: GET https://unknown.example.com"):
        client.get("https://unknown.example.com")


def test_route_keys_are_normalised_and_query_rules_apply() -> None:
    client = make_client(
        {
            ("get", "https://e.com"): httpx.Response(200),
            ("GET", "https://e.com/s?q=1"): httpx.Response(201),
        }
    )

    assert client.get("https://e.com/").status_code == 200
    assert client.get("https://e.com/?ignored=1").status_code == 200
    assert client.get("https://e.com/s?q=1").status_code == 201
    with pytest.raises(AssertionError, match=r"unexpected request: GET https://e\.com/s\?q=2"):
        client.get("https://e.com/s?q=2")
    with pytest.raises(AssertionError, match="unexpected request: POST"):
        client.post("https://e.com/s?q=1")


# TEST-NET-1 (RFC 5737) is never routable, so a guard regression cannot reach a real host.
_TEST_NET_ADDR = ("192.0.2.1", 80)
_BLOCKED = "network access is blocked in tests"


def test_network_block_fixture_blocks_every_socket_entry_point() -> None:
    with pytest.raises(RuntimeError, match=_BLOCKED):
        socket.getaddrinfo("example.invalid", 80)
    with pytest.raises(RuntimeError, match=_BLOCKED):
        socket.gethostbyname("example.invalid")
    with pytest.raises(RuntimeError, match=_BLOCKED):
        socket.gethostbyname_ex("example.invalid")

    tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        tcp.settimeout(0.01)
        with pytest.raises(RuntimeError, match=_BLOCKED):
            tcp.connect(_TEST_NET_ADDR)
        with pytest.raises(RuntimeError, match=_BLOCKED):
            tcp.connect_ex(_TEST_NET_ADDR)
        with pytest.raises(RuntimeError, match=_BLOCKED):
            udp.sendto(b"x", _TEST_NET_ADDR)
    finally:
        tcp.close()
        udp.close()


def test_network_block_is_undone_when_its_monkeypatch_ends() -> None:
    original_getaddrinfo = socket.getaddrinfo
    original_connect = socket.socket.connect

    with pytest.MonkeyPatch.context() as mp:
        install_network_block(mp)
        assert socket.getaddrinfo is not original_getaddrinfo
        assert socket.socket.connect is not original_connect

    assert socket.getaddrinfo is original_getaddrinfo
    assert socket.socket.connect is original_connect


class _StubNode:
    """Minimal stand-in for a pytest node that may carry the ``live`` marker."""

    def __init__(self, markers: set[str]) -> None:
        self._markers = markers

    def get_closest_marker(self, name: str) -> object | None:
        return object() if name in self._markers else None


def test_live_marker_exempts_a_test_from_the_network_block() -> None:
    assert is_live(_StubNode({"live"}))
    assert not is_live(_StubNode(set()))
    assert not is_live(_StubNode({"slow"}))
