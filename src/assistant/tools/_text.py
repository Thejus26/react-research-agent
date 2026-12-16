"""Clean untrusted external text before it reaches the model."""

import re
import unicodedata

_DROP_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co"})
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t]+")
_TRAILING_SPACE_RE = re.compile(r" +\n")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
# Vertical tab, form feed and NEL are line or page breaks; dropping them would fuse words.
_BREAK_CHARS = str.maketrans({"\x0b": "\n", "\x0c": "\n", "\x85": "\n"})


def truncation_marker(dropped: int) -> str:
    """Return the visible truncation suffix for *dropped* omitted characters."""
    return f"... [truncated, {dropped} more characters]"


def clean_text(text: str, max_chars: int) -> str:
    """Sanitize and bound external text for model consumption.

    The returned string may exceed *max_chars* by the length of the appended
    ``truncation_marker`` when truncation occurs; callers should budget for it.
    Cleaning is linear but runs per character in Python, so callers should cap the
    size of very large inputs (for example response bytes) before calling.

    Invisible characters outside the four dropped Unicode categories (variation selectors,
    Hangul fillers, braille blank, non-breaking space) are not removed.

    Raises:
        ValueError: if *max_chars* is less than 1.
        TypeError: if *text* is not a ``str``.
    """
    if max_chars < 1:
        raise ValueError(f"max_chars must be at least 1, got {max_chars}")
    if not isinstance(text, str):
        raise TypeError(f"text must be str, got {type(text).__name__}")
    if not text:
        return ""

    # 1. Normalize line endings; vertical tab, form feed and NEL count as line breaks.
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").translate(_BREAK_CHARS)

    # 2. Drop control (except \n and \t), format, surrogate, and private-use chars.
    filtered = "".join(
        ch
        for ch in normalized
        if ch in ("\n", "\t") or unicodedata.category(ch) not in _DROP_CATEGORIES
    )

    # 3. Collapse tabs/spaces to a single space and strip spaces at line ends.
    collapsed = _HORIZONTAL_SPACE_RE.sub(" ", filtered)
    collapsed = _TRAILING_SPACE_RE.sub("\n", collapsed)

    # 4. Collapse 3+ newlines to 2 and strip leading/trailing whitespace.
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", collapsed).strip()

    # 5. Enforce character cap with visible marker.
    if len(cleaned) > max_chars:
        dropped = len(cleaned) - max_chars
        return cleaned[:max_chars].rstrip() + truncation_marker(dropped)

    return cleaned
