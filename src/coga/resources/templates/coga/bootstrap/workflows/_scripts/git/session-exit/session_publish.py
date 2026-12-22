"""Publish everything a Coga session left, as one commit on the base.

The `git/session-exit` step script calls `publish_session`, which never touches
code, `HEAD` or the current branch; only `leave_branch` switches. `coga/git` ("Session publish") owns the
contract; in short:

- **Candidates** are Coga state paths that differ from `HEAD` (content, mode
  or type): changed, deleted and untracked files under `<coga root>/tasks/`
  (ignore rules honoured, every ticket's `events.log` included), and pending
  files under `<coga root>/log/`. A path equal to `HEAD` is never published,
  so a stale ticket copy on an old branch and a ticket the branch predates
  stay out.
- **Snapshot**: each candidate's blob and mode are written once; every check,
  staging step and push retry uses that snapshot.
- **The remote is the truth.** A path under a ticket directory whose
  `ticket.md` the tip lacks refuses if `HEAD` has the ticket or the tip
  holds its retired log. Local deletions do not recreate retired tickets.
  A log file (`events.log`, anything under `log/`) publishes when the tip's
  bytes are a prefix of the snapshot's. When both extend `HEAD`'s copy,
  publish the tip plus local additions still missing there, in order.
  Other candidates publish when the tip still has their publish base: the
  version the working file was derived from (`publish_base`). That is
  `HEAD`'s entry unless a carry across a branch switch or rebase, or an
  earlier publish, recorded another in this checkout for that entry.
  Otherwise they publish after a clean three-way merge using that base, if
  the merge-base commit has it too. Merge `ticket.md` frontmatter field by
  field and refuse ambiguous keys. A merge is written back to the working
  file after the push (`write_back`). Any refusal names every path before
  anything is pushed; on a feature branch it says how to return to the base.
- **Commit**: only candidate entries are written into a temporary index read
  from the fetched tip; tip-only files survive. A non-fast-forward rejection
  is rebuilt from a fresh fetch, at most three attempts in all. Every path
  the tip then holds as the snapshot has it is recorded as its new base.
- **Catch-up**: the local base follows the published commit without
  rewriting any working file. On the base the candidates' target entries are
  staged and `merge --ff-only` runs; elsewhere `update-ref` moves the base.
  A catch-up failure is a warning.
- **Switch hint**: on another branch the published paths still differ from
  `HEAD`, which blocks `git switch <base>`; a note names the command that
  discards them.
- **Leave** (`leave_branch`, `coga sync` only): after a publish, drop every
  blocking file the local base already holds byte for byte and switch to the
  base; refuse, naming the paths, when anything else is in the way.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Iterator

from coga.atomicio import atomic_write_bytes
from coga.logfile import log_write_lock, parse_events
from coga.oscompat import lock_fd, unlock_fd
from coga.paths import TICKET_LOG_NAME, script_library
from coga.recurring_checkout import (
    RecurringCheckoutError,
    _expected_base,
    fetch_base,
    inside_work_tree,
)
from coga.ticket import Ticket, TicketError

sys.path.insert(0, str(script_library("git/_lib")))
import publish_base  # noqa: E402

PUSH_ATTEMPTS = 3
LOCK_TIMEOUT_SECONDS = 60.0
LOCK_NAME = "coga-session-publish.lock"
COMMIT_MESSAGE = "coga: session state"
TICKET_FILE_NAME = "ticket.md"

Entry = tuple[str, str] | None
"""A tree entry `(mode, oid)`, or None when the path is absent."""


class SessionPublishError(Exception):
    """The session state could not be published; the message says why."""


class PublishRefused(SessionPublishError):
    """The remote changed a path this checkout also changed."""


@dataclass
class PublishResult:
    """What one `publish_session` call did, for the script's report."""

    commit: str | None = None
    published: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    merged: list[str] = field(default_factory=list)
    """Published paths whose working file now holds a merge with the tip."""


# --- Git ---------------------------------------------------------------------


def _git(top: Path, *args: str, env: dict[str, str] | None = None,
         input: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=top, capture_output=True, check=False,
                          env=env, input=input)


def _out(top: Path, *args: str, env: dict[str, str] | None = None,
         input: bytes | None = None) -> str:
    completed = _git(top, *args, env=env, input=input)
    if completed.returncode != 0:
        raise SessionPublishError(
            f"`git {' '.join(args)}` failed: "
            f"{os.fsdecode(completed.stderr or completed.stdout).strip()}"
        )
    return os.fsdecode(completed.stdout).strip()


