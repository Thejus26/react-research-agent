"""Shared helpers for sanitizing and safely emitting log lines."""

import logging
import warnings


def clean(text: str, max_len: int) -> str:
    """Replace control characters with spaces and cap to ``max_len``."""
    flattened = "".join(" " if ord(ch) < 32 or ch == "\x7f" else ch for ch in text)
    if max_len <= 0:
        return ""
    if len(flattened) <= max_len:
        return flattened
    if max_len <= 3:
        return flattened[:max_len]
    return f"{flattened[: max_len - 3]}..."


def safe_log(logger: logging.Logger, level: int, msg: str, *args: object) -> None:
    """Emit a log record without ever raising into the caller."""
    try:
        logger.log(level, msg, *args)
    except Exception as exc:  # logging must never crash the agent loop
        warnings.warn(f"logging failed: {exc}", RuntimeWarning, stacklevel=2)
