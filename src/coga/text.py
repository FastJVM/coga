"""Small text helpers shared by modules that read captured child output."""

from __future__ import annotations

import re
from collections.abc import Iterable

# Any CSI sequence — colour, cursor movement, erase-line — as emitted by a
# child that believes it has a TTY.
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def strip_ansi(text: str) -> str:
    """Drop terminal control sequences captured from a child's coloured output."""
    return ANSI_RE.sub("", text)


# A Python traceback's header line. Its text is fixed by CPython.
TRACEBACK_HEADER = "Traceback (most recent call last):"

# Cap on a traceback written to a tracked log. The tail is kept: the
# exception line, the part a reader needs first, comes last.
TRACEBACK_LIMIT = 4000


def cap_tail(text: str, limit: int) -> str:
    """`text`, or its last `limit` characters behind a truncation marker."""
    if len(text) <= limit:
        return text
    marker = "[... truncated ...]\n"
    return marker + text[-(limit - len(marker)):]


def redact_values(text: str, values: Iterable[str]) -> str:
    """Replace known secret values before shortening a diagnostic."""
    for value in sorted({v for v in values if v}, key=len, reverse=True):
        text = text.replace(value, "[redacted]")
    return text


_URL_USERINFO_RE = re.compile(r"(?<=://)[^/\s]+@")


def redact_url_credentials(text: str) -> str:
    """Drop the `user:password@` part of every URL, as Git prints remotes."""
    return _URL_USERINFO_RE.sub("[redacted]@", text)


def last_line(text: str) -> str:
    """The last non-empty line of `text` (a one-line summary of a report)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


__all__ = [
    "ANSI_RE", "TRACEBACK_HEADER", "TRACEBACK_LIMIT", "cap_tail",
    "last_line", "redact_url_credentials", "redact_values", "strip_ansi",
]
