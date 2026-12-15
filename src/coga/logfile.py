"""Coga's event logs, written by CLI commands.

A live ticket's events go to its own `<ticket dir>/events.log`; deleting the
ticket moves that file to `coga/log/retired/<ref>.log`. Events whose ref has
no ticket directory (bootstrap targets, `system`) and recurring sweep lines
(`append_session_log`) go to this session's `coga/log/<session-id>.log`
(`coga.session`). The legacy shared `coga/log.md` is frozen: nothing appends
to it, and readers still collate its lines. Readers collate the files they
need and parse each one separately; only order within one file is
meaningful.

Events use `YYYY-MM-DD HH:MM v1 [ref] [actor] message` and one LF-terminated
line; encode/decode preserve literal backslashes, LF and CR. Legacy events can
own untagged continuation lines. `parse_events` preserves original spans and
keeps uncertain data opaque. Readers retain their established history semantics.

The log is never a prompt-composition layer. The trim-log ticket owns retention;
`coga/git` describes union merging and the compaction race.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from coga.config import Config
from coga.paths import (
    TICKET_LOG_NAME,
    log_path,
    logs_dir,
    recurring_dir,
    retired_log_path,
    session_log_path,
    tasks_dir,
    ticket_log_path,
)

# `YYYY-MM-DD HH:MM [<ref>] ...` — captures the timestamp and the ref tag.
_LINE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (?:v1 )?\[([^\]]*)\]")
# The same line with its actor and message — `... [<ref>] [<actor>] <message>`.
_ENTRY_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} (?P<version>v1 )?"
    r"\[(?P<ref>[^\]]*)\] \[[^\]]*\] (?P<message>.*)$"
)
_LINE_BYTES_RE = re.compile(rb"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} (?:v1 )?\[([^\]]*)\]")
_ESCAPES = {"\\": "\\\\", "\n": "\\n", "\r": "\\r"}
_ESCAPE_RE = re.compile(r"[\\\n\r]")
_UNESCAPES = {"\\": "\\", "n": "\n", "r": "\r"}
_UNESCAPE_RE = re.compile(r"\\([\\nr])")


def encode_log_message(message: str) -> str:
    """Escape `\\`, LF, and CR so `message` fits on one physical log line."""
    return _ESCAPE_RE.sub(lambda m: _ESCAPES[m.group(0)], message)


def decode_log_message(message: str) -> str:
    """Invert `encode_log_message`; other backslash sequences pass through."""
    return _UNESCAPE_RE.sub(lambda m: _UNESCAPES[m.group(1)], message)


def log_lines(text: str) -> list[str]:
    """Split log text into physical lines on LF only.

    `str.splitlines` also breaks on VT, FF, U+2028 and friends, which the
    encoding passes through unchanged inside one event.
    """
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _format_line(task_ref: str, actor: str, message: str) -> bytes:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    encoded = encode_log_message(message)
    return f"{timestamp} v1 [{task_ref}] [{actor}] {encoded}\n".encode("utf-8")


def _require_regular_or_absent(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise OSError(f"refusing to write the log {path}: it is a link or not a regular file")


def _append_line(path: Path, line: bytes) -> None:
    """Append `line` with `O_APPEND`, first ending an unterminated last record.

    Existing bytes are never rewritten; a non-empty file that does not end in
    LF gets one LF before `line`, so the new event never fuses onto it.
    """
    if path.parent.is_symlink():
        raise OSError(f"refusing to write through a linked log directory: {path.parent}")
    _require_regular_or_absent(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o666)
    try:
        size = os.fstat(fd).st_size
        if size:
            os.lseek(fd, size - 1, os.SEEK_SET)  # O_APPEND still writes at the end
        if size and os.read(fd, 1) != b"\n":
            line = b"\n" + line
        if os.write(fd, line) != len(line):
            raise OSError(f"Incomplete append to {path}")
    finally:
        os.close(fd)


def _inside_without_links(root: Path, path: Path) -> bool:
    """`path` is lexically under `root` and no component below `root` is a link."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    if any(part in ("", ".", "..") for part in rel.parts):
        return False
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            return False
    return True


