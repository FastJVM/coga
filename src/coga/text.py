"""Small text helpers shared by modules that read captured child output."""

from __future__ import annotations

import re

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
    return "[... truncated ...]\n" + text[-(limit - 20):]


def failure_report(stderr: str) -> str | None:
    """What a failed child's stderr says about its failure, for a log event.

    The last traceback, from its header to the end, capped at
    `TRACEBACK_LIMIT`; without one, the last non-empty line; None when the
    stream is blank.
    """
    text = strip_ansi(stderr)
    start = text.rfind(TRACEBACK_HEADER)
    if start >= 0:
        return cap_tail(text[start:].strip(), TRACEBACK_LIMIT)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else None


def last_line(text: str) -> str:
    """The last non-empty line of `text` (a one-line summary of a report)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


__all__ = [
    "ANSI_RE", "TRACEBACK_HEADER", "TRACEBACK_LIMIT", "cap_tail",
    "failure_report", "last_line", "strip_ansi",
]
