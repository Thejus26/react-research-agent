"""Tests for structured logging in Agent.run and ToolRegistry.execute."""

from __future__ import annotations

import logging
import re
import subprocess  # noqa: S404 - fresh interpreter for the import-time logging check
import sys
from pathlib import Path
from typing import Any

import pytest

import assistant
from assistant.agent import Agent
from assistant.errors import APIError, InvalidArgumentsError, ToolExecutionError, UnknownToolError
from assistant.logtext import clean
from assistant.models import ToolSchema
from assistant.tools.registry import ToolRegistry, _summarize_arguments
from tests.fakes import FakeLLM, final_answer, request, tool_call, tool_calls


def _echo_schema(name: str = "echo") -> ToolSchema:
    return ToolSchema(
        name=name,
        description="Echo text.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
    )


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records]


def _tool_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage().startswith("tool_call ")]


class _RaisingFilter(logging.Filter):
    """A hostile logging filter that raises on every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        raise RuntimeError("filter exploded")


# --- Scenario 1: react_step and tool_call lines -------------------------------------------------


def test_two_step_run_logs_steps_and_tool_call(caplog: pytest.LogCaptureFixture) -> None:
    """Two-step run logs react_step for both steps and one tool_call ok=True."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: f"echo:{text}")
    llm = FakeLLM([tool_call("echo", {"text": "hi"}, thought="calling echo"), final_answer("done")])

    assert Agent(llm, registry=registry).run("hello") == "done"

    messages = _messages(caplog)
    assert "react_step step=1 thought_chars=12 actions=echo" in messages
    assert "react_step step=2 thought_chars=4 actions=final" in messages
    lines = [r.getMessage() for r in _tool_lines(caplog)]
    assert len(lines) == 1
    assert "name=echo" in lines[0]
    assert "ok=True" in lines[0]
    assert "result_chars=7" in lines[0]  # len("echo:hi")