def ticket_dir_for_ref(cfg: Config, task_ref: str) -> Path | None:
    """The live ticket directory a ref's events belong to, or None.

    `<tasks dir>/<ref>` when its `ticket.md` is a regular file reached without
    any symlinked component below the tasks dir.
    """
    if not task_ref:
        return None
    root = tasks_dir(cfg)
    candidate = root / task_ref
    ticket = candidate / "ticket.md"
    if root.is_symlink() or not _inside_without_links(root, ticket) or not ticket.is_file():
        return None
    return candidate


def _log_target(cfg: Config, task_ref: str) -> Path:
    directory = ticket_dir_for_ref(cfg, task_ref)
    return ticket_log_path(directory) if directory is not None else session_log_path(cfg)


def append_log(cfg: Config, task_ref: str, actor: str, message: str) -> bytes:
    """Append and return one exact encoded event line.

    The line goes to the ref's live ticket `events.log`, or to this
    session's log when the ref has no ticket directory. `message` is encoded
    here (`encode_log_message`), so callers pass raw text such as multiline
    Git stderr and still produce exactly one line.
    """
    line = _format_line(task_ref, actor, message)
    _append_line(_log_target(cfg, task_ref), line)
    return line


def append_session_log(cfg: Config, task_ref: str, actor: str, message: str) -> bytes:
    """Append one event to this session's log, whatever the ref.

    For recurring sweep lines tagged `recurring/<name>`: that is also the ref
    of an open run ticket, whose own log must not receive them.
    """
    line = _format_line(task_ref, actor, message)
    _append_line(session_log_path(cfg), line)
    return line


# --- retirement -------------------------------------------------------------


def retired_bytes(dest: bytes, live: bytes) -> bytes:
    """The retired log after archiving `live` onto `dest`.

    Unchanged when `live` is empty or `dest` already ends with it (an earlier
    attempt appended but did not unlink); otherwise `dest`, one LF if it ends
    unterminated, then `live`. Retirement and the publishers' projected
    retired log both use this, so they agree byte for byte.
    """
    if not live or dest.endswith(live):
        return dest
    if dest and not dest.endswith(b"\n"):
        dest += b"\n"
    return dest + live


def ticket_log_dirs(top: Path, *, strict: bool = False) -> Iterator[Path]:
    """Directories under `top` (itself included) holding a regular `ticket.md`
    and a regular `events.log`; symlinked directories are not entered."""
    def fail(error: OSError) -> None:
        raise error

    for current, dirs, files in os.walk(top, followlinks=False, onerror=fail if strict else None):
        here = Path(current)
        dirs.sort()
        if "ticket.md" not in files or (here / "ticket.md").is_symlink() or not (here / "ticket.md").is_file():
            continue
        log = ticket_log_path(here)
        if strict:
            _require_regular_or_absent(log)
        if not log.is_symlink() and log.is_file():
            yield here


def ticket_logs_under(cfg: Config, task_dir: Path) -> list[tuple[str, Path]]:
    """`(ref, events.log)` for the ticket at `task_dir` and every nested ticket."""
    return [
        (ref_tag_for_path(cfg, directory), ticket_log_path(directory))
        for directory in ticket_log_dirs(task_dir, strict=True)
    ]


def _check_retired_destination(cfg: Config, dest: Path) -> None:
    root = cfg.repo_root
    if not _inside_without_links(root, dest):
        raise OSError(f"refusing to retire a log through a link: {dest}")
    if dest.exists() and not dest.is_file():
        raise OSError(f"refusing to retire a log into {dest}: not a regular file")


