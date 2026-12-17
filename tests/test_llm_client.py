"""Tests for assistant.llm (GroqClient, RetryingLLMClient, build_llm_client)."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from assistant.config import Settings
from assistant.errors import APIError, EmptyReplyError, LLMTimeoutError, RateLimitError
from assistant.llm import (
    MAX_RATE_LIMIT_WAIT_SECONDS,
    GroqClient,
    RetryingLLMClient,
    build_llm_client,
)
from assistant.models import LLMResponse, Message, ToolRequest, ToolResult, ToolSchema
from tests.fakes import FakeLLM, make_client


def _settings(api_key: str = "gsk_test_secret_key") -> Settings:
    return Settings(
        llm_api_key=api_key,
        model_name="llama-3.3-70b-versatile",
        llm_timeout_seconds=15.0,
    )


_URL = "https://api.groq.com/openai/v1/chat/completions"


def _groq_reply(
    content: str | None = "",
    tool_calls: list[dict[str, object]] | None = None,
    finish_reason: str = "stop",
) -> dict[str, object]:
    message: dict[str, object] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-123",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
    }


def test_text_only_reply() -> None:
    http = make_client(
        {
            ("POST", "https://api.groq.com/openai/v1/chat/completions"): httpx.Response(
                200, json=_groq_reply(content="Hello!", finish_reason="stop")
            )
        }
    )
    client = GroqClient(_settings(), client=http)
    resp = client.send([Message.user("Hi")])
    assert resp == LLMResponse(text="Hello!", tool_requests=(), stop_reason="stop")


def test_text_plus_one_tool_call() -> None:
    http = make_client(
        {
            ("POST", "https://api.groq.com/openai/v1/chat/completions"): httpx.Response(
                200,
                json=_groq_reply(
                    content="Searching...",
                    tool_calls=[
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "web_search",
                                "arguments": '{"query": "python 3.12"}',
                            },
                        }
                    ],
                    finish_reason="tool_calls",
                ),
            )
        }
    )
    client = GroqClient(_settings(), client=http)
    resp = client.send([Message.user("Search python")])
    assert resp.text == "Searching..."
    assert resp.stop_reason == "tool_calls"
    assert resp.tool_requests == (
        ToolRequest(id="call_1", name="web_search", arguments={"query": "python 3.12"}),
    )


def test_two_tool_calls_preserved_in_order() -> None:
    http = make_client(
        {
            ("POST", "https://api.groq.com/openai/v1/chat/completions"): httpx.Response(
                200,
                json=_groq_reply(
                    content=None,
                    tool_calls=[
                        {
                            "id": "call_a",
                            "type": "function",
                            "function": {"name": "search", "arguments": '{"q": "first"}'},
                        },
                        {
                            "id": "call_b",
                            "type": "function",
                            "function": {"name": "fetch", "arguments": '{"url": "https://a.test"}'},
                        },
                    ],
                    finish_reason="tool_calls",
                ),
            )
        }
    )
    client = GroqClient(_settings(), client=http)
    resp = client.send([Message.user("Do two things")])
    assert resp.text == ""
    assert [r.id for r in resp.tool_requests] == ["call_a", "call_b"]
    assert [r.name for r in resp.tool_requests] == ["search", "fetch"]


def test_malformed_json_arguments_kept_as_raw_string() -> None:
    http = make_client(
        {
            ("POST", "https://api.groq.com/openai/v1/chat/completions"): httpx.Response(
                200,
                json=_groq_reply(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_bad",
                            "type": "function",
                            "function": {"name": "search", "arguments": "{not valid json"},
                        }
                    ],
                    finish_reason="tool_calls",
                ),
            )
        }
    )
    client = GroqClient(_settings(), client=http)
    resp = client.send([Message.user("Broken args")])
    assert resp.tool_requests[0].arguments == "{not valid json"


def test_outgoing_request_format_and_auth_header() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_groq_reply(content="Done"))

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GroqClient(_settings("gsk_secret_xyz"), client=http)

    messages = [
        Message.user("Find X"),
        Message.assistant(
            "Calling tool",
            tool_requests=(ToolRequest(id="c1", name="search", arguments={"q": "X"}),),
        ),
        Message.tool(ToolResult(tool_call_id="c1", name="search", content="Result X")),
    ]
    tools = [
        ToolSchema(
            name="search",
            description="Search the web",
            parameters={"type": "object", "properties": {"q": {"type": "string"}}},
        )
    ]
    client.send(messages, tools=tools, system="Be concise.")

    assert len(captured) == 1
    req = captured[0]
    assert "gsk_secret_xyz" not in str(req.url)
    assert req.headers["authorization"] == "Bearer gsk_secret_xyz"
    assert req.headers["content-type"] == "application/json"
    assert req.extensions["timeout"]["read"] == 15.0  # settings.llm_timeout_seconds

    body = json.loads(req.content)
    assert body["model"] == "llama-3.3-70b-versatile"
    assert body["messages"][0] == {"role": "system", "content": "Be concise."}
    assert body["messages"][1] == {"role": "user", "content": "Find X"}
    assert body["messages"][2]["role"] == "assistant"
    assert body["messages"][2]["tool_calls"] == [
        {
            "id": "c1",
            "type": "function",
            "function": {"name": "search", "arguments": json.dumps({"q": "X"})},
        }
    ]
    assert body["messages"][3] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "Result X",
    }
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "search",
                "description": "Search the web",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            },
        }
    ]


@pytest.mark.parametrize(
    ("status_code", "expected_exc", "expected_status"),
    [
        (429, RateLimitError, None),
        (401, APIError, 401),
        (500, APIError, 500),
    ],
)
def test_http_error_mapping(
    status_code: int, expected_exc: type[Exception], expected_status: int | None
) -> None:
    http = make_client(
        {("POST", "https://api.groq.com/openai/v1/chat/completions"): httpx.Response(status_code)}
    )
    client = GroqClient(_settings(), client=http)
    with pytest.raises(expected_exc) as exc_info:
        client.send([Message.user("Hi")])
    if expected_status is not None:
        assert isinstance(exc_info.value, APIError)
        assert exc_info.value.status_code == expected_status
    else:
        assert not isinstance(exc_info.value, APIError)  # 429 is its own error type


def test_timeout_raises_llm_timeout_error() -> None:
    def raise_timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    http = make_client({("POST", _URL): raise_timeout})
    client = GroqClient(_settings(), client=http)
    with pytest.raises(LLMTimeoutError):
        client.send([Message.user("Hi")])


def test_connection_failure_raises_api_error_without_status() -> None:
    def refuse(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    http = make_client({("POST", _URL): refuse})
    client = GroqClient(_settings(), client=http)
    with pytest.raises(APIError) as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.status_code is None


def test_non_json_body_raises_api_error() -> None:
    http = make_client({("POST", _URL): httpx.Response(200, text="not json")})
    client = GroqClient(_settings(), client=http)
    with pytest.raises(APIError, match="malformed reply") as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.status_code == 200


def _call(call_id: object = "c1", name: object = "search", arguments: object = "{}") -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


@pytest.mark.parametrize(
    "body",
    [
        [],  # JSON, but not an object
        {},
        {"choices": []},
        {"choices": ["x"]},
        {"choices": [{"message": "x"}]},
        {"choices": [{"message": {"content": 5}}]},
        {"choices": [{"message": {"content": ["x"]}}]},
        {"choices": [{"message": {"tool_calls": "x"}}]},
        {"choices": [{"message": {"tool_calls": ["x"]}}]},
        {"choices": [{"message": {"tool_calls": [{"id": "c1", "function": "x"}]}}]},
        {"choices": [{"message": {"tool_calls": [_call(call_id="")]}}]},
        {"choices": [{"message": {"tool_calls": [_call(call_id=7)]}}]},
        {"choices": [{"message": {"tool_calls": [_call(name="")]}}]},
        {"choices": [{"message": {"tool_calls": [_call(name=None)]}}]},
    ],
)
def test_wrong_shape_reply_raises_api_error_that_is_not_retried(body: object) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=body)

    delays: list[float] = []
    http = make_client({("POST", _URL): handler})
    client = RetryingLLMClient(GroqClient(_settings(), client=http), sleep=delays.append)
    with pytest.raises(APIError, match="malformed reply") as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.status_code == 200
    assert len(calls) == 1
    assert delays == []


def test_null_arguments_become_empty_object() -> None:
    reply = _groq_reply(tool_calls=[_call(arguments=None)], finish_reason="tool_calls")
    http = make_client({("POST", _URL): httpx.Response(200, json=reply)})
    resp = GroqClient(_settings(), client=http).send([Message.user("Hi")])
    assert resp.tool_requests[0].arguments == {}


def test_list_of_text_parts_is_joined() -> None:
    reply = _groq_reply()
    reply["choices"][0]["message"]["content"] = [  # type: ignore[index]
        {"type": "text", "text": "Hel"},
        {"type": "text", "text": "lo"},
    ]
    http = make_client({("POST", _URL): httpx.Response(200, json=reply)})
    resp = GroqClient(_settings(), client=http).send([Message.user("Hi")])
    assert resp.text == "Hello"


def test_retrying_client_succeeds_after_two_failures_with_exponential_backoff() -> None:
    delays: list[float] = []
    fake = FakeLLM(
        [
            RateLimitError("429"),
            LLMTimeoutError("timeout"),
            LLMResponse(text="Recovered", tool_requests=(), stop_reason="stop"),
        ]
    )
    client = RetryingLLMClient(fake, max_attempts=3, backoff_seconds=1.0, sleep=delays.append)
    resp = client.send([Message.user("Hi")])
    assert resp.text == "Recovered"
    assert delays == [1.0, 2.0]


def test_retrying_client_stops_after_max_attempts_and_reraises() -> None:
    delays: list[float] = []
    fake = FakeLLM(
        [
            APIError("500", status_code=500),
            APIError("502", status_code=502),
            APIError("503", status_code=503),
        ]
    )
    client = RetryingLLMClient(fake, max_attempts=3, backoff_seconds=1.0, sleep=delays.append)
    with pytest.raises(APIError) as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.status_code == 503
    assert delays == [1.0, 2.0]


@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_retrying_client_does_not_retry_client_errors(status_code: int) -> None:
    delays: list[float] = []
    fake = FakeLLM([APIError("client error", status_code=status_code)])
    client = RetryingLLMClient(fake, max_attempts=3, backoff_seconds=1.0, sleep=delays.append)
    with pytest.raises(APIError) as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.status_code == status_code
    assert len(fake.calls) == 1
    assert delays == []


def test_retrying_client_retries_connection_failure_without_status() -> None:
    delays: list[float] = []
    fake = FakeLLM([APIError("connection error"), LLMResponse(text="ok")])
    client = RetryingLLMClient(fake, sleep=delays.append)
    assert client.send([Message.user("Hi")]).text == "ok"
    assert delays == [1.0]


def test_retrying_client_reraises_unrelated_exception_at_once() -> None:
    delays: list[float] = []
    fake = FakeLLM([ValueError("bug")])
    client = RetryingLLMClient(fake, sleep=delays.append)
    with pytest.raises(ValueError, match="bug"):
        client.send([Message.user("Hi")])
    assert len(fake.calls) == 1
    assert delays == []


def test_retrying_client_backoff_doubles_each_attempt() -> None:
    delays: list[float] = []
    fake = FakeLLM([RateLimitError("429")] * 4)
    client = RetryingLLMClient(fake, max_attempts=4, backoff_seconds=1.0, sleep=delays.append)
    with pytest.raises(RateLimitError):
        client.send([Message.user("Hi")])
    assert len(fake.calls) == 4
    assert delays == [1.0, 2.0, 4.0]  # no sleep after the last attempt


@pytest.mark.parametrize("max_attempts", [0, -1])
def test_retrying_client_rejects_invalid_max_attempts(max_attempts: int) -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        RetryingLLMClient(FakeLLM([]), max_attempts=max_attempts)


def test_retrying_http_client_recovers_after_two_server_errors() -> None:
    replies = iter(
        [httpx.Response(500), httpx.Response(500), httpx.Response(200, json=_groq_reply("ok"))]
    )
    delays: list[float] = []
    http = make_client({("POST", _URL): lambda _request: next(replies)})
    client = RetryingLLMClient(GroqClient(_settings(), client=http), sleep=delays.append)
    assert client.send([Message.user("Hi")]).text == "ok"
    assert delays == [1.0, 2.0]


def _ok() -> httpx.Response:
    return httpx.Response(200, json=_groq_reply("ok"))


def _timeout(_request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out at https://api.groq.com/?key=gsk_super_secret_token_999")


@pytest.mark.parametrize(
    "replies",
    [
        pytest.param([_ok()], id="success"),
        pytest.param([httpx.Response(429), _ok()], id="429-then-success"),
        pytest.param([httpx.Response(500)] * 3, id="500-exhausted"),
        pytest.param([_timeout, _ok()], id="timeout-then-success"),
        pytest.param([_timeout] * 3, id="timeout-exhausted"),
        pytest.param([httpx.Response(401)], id="401"),
        pytest.param([httpx.Response(200, text="not json")], id="not-json"),
    ],
)
def test_no_secrets_headers_or_message_text_in_logs(
    replies: list[httpx.Response | object], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    secret = "gsk_super_secret_token_999"
    user_text = "my private question about taxes"
    forbidden = [secret, f"Bearer {secret}", "application/json", user_text]

    queue = iter(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        reply = next(queue)
        return reply(request) if callable(reply) else reply  # type: ignore[return-value]

    http = make_client({("POST", _URL): handler})
    client = RetryingLLMClient(GroqClient(_settings(secret), client=http), sleep=lambda _: None)
    try:
        client.send([Message.user(user_text)], system="secret system prompt")
    except (APIError, RateLimitError, LLMTimeoutError):
        pass  # failures are expected for some cases; only the logs matter here

    assert caplog.records, "expected at least one log record"
    for record in caplog.records:
        searchable = " ".join([record.getMessage(), str(record.args), record.exc_text or ""])
        for item in forbidden + ["secret system prompt"]:
            assert item not in searchable, (
                f"{item!r} leaked into log record {record.getMessage()!r}"
            )


def test_retry_is_logged_with_attempt_and_error_type(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    fake = FakeLLM([RateLimitError("429 for https://x"), LLMResponse(text="ok")])
    RetryingLLMClient(fake, sleep=lambda _: None).send([Message.user("Hi")])
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["llm_retry attempt=1 error=RateLimitError delay_s=1.0"]


def test_failed_request_is_logged_with_duration(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    http = make_client({("POST", _URL): _timeout})
    with pytest.raises(LLMTimeoutError):
        GroqClient(_settings(), client=http).send([Message.user("Hi")])
    records = [r for r in caplog.records if r.getMessage().startswith("llm_request")]
    assert len(records) == 1
    assert "outcome=ReadTimeout" in records[0].getMessage()
    assert "duration_ms=" in records[0].getMessage()


def test_build_llm_client_returns_retrying_client() -> None:
    client = build_llm_client(_settings())
    assert isinstance(client, RetryingLLMClient)


@pytest.mark.parametrize(
    ("header", "expected"),
    [("12", 12.0), (" 2.5 ", 2.5), ("0", 0.0), ("-3", None), ("soon", None), ("nan", None)],
)
def test_429_retry_after_header_is_parsed(header: str, expected: float | None) -> None:
    http = make_client({("POST", _URL): httpx.Response(429, headers={"retry-after": header})})
    client = GroqClient(_settings(), client=http)
    with pytest.raises(RateLimitError) as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.retry_after == expected


def test_429_without_retry_after_header_has_no_retry_after() -> None:
    http = make_client({("POST", _URL): httpx.Response(429)})
    client = GroqClient(_settings(), client=http)
    with pytest.raises(RateLimitError) as exc_info:
        client.send([Message.user("Hi")])
    assert exc_info.value.retry_after is None


def test_retrying_client_waits_for_retry_after_on_rate_limit() -> None:
    delays: list[float] = []
    fake = FakeLLM(
        [
            RateLimitError("429", retry_after=20.0),
            RateLimitError("429", retry_after=7.0),
            LLMResponse(text="ok"),
        ]
    )
    client = RetryingLLMClient(fake, max_attempts=3, backoff_seconds=1.0, sleep=delays.append)
    assert client.send([Message.user("Hi")]).text == "ok"
    # 20 s asked for; second wait is the larger of the 2 s backoff and the 7 s asked for.
    assert delays == [20.0, 7.0]


def test_retrying_client_keeps_backoff_when_retry_after_is_shorter() -> None:
    delays: list[float] = []
    fake = FakeLLM([RateLimitError("429", retry_after=0.5), LLMResponse(text="ok")])
    RetryingLLMClient(fake, backoff_seconds=3.0, sleep=delays.append).send([Message.user("Hi")])
    assert delays == [3.0]


def test_retrying_client_caps_retry_after() -> None:
    delays: list[float] = []
    fake = FakeLLM([RateLimitError("429", retry_after=3600.0), LLMResponse(text="ok")])
    RetryingLLMClient(fake, sleep=delays.append).send([Message.user("Hi")])
    assert delays == [MAX_RATE_LIMIT_WAIT_SECONDS]


def test_retry_after_is_ignored_for_other_errors() -> None:
    delays: list[float] = []
    fake = FakeLLM([LLMTimeoutError("timeout"), LLMResponse(text="ok")])
    RetryingLLMClient(fake, backoff_seconds=1.0, sleep=delays.append).send([Message.user("Hi")])
    assert delays == [1.0]


def test_retry_log_shows_delay_but_not_header_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    fake = FakeLLM([RateLimitError("429", retry_after=12.0), LLMResponse(text="ok")])
    RetryingLLMClient(fake, sleep=lambda _: None).send([Message.user("Hi")])
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["llm_retry attempt=1 error=RateLimitError delay_s=12.0"]


@pytest.mark.parametrize("content", ["", None, "   \n\t ", []])
def test_reply_with_no_text_and_no_tool_call_raises_empty_reply_error(content: object) -> None:
    http = make_client({("POST", _URL): httpx.Response(200, json=_groq_reply(content=content))})  # type: ignore[arg-type]
    client = GroqClient(_settings(), client=http)
    with pytest.raises(EmptyReplyError):
        client.send([Message.user("Hi")])


def test_empty_tool_calls_list_with_no_text_is_still_empty() -> None:
    reply = _groq_reply(content="", tool_calls=[])
    http = make_client({("POST", _URL): httpx.Response(200, json=reply)})
    with pytest.raises(EmptyReplyError):
        GroqClient(_settings(), client=http).send([Message.user("Hi")])


def test_tool_call_with_empty_text_is_not_an_empty_reply() -> None:
    reply = _groq_reply(
        content="",
        tool_calls=[
            {
                "id": "call_a",
                "type": "function",
                "function": {"name": "search", "arguments": '{"q": "x"}'},
            }
        ],
        finish_reason="tool_calls",
    )
    http = make_client({("POST", _URL): httpx.Response(200, json=reply)})
    resp = GroqClient(_settings(), client=http).send([Message.user("Hi")])
    assert resp.text == ""
    assert len(resp.tool_requests) == 1


@pytest.mark.parametrize(
    ("finish_reason", "logged"),
    [("length", "length"), ("stop", "stop"), ("secret key sk-12345\nINJECT", "unrecognised")],
)
def test_empty_reply_logs_only_a_safe_finish_reason(
    caplog: pytest.LogCaptureFixture, finish_reason: str, logged: str
) -> None:
    caplog.set_level(logging.WARNING)
    reply = _groq_reply(content="", finish_reason=finish_reason)
    http = make_client({("POST", _URL): httpx.Response(200, json=reply)})
    with pytest.raises(EmptyReplyError):
        GroqClient(_settings(), client=http).send([Message.user("Hi")])
    messages = [r.getMessage() for r in caplog.records]
    assert messages == [f"llm_empty_reply finish_reason={logged}"]


def test_retrying_client_retries_an_empty_reply_then_succeeds() -> None:
    delays: list[float] = []
    fake = FakeLLM([EmptyReplyError("empty"), LLMResponse(text="Answer")])
    client = RetryingLLMClient(fake, backoff_seconds=1.0, sleep=delays.append)
    assert client.send([Message.user("Hi")]).text == "Answer"
    assert delays == [1.0]


def test_retrying_client_gives_up_on_repeated_empty_replies() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_groq_reply(content=""))

    delays: list[float] = []
    http = make_client({("POST", _URL): handler})
    client = RetryingLLMClient(GroqClient(_settings(), client=http), sleep=delays.append)
    with pytest.raises(EmptyReplyError):
        client.send([Message.user("Hi")])
    assert len(calls) == 3
    assert delays == [1.0, 2.0]