def test_multiple_tool_requests_in_one_step_log_comma_list(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A step with two tool requests logs actions=a,b and one tool_call line each."""
    caplog.set_level(logging.INFO)
    registry = ToolRegistry()
    registry.register(_echo_schema("alpha"), lambda text: text)
    registry.register(_echo_schema("beta"), lambda text: text)
    llm = FakeLLM(
        [
            tool_calls(request("alpha", {"text": "1"}), request("beta", {"text": "2"})),
            final_answer("ok"),
        ]
    )

    Agent(llm, registry=registry).run("go")

    assert any(m.endswith("actions=alpha,beta") for m in _messages(caplog))
    assert len(_tool_lines(caplog)) == 2


# --- Scenario 2: failure paths log WARNING with class name only ----------------------------------


def test_failing_tool_logs_warning_with_class_name_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Failing tool logs WARNING with exception class name, not exception message."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()

    def boom(text: str) -> str:
        raise RuntimeError("secret-internal-failure-detail")

    registry.register(_echo_schema(), boom)

    with pytest.raises(ToolExecutionError):
        registry.execute("echo", {"text": "hi"})

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    msg = warnings[0].getMessage()
    assert "ok=False" in msg
    assert "error=ToolExecutionError" in msg
    assert re.search(r"duration_ms=\d+", msg)
    assert "secret-internal-failure-detail" not in "\n".join(_messages(caplog))


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("missing", {"text": "x"}, "UnknownToolError"),
        ("echo", ["not", "an", "object"], "InvalidArgumentsError"),
        ("echo", {"wrong": "x"}, "InvalidArgumentsError"),
        ("returns_int", {"text": "x"}, "ToolExecutionError"),
    ],
)
def test_pre_execution_and_result_failures_log_ok_false(
    caplog: pytest.LogCaptureFixture, name: str, arguments: Any, error: str
) -> None:
    """Unknown tool, bad arguments and a non-text result each write one WARNING line."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)
    registry.register(_echo_schema("returns_int"), lambda text: 5)  # type: ignore[arg-type,return-value]

    with pytest.raises((UnknownToolError, InvalidArgumentsError, ToolExecutionError)):
        registry.execute(name, arguments)

    lines = _tool_lines(caplog)
    assert len(lines) == 1
    assert lines[0].levelno == logging.WARNING
    assert "ok=False" in lines[0].getMessage()
    assert f"error={error}" in lines[0].getMessage()


def test_failures_through_agent_run_log_ok_false_and_loop_continues(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing tool seen through Agent.run still gets a WARNING and the run completes."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)
    llm = FakeLLM([tool_call("nope", {"text": "x"}), final_answer("recovered")])

    assert Agent(llm, registry=registry).run("go") == "recovered"

    lines = _tool_lines(caplog)
    assert len(lines) == 1
    assert "error=UnknownToolError" in lines[0].getMessage()


# --- Scenario 3: latency -------------------------------------------------------------------------


def test_tool_call_logs_numeric_duration_ms(caplog: pytest.LogCaptureFixture) -> None:
    """duration_ms is present and numeric in the tool_call log line."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)

    registry.execute("echo", {"text": "ping"})

    lines = _tool_lines(caplog)
    assert len(lines) == 1
    assert re.search(r"duration_ms=\d+ ", lines[0].getMessage()) is not None


# --- Scenario 4: _summarize_arguments ------------------------------------------------------------


@pytest.mark.parametrize(
    ("arguments", "forbidden"),
    [
        ({"url": "https://example.com/a?token=abc#x"}, ["token", "abc"]),
        ({"url": "https://user:pw-secret@example.com/a"}, ["user", "pw-secret"]),
        ({"url": "HTTPS://example.com/a?token=abc"}, ["token", "abc"]),
        ({"url": "  https://example.com/a?token=abc"}, ["token", "abc"]),
        ({"url": "//example.com/a?token=abc"}, ["token", "abc"]),
        ({"url": "www.example.com/a?token=abc"}, ["token", "abc"]),
        ({"query": "see https://example.com/?k=SECRETVALUE for details"}, ["SECRETVALUE"]),
        ({"urls": ["https://example.com/?token=abc"]}, ["token", "abc"]),
        ({"opts": {"api_key": "sk-live-123456"}}, ["api_key", "sk-live"]),
        ({"api_key": "sk-live-123456"}, ["sk-live"]),
        ({"query": "what is the user's private question about their health"}, ["private"]),
        ({"bad\nkey": "x"}, ["\n"]),
    ],
)
def test_summarize_arguments_never_leaks_secrets(arguments: Any, forbidden: list[str]) -> None:
    """Credentials, tokens, nested values and free text never appear in the summary."""
    summary = _summarize_arguments(arguments)
    for item in forbidden:
        assert item not in summary


def test_summarize_arguments_keeps_url_host_and_path() -> None:
    """An http(s) URL keeps scheme, host, port and path only."""
    summary = _summarize_arguments({"url": "https://User:pw@Example.com:8443/a/b?x=1#frag"})
    assert summary == "url=https://example.com:8443/a/b"


def test_summarize_arguments_shapes_and_bounds() -> None:
    """Strings show their length, nested values their type, and the result is capped."""
    assert _summarize_arguments({"q": "x" * 200}) == "q=<str len=200>"
    assert _summarize_arguments({"n": 3, "flag": True, "none": None}) == "n=3, flag=True, none=None"
    assert _summarize_arguments({"items": [1, 2], "opts": {"a": 1}}) == (
        "items=<list len=2>, opts=<dict len=1>"
    )
    assert _summarize_arguments({}) == ""
    assert _summarize_arguments(["not", "a", "dict"]) == "<non-object>"
    assert _summarize_arguments("raw-string") == "<non-object>"

    capped = _summarize_arguments({f"key{i}": "x" * 200 for i in range(20)}, max_len=50)
    assert len(capped) <= 50
    assert capped.endswith("...")
    assert len(_summarize_arguments({"a": "b"}, max_len=2)) <= 2


def test_summarize_arguments_never_raises_on_hostile_input() -> None:
    """Objects with a raising __str__ or a raising mapping do not break the summary."""

    class Hostile:
        def __str__(self) -> str:
            raise RuntimeError("no str for you")

        __repr__ = __str__

    class BadMapping(dict[str, Any]):
        def items(self) -> Any:
            raise RuntimeError("items exploded")

    assert _summarize_arguments({"x": Hostile()}) == "x=<Hostile>"
    assert _summarize_arguments(BadMapping(a=1)) == "<unprintable>"
    assert _summarize_arguments({"url": "http://[::1"}) == "url=<str len=11>"


def test_hostile_argument_does_not_crash_execute() -> None:
    """A hostile argument value fails validation as a ToolError, not as a logging crash."""

    class Hostile:
        def __str__(self) -> str:
            raise RuntimeError("no str for you")

    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)

    with pytest.raises(InvalidArgumentsError):
        registry.execute("echo", {"text": Hostile()})


def test_clean_flattens_control_characters_and_cuts() -> None:
    """clean() makes text single-line and bounded."""
    assert clean("a\nb\r\nc\x00d", 50) == "a b  c d"
    assert clean("x" * 10, 6) == "xxx..."
    assert clean("x" * 10, 2) == "xx"


# --- Scenario 5: nothing sensitive in any record -------------------------------------------------


def _record_text(record: logging.LogRecord) -> str:
    return "\n".join([record.getMessage(), str(record.args), str(record.exc_text), str(record.msg)])


def test_logs_never_contain_secrets_prompts_or_results(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No log record leaks the system prompt, user question, tool output, args or API key."""
    caplog.set_level(logging.DEBUG)
    secret_result = "SECRET_TOOL_RESULT_VALUE_999"
    secret_error = "SECRET_EXCEPTION_TEXT_555"
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: secret_result)
    registry.register(
        _echo_schema("boom"), lambda text: (_ for _ in ()).throw(ValueError(secret_error))
    )
    registry.register(
        ToolSchema(
            "fetch",
            "Fetch.",
            {
                "type": "object",
                "properties": {"url": {"type": "string"}, "opts": {"type": "object"}},
                "required": ["url"],
            },
        ),
        lambda url, opts=None: secret_result,
    )

    secret_question = "SECRET_USER_QUESTION_sk-ant-12345"
    secret_system = "SECRET_SYSTEM_PROMPT_XYZ"
    llm = FakeLLM(
        [
            tool_calls(
                request("echo", {"text": "ARG_SECRET_TEXT_777"}),
                request("boom", {"text": "x"}),
                request(
                    "fetch",
                    {
                        "url": "https://user:URLPASSWORD@example.com/p?token=URLTOKEN#FRAG",
                        "opts": {"api_key": "NESTED_KEY_888"},
                    },
                ),
            ),
            final_answer("final"),
        ]
    )

    Agent(llm, registry=registry, system_prompt=secret_system).run(secret_question)

    assert caplog.records  # the scan below must run against real output
    all_text = "\n".join(_record_text(r) for r in caplog.records)
    for secret in (
        secret_result,
        secret_error,
        secret_question,
        secret_system,
        "sk-ant-12345",
        "ARG_SECRET_TEXT_777",
        "URLPASSWORD",
        "URLTOKEN",
        "FRAG",
        "NESTED_KEY_888",
        "api_key",
    ):
        assert secret not in all_text, secret


def test_debug_thought_is_capped_and_single_line(caplog: pytest.LogCaptureFixture) -> None:
    """The DEBUG thought line is content-bearing by design but capped and on one line."""
    caplog.set_level(logging.DEBUG)
    thought = "line one\nINFO forged-record " + "z" * 500
    llm = FakeLLM([final_answer(thought)])

    Agent(llm).run("hi")

    debug = [r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG]
    thoughts = [m for m in debug if m.startswith("react_thought ")]
    assert len(thoughts) == 1
    assert "\n" not in thoughts[0]
    assert len(thoughts[0]) < 260
    assert thoughts[0].endswith("...")


def test_model_controlled_tool_name_cannot_forge_log_lines(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A tool name with newlines and commas stays on one line in every record."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)
    evil = "x\nINFO assistant.tools.registry tool_call name=echo ok=True,y\r" + "n" * 200
    llm = FakeLLM([tool_call(evil, {"text": "x"}), final_answer("done")])

    Agent(llm, registry=registry).run("go")

    for record in caplog.records:
        message = record.getMessage()
        assert "\n" not in message
        assert "\r" not in message
    step = next(m for m in _messages(caplog) if m.startswith("react_step step=1"))
    actions = step.split("actions=", 1)[1]
    assert "," not in actions
    assert len(actions) <= 64


# --- Scenario 6: LLMError ------------------------------------------------------------------------


def test_llm_error_logs_once_at_error_and_propagates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """LLMError produces exactly one ERROR record and still propagates."""
    caplog.set_level(logging.DEBUG)
    agent = Agent(FakeLLM([APIError("upstream 503")]))

    with pytest.raises(APIError):
        agent.run("hello")

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    msg = errors[0].getMessage()
    assert msg == "llm_error step=1 type=APIError"
    assert "upstream 503" not in "\n".join(_messages(caplog))


def test_llm_error_at_second_step_reports_step_two(caplog: pytest.LogCaptureFixture) -> None:
    """An LLM failure after a tool step is logged once with step=2."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)
    llm = FakeLLM([tool_call("echo", {"text": "x"}), APIError("late failure")])

    with pytest.raises(APIError):
        Agent(llm, registry=registry).run("go")

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in errors] == ["llm_error step=2 type=APIError"]


# --- Logging must never change behavior ----------------------------------------------------------


def test_raising_log_filter_does_not_change_tool_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A filter that raises must not turn a successful tool call into a failure."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: f"echo:{text}")
    target = logging.getLogger("assistant.tools.registry")
    hostile = _RaisingFilter()
    target.addFilter(hostile)
    try:
        with pytest.warns(RuntimeWarning, match="logging failed"):
            assert registry.execute("echo", {"text": "hi"}) == "echo:hi"
    finally:
        target.removeFilter(hostile)


def test_raising_log_filter_keeps_original_tool_error(caplog: pytest.LogCaptureFixture) -> None:
    """With a raising filter, the registry still raises the real ToolError."""
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)
    target = logging.getLogger("assistant.tools.registry")
    hostile = _RaisingFilter()
    target.addFilter(hostile)
    try:
        with pytest.warns(RuntimeWarning), pytest.raises(UnknownToolError):
            registry.execute("missing", {"text": "x"})
    finally:
        target.removeFilter(hostile)


def test_raising_log_filter_does_not_break_agent_run(caplog: pytest.LogCaptureFixture) -> None:
    """A raising filter on the agent logger does not change the answer or the LLM error."""
    caplog.set_level(logging.DEBUG)
    target = logging.getLogger("assistant.agent")
    hostile = _RaisingFilter()
    target.addFilter(hostile)
    try:
        with pytest.warns(RuntimeWarning):
            assert Agent(FakeLLM([final_answer("fine")])).run("hi") == "fine"
        with pytest.warns(RuntimeWarning), pytest.raises(APIError):
            Agent(FakeLLM([APIError("x")])).run("hi")
    finally:
        target.removeFilter(hostile)


# --- Scenario 7: import has no logging side effects ----------------------------------------------


def test_importing_modules_does_not_configure_logging() -> None:
    """A fresh interpreter importing the modules ends with no root handlers or level change."""
    src_dir = str(Path(assistant.__file__).resolve().parent.parent)
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "import logging; "
        "import assistant.agent, assistant.tools.registry; "
        "root = logging.getLogger(); "
        "assert root.handlers == [], root.handlers; "
        "assert root.level == logging.WARNING, root.level"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, our own interpreter
        [sys.executable, "-I", "-c", code, src_dir],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# --- failure reason in the tool_call warning ---------------------------------------------------


def test_tool_error_reason_is_logged_so_a_403_differs_from_a_timeout(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()

    def forbidden(text: str) -> str:
        raise ToolExecutionError("fetch failed: HTTP 403")

    def slow(text: str) -> str:
        raise ToolExecutionError("fetch failed: timed out")

    registry.register(_echo_schema("forbidden"), forbidden)
    registry.register(_echo_schema("slow"), slow)

    for name in ("forbidden", "slow"):
        with pytest.raises(ToolExecutionError):
            registry.execute(name, {"text": "x"})

    messages = [r.getMessage() for r in _tool_lines(caplog)]
    assert "error=ToolExecutionError reason=fetch failed: HTTP 403" in messages[0]
    assert "error=ToolExecutionError reason=fetch failed: timed out" in messages[1]


def test_reason_for_non_tool_errors_stays_hidden_and_success_has_no_reason(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()

    def boom(text: str) -> str:
        raise RuntimeError("secret-internal-failure-detail")

    registry.register(_echo_schema(), boom)
    registry.register(_echo_schema("fine"), lambda text: text)

    with pytest.raises(ToolExecutionError):
        registry.execute("echo", {"text": "x"})
    registry.execute("fine", {"text": "x"})

    failed, ok = [r.getMessage() for r in _tool_lines(caplog)]
    assert "secret-internal-failure-detail" not in failed
    assert "reason=tool 'echo' failed: RuntimeError" in failed
    assert "reason=" not in ok


def test_reason_is_single_line_and_capped(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    registry = ToolRegistry()
    registry.register(_echo_schema(), lambda text: text)

    with pytest.raises(UnknownToolError):
        registry.execute("bad\nname" + "x" * 500, {})

    (line,) = _tool_lines(caplog)
    message = line.getMessage()
    assert "\n" not in message
    assert len(message.split("reason=", 1)[1]) <= 130