def retire_ticket_logs(cfg: Config, task_dir: Path) -> list[Path]:
    """Move every ticket log under `task_dir` to `coga/log/retired/<ref>.log`.

    One log at a time: write `retired_bytes(destination, log)` atomically, then
    unlink the log. Resumable, not transactional: a failure raises `OSError`
    with the logs already moved staying moved; a retry finishes with each
    record exactly once. Returns the destinations written.
    """
    from coga.atomicio import atomic_write_bytes

    written: list[Path] = []
    for ref, source in ticket_logs_under(cfg, task_dir):
        dest = retired_log_path(cfg, ref)
        _check_retired_destination(cfg, dest)
        live = source.read_bytes()
        existing = dest.read_bytes() if dest.is_file() else b""
        result = retired_bytes(existing, live)
        if result != existing or not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dest, result)
        source.unlink()
        written.append(dest)
    return written


# --- collation --------------------------------------------------------------


def ticket_log_files(cfg: Config) -> list[Path]:
    """Every live ticket's `events.log`, sorted; only beside a `ticket.md`."""
    root = tasks_dir(cfg)
    if not root.is_dir() or root.is_symlink():
        return []
    return sorted(ticket_log_path(d) for d in ticket_log_dirs(root))


def _regular_logs(directory: Path, pattern: str) -> list[Path]:
    if not directory.is_dir() or directory.is_symlink():
        return []
    return sorted(
        p for p in directory.glob(pattern)
        if not p.is_symlink() and p.is_file()
        and _inside_without_links(directory, p)
    )


def session_log_files(cfg: Config) -> list[Path]:
    """`coga/log/*.log`: one file per session."""
    return _regular_logs(logs_dir(cfg), "*.log")


def retired_log_files(cfg: Config) -> list[Path]:
    """`coga/log/retired/**/*.log`: logs of deleted tickets."""
    return _regular_logs(logs_dir(cfg) / "retired", "**/*.log")


def log_files(cfg: Config) -> list[Path]:
    """Every event log, in a fixed order.

    `coga/log.md`, the session logs, the retired logs, then the live ticket
    logs. Callers parse each file on its own; order across files means
    nothing about time.
    """
    shared = log_path(cfg)
    head = [shared] if shared.is_file() and not shared.is_symlink() else []
    return [*head, *session_log_files(cfg), *retired_log_files(cfg), *ticket_log_files(cfg)]


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None


@dataclass(frozen=True)
class LogEvent:
    """An original byte span. Opaque/incomplete spans never acquire an age."""

    start: int
    end: int
    raw: bytes
    timestamp: datetime | None = None
    ref: str | None = None
    actor: str | None = None
    message: str | None = None
    version: str | None = None
    complete: bool = True

    @property
    def canonical(self) -> bytes:
        # Only CRLF terminators are normalized; bare CR remains content.
        return self.raw.replace(b"\r\n", b"\n")


