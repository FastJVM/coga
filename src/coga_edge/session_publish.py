"""Publish everything a Coga session left, as one commit on the base.

The `git/session-exit` step script calls `publish_session`. It never touches
code, `HEAD` or the current branch. `coga/git` ("Session publish") owns the
contract; in short:

- **Candidates** are Coga state paths that differ from `HEAD` (content, mode
  or type): changed, deleted and untracked files under `<coga root>/tasks/`
  (ignore rules honoured, every ticket's `events.log` included), and pending
  files under `<coga root>/log/`. A path equal to `HEAD` is never published,
  so a stale ticket copy on an old branch and a ticket the branch predates
  stay out.
- **Snapshot**: each candidate's blob and mode are written once; every check,
  staging step and push retry uses that snapshot.
- **The remote is the truth.** A log file (`events.log`, anything under
  `log/`) publishes when the tip's bytes are a prefix of the snapshot's. Any
  other candidate publishes only when the tip still has `HEAD`'s entry. Any
  conflict refuses, naming every path, before anything is pushed.
- **Commit**: only candidate entries are written into a temporary index read
  from the fetched tip; tip-only files survive. A non-fast-forward rejection
  is rebuilt from a fresh fetch, at most three attempts in all.
- **Catch-up**: the local base follows the published commit without
  rewriting any working file. On the base the candidates' target entries are
  staged and `merge --ff-only` runs; elsewhere `update-ref` moves the base.
  A catch-up failure is a warning.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from coga.oscompat import lock_fd, unlock_fd
from coga.paths import TICKET_LOG_NAME
from coga.recurring_checkout import (
    RecurringCheckoutError,
    _expected_base,
    fetch_base,
)

PUSH_ATTEMPTS = 3
LOCK_TIMEOUT_SECONDS = 60.0
LOCK_NAME = "coga-session-publish.lock"
COMMIT_MESSAGE = "coga: session state"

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
        completed = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                                   capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    return Path(completed.stdout.strip()).resolve()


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
        mode, kind, oid = meta.split()
        if kind == "blob":
            entries[rel] = (mode, oid)
    return entries


def snapshot(paths: StatePaths, candidates: list[str]) -> dict[str, Entry]:
    """Each candidate's working entry, written to the object store once."""
    top = paths.top
    entries: dict[str, Entry] = {}
    for rel in candidates:
        path = top / rel
        if path.is_symlink():
            target = os.fsencode(os.readlink(path))
            oid = _out(top, "hash-object", "-w", "--stdin", input=target)
            entries[rel] = ("120000", oid)
        elif path.is_file():
            executable = os.access(path, os.X_OK) and os.name == "posix"
            oid = _out(top, "hash-object", "-w", f"--path={rel}", "--", rel)
            entries[rel] = ("100755" if executable else "100644", oid)
        elif path.exists():
            raise SessionPublishError(f"cannot publish {rel}: it is not a regular file")
        else:
            entries[rel] = None
    return entries


def _blob(top: Path, oid: str) -> bytes:
    completed = _git(top, "cat-file", "blob", oid)
    if completed.returncode != 0:
        raise SessionPublishError(f"cannot read blob {oid}: {os.fsdecode(completed.stderr).strip()}")
    return completed.stdout


def conflicts(
    paths: StatePaths, work: dict[str, Entry], head: dict[str, tuple[str, str]],
    tip: dict[str, tuple[str, str]],
) -> list[str]:
    """Candidates the remote changed since this checkout's `HEAD`, with the rule."""
    found: list[str] = []
    for rel, mine in sorted(work.items()):
        theirs = tip.get(rel)
        if mine == theirs:
            continue
        if mine is not None and paths.is_log(rel):
            if theirs is None or _blob(paths.top, mine[1]).startswith(_blob(paths.top, theirs[1])):
                continue
            found.append(f"{rel} (the remote log has lines this checkout lacks)")
            continue
        if theirs != head.get(rel):
            found.append(f"{rel} (changed on the remote since this checkout's HEAD)")
    return found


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
        for rel, entry in sorted(entries.items())
    ]
    return "".join(f"{record}\0" for record in records).encode()


def _build_commit(paths: StatePaths, tip: str, changes: dict[str, Entry]) -> str | None:
    top = paths.top
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        _out(top, "read-tree", tip, env=env)
        _out(top, "update-index", "-z", "--index-info", env=env,
             input=_index_info(changes, "0" * len(tip)))
        tree = _out(top, "write-tree", env=env)
    if tree == _out(top, "rev-parse", f"{tip}^{{tree}}"):
        return None
    return _out(top, "commit-tree", tree, "-p", tip, "-m", COMMIT_MESSAGE)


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
    if candidates and _out(top, "diff", "--cached", "--name-only", "-z", "HEAD", "--",
                           *[f":(top,literal){p}" for p in candidates]):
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
            _git(top, "reset", "-q", "--", *[f":(top,literal){p}" for p in candidates])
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


def publish_session(coga_root: Path) -> PublishResult:
    """Publish every unpublished Coga state path; see the module docstring."""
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
    try:
        base = _expected_base(remote, top)
    except RecurringCheckoutError as exc:
        raise SessionPublishError(str(exc)) from exc
    tracking = f"refs/remotes/{remote}/{base}"
    work = snapshot(paths, candidates)
    known = _tree_entries(top, _ref_tip(top, tracking), paths)
    if all(work[rel] == known.get(rel) for rel in candidates) and _ref_tip(top, tracking):
        warning = catch_up_base(paths, base, _ref_tip(top, tracking) or "", candidates)
        if warning:
            result.warnings.append(warning)
        return result
    head = _tree_entries(top, "HEAD", paths)
    with publish_lock(top):
        for attempt in range(1, PUSH_ATTEMPTS + 1):
            try:
                fetch_base(base, remote, top)
            except RecurringCheckoutError as exc:
                raise SessionPublishError(str(exc)) from exc
            tip = _ref_tip(top, tracking)
            if tip is None:
                raise SessionPublishError(f"`{remote}/{base}` does not exist after fetch")
            tip_entries = _tree_entries(top, tip, paths)
            changes = {rel: e for rel, e in work.items() if e != tip_entries.get(rel)}
            if not changes:
                warning = catch_up_base(paths, base, tip, candidates)
                if warning:
                    result.warnings.append(warning)
                return result
            refused = conflicts(paths, changes, head, tip_entries)
            if refused:
                raise PublishRefused(
                    "the remote changed paths this checkout also changed, so nothing was "
                    f"pushed: {'; '.join(refused)}. Bring `{remote}/{base}`'s version in, "
                    "reapply the change on the base, then run `coga sync`"
                )
            commit = _build_commit(paths, tip, changes)
            if commit is None:
                return result
            if _push(top, remote, base, commit):
                _out(top, "update-ref", tracking, commit)
                result.commit = commit
                result.published = sorted(changes)
                warning = catch_up_base(paths, base, commit, candidates)
                if warning:
                    result.warnings.append(warning)
                return result
        raise SessionPublishError(
            f"`{remote}/{base}` kept moving: the push was rejected as non-fast-forward "
            f"{PUSH_ATTEMPTS} times"
        )


__all__ = [
    "PublishRefused",
    "PublishResult",
    "SessionPublishError",
    "StatePaths",
    "catch_up_base",
    "conflicts",
    "publish_lock",
    "publish_session",
    "snapshot",
    "state_candidates",
]
