"""Find live links to a task before a command removes it.

`coga delete` and `coga retire` on a done ticket remove a task's directory
for good, which breaks any doc that still links to
its live path. This module finds those links so each command can warn after
it deletes. It never refuses and never edits a file.

The scan runs no Git: it walks the checkout's files, pruning dot-prefixed
directories, the tasks root and the logs directory, and skipping the log,
symlinks and binary files. Untracked files outside dot-directories are read
too. A recurring period task (`recurring/<name>`) is recreated every period,
so a link to it is not broken and it is never scanned.
"""

from __future__ import annotations

import os
import posixpath
import re
import stat
from dataclasses import dataclass, replace
from pathlib import Path

from coga.config import Config, find_checkout_root
from coga.paths import log_path, logs_dir, tasks_dir
from coga.tasks import TaskRef


@dataclass(frozen=True)
class InboundHit:
    path: str
    line_no: int
    text: str


@dataclass(frozen=True)
class InboundScan:
    target: str = ""
    hits: tuple[InboundHit, ...] = ()
    skipped: str | None = None


_TOKEN = re.compile(r"[^\s()\[\]<>\"'`]+")
_REF_URL = re.compile(r"/(?:blob|tree)/(?P<rest>.+)$")
_OID = re.compile(r"[0-9a-fA-F]{7,40}")
_TRAILING = ".,:;!?*"


def find_live_references(cfg: Config, ref: TaskRef) -> InboundScan:
    """Return every line outside the tasks root that links to `ref`'s live path."""
    if ref.id_slug.startswith("recurring/"):
        return InboundScan()
    task_rel = ""
    hits: list[InboundHit] = []
    try:
        # Resolve the root only. Exclusions name directory entries, even
        # when a tasks or log path is itself a symlink.
        cfg = replace(cfg, repo_root=cfg.repo_root.resolve())
        root = find_checkout_root(cfg.repo_root) or cfg.repo_root
        tasks = tasks_dir(cfg)
        task_rel = (tasks / ref.id_slug).relative_to(root).as_posix()
        pruned = {tasks, logs_dir(cfg)}
        log = log_path(cfg)
        for dirpath, dirnames, filenames in os.walk(root, onerror=_raise):
            here = Path(dirpath)
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".") and (here / d) not in pruned
            )
            for name in sorted(filenames):
                file = here / name
                if file == log or not stat.S_ISREG(file.lstat().st_mode):
                    continue
                hits.extend(_file_hits(file, root, ref.slug, task_rel))
    except OSError as exc:
        return InboundScan(target=task_rel, skipped=str(exc))
    return InboundScan(target=task_rel, hits=tuple(hits))


def _file_hits(file: Path, root: Path, slug: str, task_rel: str) -> list[InboundHit]:
    referrer = file.relative_to(root).as_posix()
    hits: list[InboundHit] = []
    with file.open(encoding="utf-8", errors="replace") as stream:
        # Reject common binaries before trying to read a potentially huge first line.
        if b"\0" in stream.buffer.peek(8192):
            return []
        for line_no, line in enumerate(stream, 1):
            if "\0" in line:
                return []  # A later NUL invalidates earlier matches in this file.
            if slug in line and classify_line(line, referrer, task_rel):
                hits.append(InboundHit(referrer, line_no, line.strip()))
    return hits


def classify_line(line: str, referrer: str, task_rel: str) -> bool:
    """Whether `line` in the file at `referrer` links to the task at `task_rel`.

    Both paths are POSIX and relative to the checkout root.
    """
    return any(_is_live(token, referrer, task_rel) for token in _TOKEN.findall(line))


def _is_live(token: str, referrer: str, task_rel: str) -> bool:
    token = token.split("#", 1)[0].split("?", 1)[0].rstrip(_TRAILING)
    if "://" in token:
        match = _REF_URL.search(token)
        if match is None:
            return False
        rest = match.group("rest")
        for start in _occurrences(rest, task_rel):
            if start and rest[start - 1] == "/" and _ends_at_boundary(rest, start, task_rel):
                return not _OID.fullmatch(rest[: start - 1])
        return False
    bare = token.removeprefix("./").lstrip("/")
    if _under(bare, task_rel):
        return True
    if "/" not in token or token.startswith("/"):
        return False
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(referrer), token))
    return _under(resolved, task_rel)


def _under(path: str, task_rel: str) -> bool:
    return path == task_rel or path.startswith(task_rel + "/")


def _occurrences(text: str, needle: str) -> list[int]:
    return [m.start() for m in re.finditer(re.escape(needle), text)]


def _ends_at_boundary(text: str, start: int, needle: str) -> bool:
    end = start + len(needle)
    return end == len(text) or text[end] == "/"


def _raise(exc: OSError) -> None:
    raise exc


def format_warning(prefix: str, scan: InboundScan) -> str | None:
    """Render the stderr warning for `scan`, or None when there is nothing to say."""
    if scan.skipped is not None:
        return f"{prefix}: reference check skipped ({scan.skipped})"
    if not scan.hits:
        return None
    count = len(scan.hits)
    lines = [
        f"{prefix}: {count} live link{'s' if count != 1 else ''} to "
        f"{scan.target} remain{'s' if count == 1 else ''}:"
    ]
    lines += [f"  {hit.path}:{hit.line_no}: {hit.text}" for hit in scan.hits]
    lines.append(
        "Remove each that only gives provenance; repoint the rest to a commit "
        "permalink of a commit that still contains the task; see coga/tickets/discovery (Live-link warning)."
    )
    return "\n".join(lines)


__all__ = ["InboundHit", "InboundScan", "classify_line", "find_live_references", "format_warning"]