_EVENT_RE = re.compile(
    r"^(?P<stamp>[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}) "
    r"(?P<version>v1 )?\[(?P<ref>[^\]\r\n]*)\] "
    r"\[(?P<actor>[^\]\r\n]*)\] (?P<message>[^\r\n]*)$"
)
_TIMESTAMP_LIKE = re.compile(rb"^[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse_events(raw: bytes) -> tuple[LogEvent, ...]:
    """Split at LF, preserving bytes and legacy continuations conservatively.

    Malformed timestamp-looking headers, unknown versions, invalid UTF-8 and
    continuations after v1 are independent opaque blocks. A partial legacy
    tail makes its entire event incomplete. No retained byte is repaired.
    """
    events: list[LogEvent] = []
    offset = 0
    parts = raw.split(b"\n")
    for index, part in enumerate(parts):
        complete = index < len(parts) - 1
        if not complete and not part:
            break
        line = part + (b"\n" if complete else b"")
        try:
            text = part.removesuffix(b"\r").decode("utf-8")
            match = _EVENT_RE.fullmatch(text)
            stamp = datetime.strptime(match["stamp"], "%Y-%m-%d %H:%M") if match else None
        except (UnicodeError, ValueError):
            match, stamp = None, None
            text = None
        if match is not None:
            message = match["message"]
            version = "v1" if match["version"] else None
            events.append(LogEvent(
                offset, offset + len(line), line, stamp, match["ref"],
                match["actor"], decode_log_message(message) if version else message,
                version, complete,
            ))
        elif (events and events[-1].timestamp is not None
              and events[-1].version is None and text is not None
              and not _TIMESTAMP_LIKE.match(part)):
            prev = events[-1]
            events[-1] = replace(prev, end=offset + len(line), raw=prev.raw + line,
                                 complete=complete)
        else:
            events.append(LogEvent(offset, offset + len(line), line, complete=complete))
        offset += len(line)
    return tuple(events)


@dataclass(frozen=True)
class LogMutation:
    """Whole-event occurrences to remove from one log snapshot."""

    preimage: bytes
    removed: tuple[int, ...]

    @property
    def postimage(self) -> bytes:
        events = parse_events(self.preimage)
        indices = set(self.removed)
        if len(indices) != len(self.removed) or any(type(i) is not int or i < 0 or i >= len(events) for i in indices):
            raise ValueError("invalid audit mutation occurrences")
        return b"".join(event.raw for i, event in enumerate(events) if i not in indices)


def replace_log(cfg: Config, mutation: LogMutation) -> None:
    """Compact the planned preimage and keep appends observed since planning."""
    from coga.atomicio import atomic_write_bytes

    path = log_path(cfg)
    compacted = mutation.postimage
    current = path.read_bytes()
    if not current.startswith(mutation.preimage):
        raise OSError(f"Audit log changed before trimming: {path}")
    atomic_write_bytes(path, compacted + current[len(mutation.preimage):])


def ref_tag_for_path(cfg: Config, path: Path) -> str:
    """Derive a task ref tag from a task (or recurring-template) directory path.

    A task under `tasks/` tags with its path-qualified slug; a recurring
    template under `recurring/<name>/` tags `recurring/<name>`. Used by the few
    callers that hold a path rather than a `TaskRef` (git sync failures, the
    notification post-failure log).
    """
    resolved = path.resolve()
    for root, prefix in ((tasks_dir(cfg), ""), (recurring_dir(cfg), "recurring/")):
        try:
            rel = resolved.relative_to(root.resolve())
        except ValueError:
            continue
        return f"{prefix}{rel.as_posix()}" if str(rel) != "." else prefix.rstrip("/")
    return path.name


def _fold_last_activity(path: Path, out: dict[str, datetime], refs: set[str] | None = None) -> None:
    text = _read_text(path) if path.is_file() else None
    if text is None:
        return
    for line in log_lines(text):
        match = _LINE_RE.match(line)
        if not match:
            continue
        ref = match.group(2)
        if refs is not None and ref not in refs:
            continue
        try:
            dt = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        prev = out.get(ref)
        if prev is None or dt > prev:
            out[ref] = dt


def last_activity_map(cfg: Config) -> dict[str, datetime]:
    """Map each ref to the timestamp of its most recent event, in every log.

    Reads `log_files`: the shared log, session logs, retired logs and every
    live ticket log. The maximum timestamp per ref wins, because across files
    a later line is not a later time. Lines without a parseable timestamp are
    skipped. Idle detection (`recurring_activity`) reads this.
    """
    out: dict[str, datetime] = {}
    for path in log_files(cfg):
        _fold_last_activity(path, out)
    return out


def last_activity_for(cfg: Config, tickets: dict[str, Path]) -> dict[str, datetime]:
    """Latest event per listed ticket: `coga/log.md` once plus each one's own log.

    `tickets` maps each ref to its ticket directory. No other file is read,
    so the cost follows the listing, not the repository (`coga status`).
    """
    out: dict[str, datetime] = {}
    _fold_last_activity(log_path(cfg), out, set(tickets))
    for ref, directory in tickets.items():
        log = ticket_log_path(directory)
        if log.is_symlink():
            continue
        found: dict[str, datetime] = {}
        _fold_last_activity(log, found)
        latest = max(found.values(), default=None)
        if latest is not None and (ref not in out or latest > out[ref]):
            out[ref] = latest
    return out


def first_activity_map(cfg: Config) -> dict[str, datetime]:
    """Map each task ref to the timestamp of its earliest log line.

    The mirror of `last_activity_map`. This is the legacy creation-time
    fallback for tickets without a `created:` field: the earliest parseable
    line of any kind per ref, normally the create entry.
    `coga.service_order.creation_times` consults it only for refs that lack
    the field. The minimum timestamp is kept rather than the first line seen
    because cross-checkout publication can leave the log unsorted.
    """
    path = log_path(cfg)
    out: dict[str, datetime] = {}
    if not path.is_file():
        return out
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in log_lines(text):
        match = _LINE_RE.match(line)
        if not match:
            continue
        try:
            dt = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        ref = match.group(2)
        prev = out.get(ref)
        if prev is None or dt < prev:
            out[ref] = dt
    return out


def first_activity(cfg: Config, task_ref: str) -> datetime | None:
    """Return the timestamp of `task_ref`'s first log line, or None."""
    return first_activity_map(cfg).get(task_ref)


def iter_log_messages(cfg: Config) -> Iterator[tuple[str, str]]:
    """Yield `(task_ref, decoded message)` for every line of `coga/log.md`.

    Only the shared log: its readers (`recurring.LegacyLedger` and the
    recurring-state migration worker) look for legacy ledger lines, which
    were never written anywhere else, and staying on one file keeps
    `coga status`'s recurring footer off the collated logs. Callers own their
    own message parsing; this only splits the line's fixed envelope.
    """
    path = log_path(cfg)
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for line in log_lines(text):
        match = _ENTRY_RE.match(line)
        if match:
            yield match.group("ref"), (
                decode_log_message(match.group("message"))
                if match.group("version") else match.group("message")
            )


def _event_groups(text: str, ref: str | None) -> list[tuple[datetime | None, list[str]]]:
    """Group lines into events (a legacy continuation stays with its event).

    With `ref`, only that ref's events are kept; with None, every line is.
    """
    groups: list[tuple[datetime | None, list[str]]] = []
    keeping = ref is None
    for line in log_lines(text):
        match = _LINE_RE.match(line)
        if match:
            keeping = ref is None or match.group(2) == ref
            if keeping:
                try:
                    stamp = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M")
                except ValueError:
                    stamp = None
                groups.append((stamp, [line]))
            continue
        if not keeping:
            continue
        if groups:
            groups[-1][1].append(line)
        else:
            groups.append((None, [line]))
    return groups


def task_log_lines(cfg: Config, task_ref: str) -> list[str]:
    """Return `task_ref`'s event lines for `coga show`, oldest first.

    Reads matching legacy and session log lines and the live ticket's whole
    `events.log`. Sorts by timestamp, preserving source order on ties. An
    event without a parseable time takes the time before it in its file.
    Lines are returned as written (still encoded); a legacy untagged
    continuation line is kept with the event it follows.
    """
    sources: list[list[tuple[datetime | None, list[str]]]] = []
    shared = log_path(cfg)
    for log in [shared, *session_log_files(cfg)]:
        if log.is_file() and not log.is_symlink():
            sources.append(_event_groups(log.read_text(encoding="utf-8"), task_ref))
    directory = ticket_dir_for_ref(cfg, task_ref)
    if directory is not None:
        log = ticket_log_path(directory)
        if log.is_file() and not log.is_symlink():
            sources.append(_event_groups(log.read_text(encoding="utf-8"), None))
    keyed: list[tuple[datetime, list[str]]] = []
    for groups in sources:
        last = datetime.min
        for stamp, lines in groups:
            last = stamp or last
            keyed.append((last, lines))
    keyed.sort(key=lambda item: item[0])
    return [line for _, lines in keyed for line in lines]


__all__ = [
    "append_log",
    "append_session_log",
    "last_activity_for",
    "log_files",
    "retire_ticket_logs",
    "retired_bytes",
    "retired_log_files",
    "session_log_files",
    "ticket_dir_for_ref",
    "ticket_log_files",
    "ticket_log_dirs",
    "ticket_logs_under",
    "decode_log_message",
    "encode_log_message",
    "log_lines",
    "ref_tag_for_path",
    "first_activity_map",
    "first_activity",
    "last_activity_map",
    "iter_log_messages",
    "task_log_lines",
]
