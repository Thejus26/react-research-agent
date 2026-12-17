"""Command-line interface for the ReAct research assistant."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from assistant.agent import Agent
from assistant.config import MAX_ITERATIONS, MAX_OBSERVATION_CHARS, load_settings
from assistant.errors import APIError, ConfigError, LLMError, MaxIterationsError
from assistant.llm import LLMClient, build_llm_client
from assistant.models import TraceStep
from assistant.tools import build_default_registry
from assistant.tools.registry import ToolRegistry
from assistant.trace import render_trace, save_trace

# Third-party loggers that would otherwise write full request URLs (including model-chosen
# query strings) at INFO/DEBUG.
_QUIET_LOGGERS = ("httpx", "httpcore")

# Some models emit citation markers such as 【1†L13-L20】 that mean nothing to a reader.
_CITATION_MARKER = re.compile(r"[ \t]*【[^】\n]{0,80}】")


def _strip_citation_markers(text: str) -> str:
    """Remove 【...】 citation markers from the text shown to the user (the trace stays raw)."""
    return _CITATION_MARKER.sub("", text)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="assistant",
        description="ReAct research assistant.",
    )
    parser.add_argument(
        "question",
        nargs="?",
        default=None,
        help="Question to answer. Omit to start interactive mode.",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Print the reasoning trace to stderr.",
    )
    parser.add_argument(
        "--save-trace",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "Save the reasoning trace to PATH (JSON if ending in .json). "
            "Not available in interactive mode."
        ),
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase log verbosity (-v for INFO, -vv for DEBUG).",
    )
    return parser


def _configure_logging(verbosity: int) -> None:
    if verbosity >= 2:
        level = logging.DEBUG
    elif verbosity == 1:
        level = logging.INFO
    else:
        level = logging.WARNING
    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def _harden_streams() -> None:
    """Make stdout/stderr replace unencodable characters instead of raising."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="replace")


def _format_llm_error(exc: LLMError) -> str:
    if isinstance(exc, APIError) and exc.status_code is not None:
        return f"{type(exc).__name__} (status {exc.status_code})"
    return type(exc).__name__


def _emit_trace(
    steps: Sequence[TraceStep],
    *,
    question: str,
    show_trace: bool,
    save_path: Path | None,
) -> int:
    """Print and/or save the trace; return 0, or 1 if the trace file could not be written."""
    if show_trace:
        print(render_trace(steps, question=question), file=sys.stderr)
    if save_path is not None:
        as_json = save_path.suffix.lower() == ".json"
        try:
            save_trace(steps, save_path, question=question, as_json=as_json, overwrite=False)
        except FileExistsError:
            print("Error saving trace: refusing to overwrite an existing file.", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"Error saving trace: {type(exc).__name__}", file=sys.stderr)
            return 1
    return 0


def _ask(
    agent: Agent,
    question: str,
    *,
    show_trace: bool,
    save_path: Path | None,
) -> int:
    """Run one question: print the answer to stdout, errors/trace to stderr; return exit code."""
    try:
        answer = agent.run(question)
    except MaxIterationsError as exc:
        print(f"Error: step limit reached ({len(exc.trace)} steps).", file=sys.stderr)
        _emit_trace(exc.trace, question=question, show_trace=show_trace, save_path=save_path)
        return 1
    except LLMError as exc:
        print(f"LLM error: {_format_llm_error(exc)}", file=sys.stderr)
        _emit_trace(agent.trace, question=question, show_trace=show_trace, save_path=save_path)
        return 1

    print(_strip_citation_markers(answer))
    return _emit_trace(agent.trace, question=question, show_trace=show_trace, save_path=save_path)


def _run_interactive(agent: Agent, *, show_trace: bool) -> int:
    """Answer questions from the prompt on one agent until exit, quit, empty line or EOF."""
    while True:
        # The prompt goes to stderr so stdout carries only answers.
        print("> ", end="", file=sys.stderr, flush=True)
        try:
            line = input()
        except EOFError:
            return 0
        question = line.strip()
        if not question or question.lower() in {"exit", "quit"}:
            return 0
        _ask(agent, question, show_trace=show_trace, save_path=None)


def main(
    argv: Sequence[str] | None = None,
    *,
    llm: LLMClient | None = None,
    registry: ToolRegistry | None = None,
) -> int:
    """Run the assistant CLI and return a process exit code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    _harden_streams()
    _configure_logging(args.verbose)

    if args.question is not None and not args.question.strip():
        print("Error: question must not be empty.", file=sys.stderr)
        return 2

    if args.question is None and args.save_trace is not None:
        print(
            "Error: --save-trace needs a question argument (not available in interactive mode).",
            file=sys.stderr,
        )
        return 2

    if args.save_trace is not None and args.save_trace.exists():
        print(
            "Error saving trace: refusing to overwrite an existing file.",
            file=sys.stderr,
        )
        return 1

    if llm is None or registry is None:
        try:
            settings = load_settings()
            if llm is None:
                llm = build_llm_client(settings)
            if registry is None:
                registry = build_default_registry(settings)
        except ConfigError as exc:
            hint = "" if ".env" in str(exc) else " (check your .env file)"
            print(f"Configuration error: {exc}{hint}", file=sys.stderr)
            return 2
        max_iterations = settings.max_iterations
        max_observation_chars = settings.max_observation_chars
    else:
        max_iterations = MAX_ITERATIONS
        max_observation_chars = MAX_OBSERVATION_CHARS

    agent = Agent(
        llm,
        registry,
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
    )

    try:
        if args.question is not None:
            return _ask(
                agent,
                args.question,
                show_trace=args.trace,
                save_path=args.save_trace,
            )
        return _run_interactive(agent, show_trace=args.trace)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
