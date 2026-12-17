"""Offline tests for the assistant CLI."""

from __future__ import annotations

import io
import json
import logging
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from assistant.cli import main
from assistant.errors import APIError, EmptyReplyError
from assistant.models import ToolSchema
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, final_answer, tool_call

_NOISY_LOGGERS = ("httpx", "httpcore")


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """`main` reconfigures the root logger (force=True); put everything back afterwards."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    saved_noisy = {name: logging.getLogger(name).level for name in _NOISY_LOGGERS}
    try:
        yield
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
        for name, level in saved_noisy.items():
            logging.getLogger(name).setLevel(level)


@pytest.fixture
def no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep `load_settings` away from any local .env and from ambient settings."""
    monkeypatch.setattr("assistant.config.load_dotenv", lambda *a, **kw: False)
    for name in ("LLM_API_KEY", "MODEL_NAME", "SEARCH_API_KEY", "MAX_ITERATIONS"):
        monkeypatch.delenv(name, raising=False)


def _echo_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(
        ToolSchema(
            name="echo",
            description="Echo input text.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        ),
        lambda text: f"echo:{text}",
    )
    return reg


def _feed_input(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> None:
    """Patch `input` to return `lines`, then raise EOFError; the prompt argument is ignored."""
    it = iter(lines)

    def fake_input(*_args: Any) -> str:
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", fake_input)


class _InterruptLLM:
    """LLM stand-in that simulates Ctrl+C during a model call."""

    def send(self, *_args: Any, **_kwargs: Any) -> Any:
        raise KeyboardInterrupt


# --- single question -------------------------------------------------------------------------


def test_single_question_prints_answer_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeLLM([final_answer("4")])
    code = main(["what is 2+2"], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "4\n"
    assert captured.err == ""


def test_trace_flag_prints_to_stderr_only(capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeLLM(
        [
            tool_call("echo", {"text": "hi"}, thought="Need to echo"),
            final_answer("done"),
        ]
    )
    code = main(["say hi", "--trace"], llm=fake, registry=_echo_registry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "done\n"
    assert "Need to echo" in captured.err
    assert "echo:hi" in captured.err


def test_non_encodable_answer_does_not_crash_on_cp1252_stdout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buf = io.BytesIO()
    stdout = io.TextIOWrapper(buf, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", stdout)

    fake = FakeLLM([final_answer("ok ✓ 漢字")])
    code = main(["q"], llm=fake, registry=ToolRegistry())
    stdout.flush()

    assert code == 0
    assert buf.getvalue() == b"ok ? ??\n"


# --- --save-trace ----------------------------------------------------------------------------


def test_save_trace_text_no_overwrite_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    txt_path = tmp_path / "trace.txt"
    fake1 = FakeLLM([final_answer("first")])
    assert main(["q1", "--save-trace", str(txt_path)], llm=fake1, registry=ToolRegistry()) == 0
    original = txt_path.read_text(encoding="utf-8")
    assert "q1" in original

    # Second run to existing path must fail with exit code 1 and leave file unchanged.
    fake2 = FakeLLM([final_answer("second")])
    code2 = main(["q2", "--save-trace", str(txt_path)], llm=fake2, registry=ToolRegistry())
    captured = capsys.readouterr()
    assert code2 == 1
    assert "Error saving trace" in captured.err
    assert txt_path.read_text(encoding="utf-8") == original

    # .json path writes valid JSON.
    json_path = tmp_path / "trace.json"
    fake3 = FakeLLM([final_answer("third")])
    assert main(["q3", "--save-trace", str(json_path)], llm=fake3, registry=ToolRegistry()) == 0
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["question"] == "q3"


def test_save_trace_to_existing_path_fails_before_calling_the_llm(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "trace.txt"
    path.write_text("keep me", encoding="utf-8")
    fake = FakeLLM([])

    code = main(["q", "--save-trace", str(path)], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 1
    assert fake.calls == []
    assert captured.out == ""
    assert "Error saving trace" in captured.err
    assert path.read_text(encoding="utf-8") == "keep me"


def test_save_trace_parent_is_a_file_returns_1_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    fake = FakeLLM([final_answer("the answer")])

    code = main(["q", "--save-trace", str(blocker / "t.txt")], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == "the answer\n"
    assert "Error saving trace" in captured.err
    assert "Traceback" not in captured.err


def test_save_trace_os_error_returns_1_without_traceback_or_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(*_args: Any, **_kwargs: Any) -> Path:
        raise PermissionError("secret-detail")

    monkeypatch.setattr("assistant.cli.save_trace", boom)
    fake = FakeLLM([final_answer("the answer")])

    code = main(["q", "--save-trace", str(tmp_path / "t.txt")], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == "the answer\n"
    assert "PermissionError" in captured.err
    assert "secret-detail" not in captured.err
    assert "Traceback" not in captured.err


def test_save_trace_in_interactive_mode_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeLLM([])
    code = main(["--save-trace", str(tmp_path / "t.txt")], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 2
    assert "--save-trace" in captured.err
    assert fake.calls == []


# --- error mapping ---------------------------------------------------------------------------


def test_empty_reply_returns_1_with_a_message_not_a_silent_success(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeLLM([EmptyReplyError("model returned neither text nor a tool call")])
    code = main(["hello"], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "EmptyReplyError" in captured.err
    assert "Traceback" not in captured.err


def test_api_error_returns_1_without_traceback_or_secret(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeLLM([APIError("secret-body-sk-12345", status_code=503)])
    code = main(["hello"], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "APIError" in captured.err
    assert "503" in captured.err
    assert "secret-body-sk-12345" not in captured.err
    assert "Traceback" not in captured.err


def test_api_error_with_trace_flag_shows_the_partial_trace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeLLM(
        [tool_call("echo", {"text": "hi"}, thought="first hop"), APIError("x", status_code=500)]
    )
    code = main(["q", "--trace"], llm=fake, registry=_echo_registry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "first hop" in captured.err
    assert "echo:hi" in captured.err


def test_max_iterations_returns_1_and_shows_partial_trace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeLLM([tool_call("echo", {"text": f"step-{i}"}) for i in range(20)])
    code = main(["loop", "--trace"], llm=fake, registry=_echo_registry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "step limit reached" in captured.err.lower()
    assert "step-0" in captured.err


def test_max_iterations_with_save_trace_still_saves_the_partial_trace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "partial.txt"
    fake = FakeLLM([tool_call("echo", {"text": f"step-{i}"}) for i in range(20)])

    code = main(["loop", "--save-trace", str(path)], llm=fake, registry=_echo_registry())

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "step limit reached" in captured.err.lower()
    assert "step-0" in path.read_text(encoding="utf-8")


def test_missing_llm_api_key_returns_2_and_leaks_no_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], no_dotenv: None
) -> None:
    monkeypatch.setenv("MODEL_NAME", "secret-model-xyz")
    monkeypatch.setenv("SEARCH_API_KEY", "secret-search-key")

    code = main(["hello"])

    captured = capsys.readouterr()
    assert code == 2
    assert "LLM_API_KEY" in captured.err
    assert "secret-model-xyz" not in captured.err
    assert "secret-search-key" not in captured.err
    assert "Traceback" not in captured.err


def test_missing_model_name_does_not_leak_the_api_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], no_dotenv: None
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-123")

    code = main(["hello"])

    captured = capsys.readouterr()
    assert code == 2
    assert "MODEL_NAME" in captured.err
    assert "sk-secret-123" not in captured.err


def test_invalid_numeric_setting_returns_2_and_does_not_echo_the_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], no_dotenv: None
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-123")
    monkeypatch.setenv("MODEL_NAME", "some-model")
    monkeypatch.setenv("MAX_ITERATIONS", "abc-secret")

    code = main(["hello"])

    captured = capsys.readouterr()
    assert code == 2
    assert "MAX_ITERATIONS" in captured.err
    assert "abc-secret" not in captured.err
    assert "sk-secret-123" not in captured.err


def test_empty_question_returns_2(capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeLLM([final_answer("unused")])
    code = main(["   "], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 2
    assert "empty" in captured.err.lower()


def test_unknown_option_returns_2(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--bogus"], llm=FakeLLM([]), registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "--bogus" in captured.err


def test_help_returns_0(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--help"], llm=FakeLLM([]), registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert "--save-trace" in captured.out


def test_keyboard_interrupt_during_a_run_returns_130(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["q"], llm=_InterruptLLM(), registry=ToolRegistry())  # type: ignore[arg-type]

    captured = capsys.readouterr()
    assert code == 130
    assert captured.out == ""
    assert "Interrupted" in captured.err
    assert "Traceback" not in captured.err


# --- interactive mode ------------------------------------------------------------------------


def test_interactive_mode_shares_history_and_exits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, ["first question", "second question", "exit"])

    fake = FakeLLM([final_answer("ans1"), final_answer("ans2")])
    code = main([], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "ans1\nans2\n"
    assert "> " in captured.err
    assert len(fake.calls) == 2
    second_call_contents = [m.content for m in fake.calls[1].messages]
    assert "first question" in second_call_contents
    assert "ans1" in second_call_contents


@pytest.mark.parametrize("terminator", ["", "   ", "quit", "QUIT", "exit"])
def test_interactive_mode_ends_on_empty_line_or_quit_word(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], terminator: str
) -> None:
    _feed_input(monkeypatch, ["q1", terminator, "never asked"])
    fake = FakeLLM([final_answer("ans1"), final_answer("unused")])

    code = main([], llm=fake, registry=ToolRegistry())

    assert code == 0
    assert capsys.readouterr().out == "ans1\n"
    assert len(fake.calls) == 1


def test_interactive_mode_ends_on_eof(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, ["q1"])  # then EOFError
    fake = FakeLLM([final_answer("ans1")])

    assert main([], llm=fake, registry=ToolRegistry()) == 0
    assert capsys.readouterr().out == "ans1\n"


def test_interactive_mode_continues_after_llm_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, ["q1", "q2", "exit"])
    fake = FakeLLM([APIError("boom", status_code=502), final_answer("recovered")])

    code = main([], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "recovered\n"
    assert "APIError" in captured.err
    assert "502" in captured.err


def test_interactive_mode_continues_after_max_iterations(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, ["loop forever", "simple", "exit"])
    script = [tool_call("echo", {"text": f"s{i}"}) for i in range(10)]
    fake = FakeLLM([*script, final_answer("recovered")])

    code = main([], llm=fake, registry=_echo_registry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "recovered\n"
    assert "step limit reached" in captured.err.lower()


def test_interactive_mode_with_trace_prints_each_trace_to_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _feed_input(monkeypatch, ["q1", "q2"])
    fake = FakeLLM([final_answer("ans1"), final_answer("ans2")])

    code = main(["--trace"], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "ans1\nans2\n"
    assert "Question: q1" in captured.err
    assert "Question: q2" in captured.err


def test_interactive_keyboard_interrupt_at_prompt_returns_130(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupt(*_args: Any) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)

    code = main([], llm=FakeLLM([]), registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 130
    assert captured.out == ""
    assert "Interrupted" in captured.err


# --- logging ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("flags", "expect_step", "expect_thought", "level"),
    [
        ([], False, False, logging.WARNING),
        (["-v"], True, False, logging.INFO),
        (["-vv"], True, True, logging.DEBUG),
    ],
)
def test_verbosity_controls_logging_on_stderr(
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    expect_step: bool,
    expect_thought: bool,
    level: int,
) -> None:
    fake = FakeLLM([tool_call("echo", {"text": "x"}, thought="pondering"), final_answer("ok")])

    assert main(["hi", *flags], llm=fake, registry=_echo_registry()) == 0

    captured = capsys.readouterr()
    assert captured.out == "ok\n"
    assert logging.getLogger().level == level
    assert ("react_step" in captured.err) is expect_step
    assert ("react_thought" in captured.err) is expect_thought


def test_http_client_loggers_stay_quiet_even_with_vv(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeLLM([final_answer("ok")])
    assert main(["hi", "-vv"], llm=fake, registry=ToolRegistry()) == 0
    capsys.readouterr()

    for name in _NOISY_LOGGERS:
        assert logging.getLogger(name).level == logging.WARNING


# --- structure -------------------------------------------------------------------------------


def _code_names(path: Path) -> set[str]:
    """Return NAME tokens of a source file (comments and strings are not NAME tokens)."""
    text = path.read_text(encoding="utf-8")
    return {
        tok.string
        for tok in tokenize.generate_tokens(io.StringIO(text).readline)
        if tok.type == tokenize.NAME
    }


def test_print_appears_only_in_cli_module() -> None:
    src_root = Path(__file__).resolve().parent.parent / "src" / "assistant"
    forbidden = {"print", "breakpoint", "pdb"}
    offenders: list[str] = []
    for py_file in src_root.rglob("*.py"):
        if py_file.name == "cli.py":
            continue
        if _code_names(py_file) & forbidden:
            offenders.append(str(py_file.relative_to(src_root)))
    assert offenders == []


def test_cli_registered_as_module_entry_point() -> None:
    main_module = Path(__file__).resolve().parent.parent / "src" / "assistant" / "__main__.py"
    assert "raise SystemExit(main())" in main_module.read_text(encoding="utf-8")


# --- citation markers ------------------------------------------------------------------------


def test_citation_markers_are_stripped_from_the_answer_but_kept_in_the_trace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    raw = "The Moon is 384,400 km away 【1†L13-L20】 on average.【2†L1-L2】"
    fake = FakeLLM([final_answer(raw)])
    code = main(["how far is the moon", "--trace"], llm=fake, registry=ToolRegistry())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "The Moon is 384,400 km away on average.\n"
    assert "【1†L13-L20】" in captured.err


def test_answer_without_markers_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeLLM([final_answer("Use [1] and (a) as written.")])
    main(["q"], llm=fake, registry=ToolRegistry())
    assert capsys.readouterr().out == "Use [1] and (a) as written.\n"