def _ref_tip(top: Path, ref: str) -> str | None:
    completed = _git(top, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return os.fsdecode(completed.stdout).strip() or None


def _is_ancestor(top: Path, a: str, b: str) -> bool:
    return _git(top, "merge-base", "--is-ancestor", a, b).returncode == 0


def _z(text: str) -> list[str]:
    return [p for p in text.split("\0") if p]


def _join(prefix: str, name: str) -> str:
    return f"{prefix}/{name}" if prefix else name


def git_top(cwd: Path) -> Path | None:
    """The work tree's top directory, or None outside a Git work tree."""
    try:
        if not inside_work_tree(cwd):
            return None
    except RecurringCheckoutError as exc:
        raise SessionPublishError(str(exc)) from exc
    return Path(_out(cwd, "rev-parse", "--show-toplevel")).resolve()


# --- candidates ----------------------------------------------------------------


@dataclass(frozen=True)
class StatePaths:
    """Work-tree-relative POSIX roots of the Coga state."""

    top: Path
    tasks_rel: str
    logs_rel: str

    @classmethod
    def for_root(cls, top: Path, coga_root: Path) -> "StatePaths":
        try:
            rel = coga_root.resolve().relative_to(top).as_posix()
        except ValueError as exc:
            raise SessionPublishError(
                f"the Coga root {coga_root} is outside the Git work tree {top}"
            ) from exc
        rel = "" if rel == "." else rel
        return cls(top=top, tasks_rel=_join(rel, "tasks"), logs_rel=_join(rel, "log"))

    def is_ticket(self, rel: str) -> bool:
        return rel.startswith(f"{self.tasks_rel}/") and rel.rpartition("/")[2] == TICKET_FILE_NAME

    def is_log(self, rel: str) -> bool:
        return rel.startswith(f"{self.logs_rel}/") or (
            rel.startswith(f"{self.tasks_rel}/") and rel.rpartition("/")[2] == TICKET_LOG_NAME
        )


def head_exists(top: Path) -> bool:
    return _ref_tip(top, "HEAD") is not None


def state_candidates(paths: StatePaths) -> list[str]:
    """Coga state paths that differ from `HEAD`: a local listing only."""
    top = paths.top
    tasks = f":(top,literal){paths.tasks_rel}"
    logs = f":(top,literal){paths.logs_rel}"
    found: set[str] = set()
    if head_exists(top):
        found.update(_z(_out(top, "diff", "--name-only", "--no-renames", "-z",
                             "HEAD", "--", tasks, logs)))
    else:
        found.update(_z(_out(top, "ls-files", "--cached", "-z", "--", tasks, logs)))
    found.update(_z(_out(top, "ls-files", "--others", "--exclude-standard",
                         "--full-name", "-z", "--", tasks)))
    ignored = _z(_out(top, "ls-files", "--others", "--ignored", "--exclude-standard",
                      "--full-name", "-z", "--", tasks))
    found.update(p for p in ignored if p.rpartition("/")[2] == TICKET_LOG_NAME)
    # Every untracked file under log/, ignored or not (`pending_log_paths`).
    found.update(_z(_out(top, "ls-files", "--others", "--full-name", "-z", "--", logs)))
    return sorted(found)


# --- entries -------------------------------------------------------------------


def _tree_entries(top: Path, rev: str | None, paths: StatePaths) -> dict[str, tuple[str, str]]:
    if rev is None:
        return {}
    listed = _out(top, "ls-tree", "-r", "-z", "--full-tree", rev, "--",
                  paths.tasks_rel, paths.logs_rel)
    entries: dict[str, tuple[str, str]] = {}
    for record in _z(listed):
        meta, _, rel = record.partition("\t")
        mode, _, oid = meta.split()
        entries[rel] = (mode, oid)
    return entries


def _trusts_exec_bit(top: Path) -> bool:
    """Whether Git honours the working-tree executable bit (`core.filemode`).

    Windows has no POSIX executable bit; elsewhere `core.filemode=false`
    (for example on CIFS mounts) tells Git to ignore it.
    """
    if os.name == "nt":
        return False
    completed = _git(top, "config", "--type=bool", "--get", "core.filemode")
    return os.fsdecode(completed.stdout).strip() != "false"


def snapshot(
    paths: StatePaths, candidates: list[str], head: dict[str, tuple[str, str]],
    bases: dict[str, Entry],
) -> dict[str, Entry]:
    """Each candidate's working entry, written to the object store once."""
    top = paths.top
    trust_exec_bit = _trusts_exec_bit(top)
    entries: dict[str, Entry] = {}
    for rel in candidates:
        path = top / rel
        if rel in (paths.tasks_rel, paths.logs_rel):
            raise SessionPublishError(f"expected a state directory at {rel}")
        # Git lists former children as deletions when a directory becomes a
        # file or link. Never read through a working-tree parent link.
        if any((top / parent).is_symlink() for parent in Path(rel).parents):
            entries[rel] = None
            continue
        try:
            mode = path.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            entries[rel] = None
            continue
        if stat.S_ISDIR(mode):
            if rel.endswith("/") or head.get(rel, ("", ""))[0] == "160000":
                raise SessionPublishError(f"cannot publish a nested repository at {rel}")
            entries[rel] = None  # its children have their own entries
        elif stat.S_ISLNK(mode):
            target = os.fsencode(os.readlink(path))
            oid = _out(top, "hash-object", "-w", "--stdin", input=target)
            entries[rel] = ("120000", oid)
        elif stat.S_ISREG(mode):
            oid = _out(top, "hash-object", "-w", f"--path={rel}", "--", rel)
            if trust_exec_bit:
                file_mode = "100755" if mode & stat.S_IXUSR else "100644"
            else:
                # Git ignores the working-tree executable bit. Preserve its mode.
                previous_mode = (bases.get(rel) or ("100644", ""))[0]
                file_mode = "100755" if previous_mode == "100755" else "100644"
            entries[rel] = (file_mode, oid)
        else:
            raise SessionPublishError(f"cannot publish {rel}: it is not a regular file")
    return entries


def _blob(top: Path, oid: str) -> bytes:
    completed = _git(top, "cat-file", "blob", oid)
    if completed.returncode != 0:
        raise SessionPublishError(f"cannot read blob {oid}: {os.fsdecode(completed.stderr).strip()}")
    return completed.stdout


@dataclass(frozen=True)
class Refusal:
    """A candidate that cannot be published, and why."""

    rel: str
    reason: str
    theirs: Entry = None
    """The tip's entry: what taking the base's version restores."""

    def __str__(self) -> str:
        return f"{self.rel} ({self.reason})"


@dataclass
class Reconciled:
    """What `reconcile` makes of the pending entries against one fetched tip."""

    changes: dict[str, Entry] = field(default_factory=dict)
    merged: dict[str, Entry] = field(default_factory=dict)
    """Paths whose published entry is a merge, not the snapshot."""
    refused: list[Refusal] = field(default_factory=list)


_FIELD = re.compile(rb"[A-Za-z_][A-Za-z0-9_-]*:(?=[ \t]|\r?\n|$)")
_REGULAR = ("100644", "100755")


def _merge_text(top: Path, base: bytes, ours: bytes, theirs: bytes) -> bytes | None:
    """`git merge-file` of three blobs; None on any conflict, binary included."""
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            (Path(tmp) / name).write_bytes(data)
            names.append(str(Path(tmp) / name))
        merged = _git(top, "merge-file", "-p", "--quiet", *names)
    return merged.stdout if merged.returncode == 0 else None


def _front_fields(data: bytes) -> tuple[list[tuple[bytes, bytes]], bytes] | None:
    """A ticket's top-level frontmatter fields, in order, and its body.

    Each field is its key line plus every following line that does not
    start another key (list items, indented values). None when the file has
    no frontmatter block, a line before the first key, or a repeated key.
    """
    if not data.startswith(b"---\n"):
        return None
    end = data.find(b"\n---\n", 3)
    if end < 0:
        return None
    fields: list[tuple[bytes, bytes]] = []
    for line in data[4:end + 1].splitlines(keepends=True):
        key = _FIELD.match(line)
        if key:
            name = key.group()[:-1]
            if any(name == seen for seen, _ in fields):
                return None
            fields.append((name, line))
        elif fields:
            fields[-1] = (fields[-1][0], fields[-1][1] + line)
        else:
            return None
    # Refuse when the raw slices don't match the keys Coga actually reads
    # (for example, a quoted top-level key among unquoted keys).
    try:
        parsed = Ticket.parse(data.decode("utf-8")).frontmatter
    except (TicketError, UnicodeDecodeError):
        return None
    if list(parsed) != [name.decode("ascii") for name, _ in fields]:
        return None
    return fields, data[end + 5:]


def _merge_ticket(top: Path, base: bytes, ours: bytes, theirs: bytes) -> bytes | None:
    """Merge `ticket.md` frontmatter field by field and its body as text.

    A field merges when at most one side changed it, or both made the same
    change. Refuse ambiguous fields. A whole-file text merge could silently
    introduce duplicate keys at different positions.
    """
    split = [_front_fields(data) for data in (base, ours, theirs)]
    if any(part is None for part in split):
        return None
    (b_fields, b_body), (o_fields, o_body), (t_fields, t_body) = split  # type: ignore[misc]
    b, o, t = dict(b_fields), dict(o_fields), dict(t_fields)
    chosen: dict[bytes, bytes | None] = {}
    for key in {*b, *o, *t}:
        mine, theirs_, was = o.get(key), t.get(key), b.get(key)
        if mine == theirs_ or theirs_ == was:
            chosen[key] = mine
        elif mine == was:
            chosen[key] = theirs_
        else:
            return None
    order = [key for key, _ in o_fields if chosen[key] is not None]
    for index, (key, _) in enumerate(t_fields):
        if key in order or chosen[key] is None:
            continue
        before = [k for k, _ in t_fields[:index] if k in order]
        order.insert(order.index(before[-1]) + 1 if before else 0, key)
    body = _merge_text(top, b_body, o_body, t_body)
    if body is None:
        return None
    merged = b"---\n" + b"".join(chosen[key] or b"" for key in order) + b"---\n" + body
    return merged if _front_fields(merged) is not None else None


def _merge_log(base: bytes, ours: bytes, theirs: bytes) -> bytes | None:
    """Append local additions missing from the tip, matching each event once.

    The same event text can occur several times within one timestamp.
    Count only additions so the shared history cannot absorb a new event.
    An event is a whole `parse_events` span: a legacy multiline event matches
    or is added with its continuation lines. Refuse when the merged bytes
    would not parse back to the same events.
    """
    if not (ours.startswith(base) and theirs.startswith(base)):
        return None
    if theirs and not theirs.endswith(b"\n"):
        return None
    added = []
    for data in (theirs, ours):
        events = parse_events(data)
        if any(event.start < len(base) < event.end for event in events):
            return None  # the addition continues an event the base already has
        added.append([event.raw for event in events if event.start >= len(base)])
    remote = Counter(added[0])
    missing = []
    for raw in added[1]:
        if remote[raw]:
            remote[raw] -= 1
        else:
            missing.append(raw)
    merged = theirs + b"".join(missing)
    expected = [event.raw for event in parse_events(theirs)] + missing
    return merged if [event.raw for event in parse_events(merged)] == expected else None


def _retired_ticket(paths: StatePaths, rel: str, bases: dict[str, Entry],
                    tip: dict[str, tuple[str, str]]) -> str | None:
    """The ticket directory holding `rel` when the tip has removed it.

    A retired log can be the only evidence on a branch cut before creation.
    A live ticket at the tip takes precedence over an earlier retirement.
    """
    if not rel.startswith(f"{paths.tasks_rel}/"):
        return None
    for parent in PurePosixPath(rel).parents:
        directory = parent.as_posix()
        if directory == paths.tasks_rel or not directory.startswith(f"{paths.tasks_rel}/"):
            return None
        ticket = f"{directory}/{TICKET_FILE_NAME}"
        if ticket in tip:
            return None
        ref = directory.removeprefix(f"{paths.tasks_rel}/")
        if bases.get(ticket) is not None or f"{paths.logs_rel}/retired/{ref}.log" in tip:
            return directory
    return None


def reconcile(
    paths: StatePaths, work: dict[str, Entry], bases: dict[str, Entry],
    tip: dict[str, tuple[str, str]], mergeable: dict[str, Entry],
) -> Reconciled:
    """Decide each pending entry against the tip: publish, merge or refuse.

    `bases` holds each path's publish base (`publish_base`), and `HEAD`'s
    entry for every path that is not a candidate. `mergeable` holds the
    merge-base commit's entries: a three-way merge of a non-log path is
    sound only when its base is also that commit's version, so the tip
    descends from it.
    """
    top = paths.top
    out = Reconciled()
    for rel, mine in sorted(work.items()):
        theirs = tip.get(rel)
        was = bases.get(rel)
        if mine == theirs:
            out.changes[rel] = mine
            continue
        retired = _retired_ticket(paths, rel, bases, tip) if mine is not None else None
        if retired is not None:
            ref = retired.removeprefix(f"{paths.tasks_rel}/")
            log = f"{paths.logs_rel}/retired/{ref}.log"
            where = f"its log is at {log}" if log in tip else "it is gone"
            out.refused.append(Refusal(
                rel, f"ticket {ref} was retired on the remote and {where}; "
                f"the local change can be discarded: `rm -f -- {shlex.quote(rel)}`"))
            continue
        if mine is not None and paths.is_log(rel):
            if theirs is None:
                out.changes[rel] = mine
                continue
            ours_bytes, theirs_bytes = _blob(top, mine[1]), _blob(top, theirs[1])
            if ours_bytes.startswith(theirs_bytes):
                out.changes[rel] = mine
                continue
            if any(entry and entry[0] not in _REGULAR for entry in (was, mine, theirs)):
                out.refused.append(Refusal(rel, "cannot merge a non-regular log", theirs))
                continue
            merged = _merge_log(_blob(top, was[1]) if was else b"", ours_bytes, theirs_bytes)
            if merged is None:
                out.refused.append(Refusal(
                    rel, "the remote log has lines this checkout lacks, and this "
                    "checkout's copy drops or rewrites one, or their events cannot be "
                    "matched whole", theirs))
                continue
            out.changes[rel] = out.merged[rel] = (mine[0], _out(
                top, "hash-object", "-w", "--stdin", input=merged))
            continue
        if theirs == was:
            out.changes[rel] = mine
            continue
        merged_entry = _merge_entry(paths, rel, was, mine, theirs, mergeable)
        if merged_entry is None:
            out.refused.append(Refusal(
                rel, "changed on the remote since this checkout took it, and the "
                "changes do not merge", theirs))
            continue
        out.changes[rel] = out.merged[rel] = merged_entry
    return out


def _merge_entry(paths: StatePaths, rel: str, was: Entry, mine: Entry, theirs: Entry,
                 mergeable: dict[str, Entry]) -> Entry:
    """The three-way merge of a changed regular file, or None."""
    if was is None or mine is None or theirs is None or mergeable.get(rel) != was:
        return None
    if not all(entry[0] in _REGULAR for entry in (was, mine, theirs)):
        return None
    if mine[0] == was[0] or mine[0] == theirs[0]:
        mode = theirs[0]
    elif theirs[0] == was[0]:
        mode = mine[0]
    else:
        return None
    top = paths.top
    blobs = (_blob(top, was[1]), _blob(top, mine[1]), _blob(top, theirs[1]))
    merge = _merge_ticket if paths.is_ticket(rel) else _merge_text
    merged = merge(top, *blobs)
    if merged is None:
        return None
    return mode, _out(top, "hash-object", "-w", "--stdin", input=merged)


# --- lock --------------------------------------------------------------------


@contextmanager
def publish_lock(top: Path, timeout: float = LOCK_TIMEOUT_SECONDS) -> Iterator[None]:
    """Serialize session publishers sharing one Git common dir."""
    common = Path(_out(top, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = top / common
    lock_path = common / LOCK_NAME
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                lock_fd(fd, blocking=False)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise SessionPublishError(
                        f"another session publish has held {lock_path} for {int(timeout)}s"
                    ) from exc
                time.sleep(0.1)
        try:
            yield
        finally:
            unlock_fd(fd)
    finally:
        os.close(fd)


# --- commit and push --------------------------------------------------------------


def _index_info(entries: dict[str, Entry], null_oid: str) -> bytes:
    """`update-index -z --index-info` input: set each entry, or remove it."""
    records = [
        f"0 {null_oid}\t{rel}" if entry is None else f"{entry[0]} {entry[1]}\t{rel}"
        for rel, entry in sorted(entries.items(), key=lambda item: item[1] is not None)
    ]
    return os.fsencode("".join(f"{record}\0" for record in records))


def _build_tree(paths: StatePaths, tip: str, changes: dict[str, Entry]) -> str:
    top = paths.top
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        _out(top, "read-tree", tip, env=env)
        _out(top, "update-index", "-z", "--index-info", env=env,
             input=_index_info(changes, "0" * len(tip)))
        return _out(top, "write-tree", env=env)


def _push(top: Path, remote: str, base: str, commit: str) -> bool:
    """Push `commit` to the base; False when the base moved under the push.

    That is a non-fast-forward rejection, or the server losing a race for the
    ref lock to a concurrent push (`failed to update ref`). Every other
    rejection, a server hook included, raises.
    """
    completed = _git(top, "push", "--porcelain", remote, f"{commit}:refs/heads/{base}")
    if completed.returncode == 0:
        return True
    text = os.fsdecode(completed.stdout + completed.stderr)
    for line in text.splitlines():
        if not line.startswith("!"):
            continue
        if "[rejected]" in line and ("non-fast-forward" in line or "fetch first" in line):
            return False
        if "[remote rejected]" in line and "failed to update ref" in line:
            return False
    raise SessionPublishError(f"`git push {remote} {commit[:12]}:{base}` failed: {text.strip()}")


# --- catch-up ------------------------------------------------------------------


def _checked_out_elsewhere(top: Path, branch: str) -> bool:
    listing = _out(top, "worktree", "list", "--porcelain")
    current = None
    for line in listing.splitlines():
        if line.startswith("worktree "):
            current = Path(line.removeprefix("worktree ")).resolve()
        elif line == f"branch refs/heads/{branch}" and current != top:
            return True
    return False


def catch_up_base(
    paths: StatePaths, base: str, commit: str, candidates: list[str],
) -> str | None:
    """Move the local base to `commit` without rewriting working files.

    Returns a warning, or None when the base caught up or had nothing to do.
    """
    top = paths.top
    local = _ref_tip(top, f"refs/heads/{base}")
    if local is None or local == commit:
        return None
    if not _is_ancestor(top, local, commit):
        return f"local `{base}` is not an ancestor of the published commit; left as is"
    branch = _out(top, "branch", "--show-current")
    if branch != base:
        if _checked_out_elsewhere(top, base):
            return f"`{base}` is checked out in another worktree; left as is"
        _out(top, "update-ref", f"refs/heads/{base}", commit, local)
        return None
    staged = _z(_out(top, "diff", "--cached", "--no-renames", "--name-only", "-z", "HEAD"))
    if any(p == rel or p.startswith(rel + "/") or rel.startswith(p + "/")
           for p in staged for rel in candidates):
        return (f"a published path has a staged change; `{base}` was not fast-forwarded "
                "(run `git merge --ff-only` after unstaging it)")
    target = _tree_entries(top, commit, paths)
    if candidates:
        _out(top, "update-index", "-z", "--index-info",
             input=_index_info({rel: target.get(rel) for rel in candidates}, "0" * len(commit)))
    merged = _git(top, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore",
                  "--quiet", commit)
    if merged.returncode != 0:
        if candidates:
            _out(top, "reset", "-q", "--", *[f":(top,literal){p}" for p in candidates])
        reason = os.fsdecode(merged.stderr or merged.stdout).strip()
        return f"could not fast-forward `{base}`: {reason}"
    return None


# --- the whole publish ------------------------------------------------------------


def _remote_for(top: Path) -> str | None:
    branch = _out(top, "branch", "--show-current")
    if branch:
        upstream = _out(top, "for-each-ref", "--format=%(upstream:remotename)",
                        f"refs/heads/{branch}")
        if upstream:
            return upstream
    return "origin" if "origin" in _out(top, "remote").split() else None


def _unpushed_hint(top: Path, remote: str, base: str, tip: str) -> str:
    """On the base, name its local commits the remote lacks: they, not a
    remote edit, make `HEAD` differ from the tip, and this never pushes them."""
    if _out(top, "branch", "--show-current") != base:
        return ""
    unpushed = _out(top, "log", "--format=%h %s", f"{tip}..HEAD").splitlines()
    if not unpushed:
        return ""
    return (f"Local `{base}` has {len(unpushed)} commit(s) not on `{remote}/{base}`, "
            f"and the session publish never pushes commits: {'; '.join(unpushed)}. "
            f"Push them or rebase them onto `{remote}/{base}` first. ")


def _take_theirs(remote: str, base: str, refusal: Refusal) -> str:
    """The command that replaces a refused path with the base's version."""
    path = shlex.quote(refusal.rel)
    if refusal.theirs is None:
        return f"rm -f -- {path}"
    source = shlex.quote(f"{remote}/{base}")
    return f"git --literal-pathspecs restore --source={source} --worktree -- {path}"


def _refusal_message(top: Path, remote: str, base: str, tip: str,
                     refused: list[Refusal]) -> str:
    text = f"nothing was pushed: {'; '.join(map(str, refused))}. "
    branch = _out(top, "branch", "--show-current")
    if branch and branch != base and _is_ancestor(top, "HEAD", tip):
        steps = " && ".join(dict.fromkeys(_take_theirs(remote, base, r) for r in refused))
        return text + (
            f"`{branch}` is merged or stale: `{remote}/{base}` already has all its "
            "commits. From the repository root, save any local copy of these paths "
            f"you want to keep outside the repository, then run `{steps}` and "
            f"`coga sync`, which publishes the rest and switches to `{base}`. "
            f"Reapply what you saved there and run `coga sync` again")
    if branch and branch != base:
        return text + (
            f"Save a copy of your local changes on `{branch}` before switching. "
            "Move aside untracked files in the way and restore only the tracked files "
            f"you saved. Run `git switch {base} && git merge --ff-only {remote}/{base}`, "
            "reconcile your changes with the updated files, then run `coga sync`")
    return text + (
        _unpushed_hint(top, remote, base, tip)
        + f"Bring `{remote}/{base}`'s version in, reapply the change on "
        "the base, then run `coga sync`")


def _push_pending(
    paths: StatePaths, remote: str, base: str, tracking: str,
    bases: dict[str, Entry], pending: dict[str, Entry], result: PublishResult,
) -> tuple[str, dict[str, Entry], dict[str, Entry]]:
    """Return the published revision, its entries and the merged entries.

    Every fetched tip is reconciled afresh from the same snapshot.
    """
    top = paths.top
    for _ in range(PUSH_ATTEMPTS):
        try:
            fetch_base(base, remote, top)
        except RecurringCheckoutError as exc:
            raise SessionPublishError(str(exc)) from exc
        tip = _out(top, "rev-parse", "--verify", tracking)
        known = _tree_entries(top, tip, paths)
        changes = {rel: entry for rel, entry in pending.items()
                   if entry != known.get(rel)}
        if not changes:
            return tip, known, {}
        merge_base = _out(top, "merge-base", "HEAD", tip)
        decided = reconcile(paths, changes, bases, known,
                            _tree_entries(top, merge_base, paths))
        refused = decided.refused
        changes = {rel: entry for rel, entry in decided.changes.items()
                   if entry != known.get(rel)}
        tree = _build_tree(paths, tip, changes) if changes else _out(
            top, "rev-parse", f"{tip}^{{tree}}")
        # Git's index resolves file/directory collisions by silently
        # removing the other entries. Check the entire proposed tree,
        # including parents outside the state roots, before pushing.
        changed = _z(_out(top, "diff-tree", "-r", "--no-renames", "--name-only",
                          "-z", tip, tree))
        # Recovery must move aside the local obstruction, not restore a
        # remote file through a conflicting local file or directory.
        for displaced in changed:
            if displaced in changes:
                continue
            blockers = [rel for rel in changes if rel.startswith(displaced + "/")
                        or displaced.startswith(rel + "/")]
            if not blockers:
                raise PublishRefused(f"nothing was pushed: unexpected change to {displaced}")
            refused.extend(Refusal(rel, f"file/directory change displaces {displaced}")
                           for rel in blockers)
        if refused:
            raise PublishRefused(_refusal_message(top, remote, base, tip, refused))
        if not changes:  # every merge came out as the tip's version
            return tip, known, decided.merged
        commit = _out(top, "commit-tree", tree, "-p", tip, "-m", COMMIT_MESSAGE)
        if _push(top, remote, base, commit):
            result.commit = commit
            result.published = sorted(changes)
            return commit, {**known, **changes}, decided.merged
    raise SessionPublishError(
        f"`{remote}/{base}` kept moving: the push was rejected as non-fast-forward "
        f"{PUSH_ATTEMPTS} times"
    )


def write_back(paths: StatePaths, snap: dict[str, Entry],
               merged: dict[str, Entry]) -> tuple[dict[str, Entry], list[str]]:
    """Put each published merge into its working file; return those written.

    A file is rewritten only while it still holds its snapshot. A log that
    grew since keeps its new tail after the merged bytes. Anything else
    that changed is left alone, with a warning. A log is read and replaced
    under `log_write_lock`, so no concurrent append falls in between.
    """
    top = paths.top
    written: dict[str, Entry] = {}
    warnings: list[str] = []
    for rel, entry in sorted(merged.items()):
        before, path = snap[rel], top / rel
        assert entry is not None and before is not None  # merges are of files
        try:
            data = _blob(top, entry[1])
            old = _blob(top, before[1])
            if any((top / parent).is_symlink() for parent in Path(rel).parents):
                raise OSError("a parent directory is now a symlink")
            with log_write_lock() if paths.is_log(rel) else nullcontext():
                current = path.read_bytes() if not path.is_symlink() and path.is_file() else None
                if current is not None and paths.is_log(rel) and current.startswith(old):
                    data += current[len(old):]
                elif current is None or _out(top, "hash-object", f"--path={rel}", "--stdin",
                                             input=current) != before[1]:
                    warnings.append(f"{rel} changed during the publish; the remote has the merge, "
                                    "the working file keeps its own bytes")
                    continue
                atomic_write_bytes(path, data)
                if entry[0] != before[0]:  # the merge took the remote's executable bit
                    bits = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
                    mode = path.stat().st_mode
                    path.chmod(mode | bits if entry[0] == "100755" else mode & ~bits)
        except (OSError, SessionPublishError) as exc:
            warnings.append(f"the remote has the merge, but local write-back failed for {rel}: {exc}")
            continue
        written[rel] = entry
    return written, warnings


def publish_session(coga_root: Path, *, leaving: bool = False) -> PublishResult:
    """Publish every unpublished Coga state path; see the module docstring.

    `leaving` drops the switch hint: `leave_branch` runs next.
    """
    result = PublishResult()
    top = git_top(coga_root)
    if top is None:
        return result  # not a Git work tree: nothing to detect, nothing to say
    paths = StatePaths.for_root(top, coga_root)
    candidates = state_candidates(paths)
    if not candidates:
        return result
    if not head_exists(top):
        result.notes.append(
            f"{len(candidates)} Coga state path(s) unpublished: the branch has no commit yet")
        return result
    remote = _remote_for(top)
    if remote is None:
        result.notes.append(
            f"{len(candidates)} Coga state path(s) unpublished: no remote to publish to")
        return result
    with publish_lock(top):
        head_oid = _out(top, "rev-parse", "HEAD")
        head = _tree_entries(top, head_oid, paths)
        bases = {**head, **publish_base.bases(top, candidates, head)}
        work = {rel: entry for rel, entry in snapshot(paths, candidates, head, bases).items()
                if entry != head.get(rel)}
        if not work:
            return result
        try:
            base = _expected_base(remote, top)
        except RecurringCheckoutError as exc:
            raise SessionPublishError(str(exc)) from exc
        tracking = f"refs/remotes/{remote}/{base}"
        tip = _ref_tip(top, tracking)
        known = _tree_entries(top, tip, paths)
        pending = {rel: entry for rel, entry in work.items()
                   if tip is None or entry != known.get(rel)}

        # Keep this subset fixed across fetches. Already-published work on
        # a feature branch must not undo a newer upstream edit or deletion.
        if pending:
            tip, known, merged = _push_pending(paths, remote, base, tracking, bases,
                                               pending, result)
            written, warnings = write_back(paths, work, merged)
            work.update(written)
            result.merged = sorted(written)
            result.warnings.extend(warnings)
        assert tip is not None
        # Stage only paths for which the target still holds our snapshot.
        # Other upstream changes pass through Git's ordinary merge checks.
        published = [rel for rel, entry in work.items()
                     if entry == known.get(rel)]
        try:
            if result.commit:
                _out(top, "update-ref", tracking, tip)
            warning = catch_up_base(paths, base, tip, published)
            if warning:
                result.warnings.append(warning)
        except (SessionPublishError, OSError) as exc:
            result.warnings.append(f"state is on `{remote}/{base}`, local catch-up failed: {exc}")
        # The working files now extend what the tip holds. Record that after
        # catch-up, which can move `HEAD`.
        new_bases = {rel: work[rel] for rel in published if not paths.is_log(rel)}
        if new_bases:
            try:
                publish_base.record(top, new_bases, _tree_entries(top, "HEAD", paths))
            except (publish_base.PublishBaseError, SessionPublishError, OSError) as exc:
                result.warnings.append(f"could not record the published state's base: {exc}")
        branch = _out(top, "branch", "--show-current")
        if not leaving and published and branch and branch != base:
            result.notes.append(switch_hint(branch, base, published, head))
    return result


def switch_hint(branch: str, base: str, published: list[str],
                head: dict[str, tuple[str, str]]) -> str:
    """How to leave `branch` for `base` when published paths still show as changed.

    They match the base, but Git refuses to switch over them.
    """
    tracked = sorted(rel for rel in published if rel in head)
    untracked = sorted(rel for rel in published if rel not in head)
    steps = []
    if tracked:
        steps.append(f"git restore -- {' '.join(tracked)}")
    if untracked:
        steps.append(f"git clean -fx -- {' '.join(untracked)}")
    steps.append(f"git switch {base}")
    return (f"`{branch}` still shows {len(published)} published path(s) as changed; "
            f"`{base}` has the same bytes. To switch by hand, from the repository "
            f"root: {' && '.join(steps)} (megalaunch does this itself)")


class LeaveRefused(SessionPublishError):
    """`coga sync` published the state but could not leave the feature branch."""


def _working_oid(top: Path, rel: str) -> str | None:
    if not os.path.lexists(top / rel):
        return None
    return _out(top, "hash-object", f"--path={rel}", "--", rel)


def _base_oid(top: Path, base: str, rel: str) -> str | None:
    completed = _git(top, "rev-parse", "--verify", "--quiet", f"refs/heads/{base}:{rel}")
    return os.fsdecode(completed.stdout).strip() or None


def leave_branch(coga_root: Path) -> str | None:
    """Switch a feature branch to the base after a publish; return a note.

    Every path that blocks the switch is dropped only when the local base
    holds the same bytes: published Coga state, and any other file already
    committed to the base. Staged changes, or a change the base lacks,
    refuse with every path named and nothing touched. Untracked files the
    base does not have stay and travel with the switch. On the base, on a
    detached `HEAD`, or without a remote, this does nothing.
    """
    top = git_top(coga_root)
    if top is None or not head_exists(top):
        return None
    branch = _out(top, "branch", "--show-current")
    remote = _remote_for(top)
    if not branch or remote is None:
        return None
    try:
        base = _expected_base(remote, top)
    except RecurringCheckoutError as exc:
        raise LeaveRefused(str(exc)) from exc
    if branch == base:
        return None
    if _ref_tip(top, f"refs/heads/{base}") is None:
        raise LeaveRefused(f"`{base}` has no local branch; switch to it by hand")
    staged = _z(_out(top, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD"))
    if staged:
        raise LeaveRefused(f"staged changes on `{branch}`: {', '.join(staged)}; "
                           f"commit or unstage them, then run `coga sync` again")
    paths = StatePaths.for_root(top, coga_root)
    tracked = set(_z(_out(top, "diff", "--name-only", "--no-renames", "-z", "HEAD")))
    untracked = set(state_candidates(paths)) - tracked
    untracked |= {rel for rel in _z(_out(top, "ls-files", "--others", "--exclude-standard",
                                         "--full-name", "-z"))
                  if _base_oid(top, base, rel) is not None}
    differ = sorted(rel for rel in tracked | untracked
                    if _working_oid(top, rel) != _base_oid(top, base, rel))
    if differ:
        raise LeaveRefused(f"`{base}` lacks these changes on `{branch}`: "
                           f"{', '.join(differ)}; commit or stash them, then run "
                           f"`coga sync` again")
    # The base holds every one of these files as they are: dropping the
    # working copies loses nothing.
    if tracked:
        _out(top, "restore", "--source=HEAD", "--worktree", "--",
             *(f":(top,literal){rel}" for rel in sorted(tracked)))
    for rel in sorted(untracked):
        (top / rel).unlink()
    _out(top, "switch", "--no-overwrite-ignore", base)
    return f"switched from `{branch}` to `{base}`; `coga launch` returns to the ticket branch"


__all__ = [
    "PublishRefused",
    "PublishResult",
    "SessionPublishError",
    "StatePaths",
    "LeaveRefused",
    "catch_up_base",
    "reconcile",
    "leave_branch",
    "write_back",
    "publish_lock",
    "publish_session",
    "snapshot",
    "state_candidates",
    "switch_hint",
]
