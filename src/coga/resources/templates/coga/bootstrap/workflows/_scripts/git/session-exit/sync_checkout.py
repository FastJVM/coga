"""Commit what the session publish leaves behind, then return to the base.

`coga sync` run from a shell calls `sync_checkout` (`run.py --leave`) after a
clean `publish_session`. Every uncommitted change outside Coga state goes into
one commit on the current branch. On a feature branch the commit stays local
and the checkout switches to the base. On the base it is pushed. A failed
check after the commit leaves it local for inspection.
`coga/git/session-publish` owns the contract.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from coga.recurring_checkout import RecurringCheckoutError

from session_publish import (
    Entry,
    SessionPublishError,
    StatePaths,
    _checked_out_elsewhere,
    _expected_base,
    _git,
    _out,
    _push,
    _ref_tip,
    _remote_for,
    _z,
    fetch_base,
    git_top,
    head_exists,
    publish_lock,
    snapshot,
    state_candidates,
)

COMMIT_MESSAGE = "coga sync: uncommitted changes"


class SyncStopped(SessionPublishError):
    """Sync cannot go on; the message says why and what to do."""


@dataclass
class SyncReport:
    """What `sync_checkout` completed, filled in as it goes."""

    branch: str
    fast_forwarded_to: str | None = None
    commit: str | None = None
    committed: list[str] = field(default_factory=list)
    pushed_to: str | None = None
    switched_to: str | None = None


@dataclass(frozen=True)
class Checkout:
    paths: StatePaths
    branch: str
    remote: str
    base: str


@dataclass(frozen=True)
class Changes:
    """Uncommitted paths outside Coga state, relative to the work tree."""

    tracked: list[str]
    untracked: list[str]

    @property
    def all(self) -> list[str]:
        return sorted({*self.tracked, *self.untracked})


def _is_state(paths: StatePaths, rel: str) -> bool:
    return any(rel == root or rel.startswith(f"{root}/")
               for root in (paths.tasks_rel, paths.logs_rel))


def other_changes(paths: StatePaths) -> Changes:
    """Changes against `HEAD` outside Coga state, and untracked files."""
    top = paths.top
    tracked = _z(_out(top, "diff", "--name-only", "--no-renames", "-z", "HEAD"))
    untracked = _z(_out(top, "ls-files", "--others", "--exclude-standard",
                        "--full-name", "-z"))
    # A path staged as deleted and still on disk is in both lists.
    return Changes(
        [rel for rel in tracked if not _is_state(paths, rel)],
        [rel for rel in untracked if not _is_state(paths, rel) and rel not in tracked],
    )


def left_uncommitted(coga_root: Path) -> list[str]:
    """The other changes still in the checkout, for the report of a failure."""
    top = git_top(coga_root)
    if top is None or not head_exists(top):
        return []
    return other_changes(StatePaths.for_root(top, coga_root)).all


def _tree(top: Path, rev: str) -> dict[str, tuple[str, str]]:
    entries = {}
    for record in _z(_out(top, "ls-tree", "-r", "-z", "--full-tree", rev)):
        meta, _, rel = record.partition("\t")
        mode, _, oid = meta.split()
        entries[rel] = (mode, oid)
    return entries


def _refuse_index(paths: StatePaths, changes: Changes) -> None:
    """Refuse an index one whole-file commit cannot represent."""
    top = paths.top
    nested = [rel for rel in changes.untracked if rel.endswith("/")]
    if nested:
        raise SyncStopped(f"nested Git repositories: {', '.join(nested)}; "
                          "move or ignore them, then run `coga sync` again")
    staged = _z(_out(top, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD"))
    state = [rel for rel in staged if _is_state(paths, rel)]
    if state:
        raise SyncStopped(f"Coga state is staged: {', '.join(state)}; "
                          "unstage it, then run `coga sync` again")
    unstaged = set(_z(_out(top, "diff", "--name-only", "--no-renames", "-z")))
    indexed = set(_z(_out(top, "ls-files", "--full-name", "-z")))
    partial = [
        rel for rel in staged
        if rel in unstaged or (rel not in indexed and (
            (top / rel).is_symlink() or (top / rel).is_file()))
    ]
    if partial:
        raise SyncStopped(
            f"the staged version differs from the working file: {', '.join(partial)}; "
            "stage or unstage the whole file, then run `coga sync` again")


def _pathspecs(rels: list[str]) -> bytes:
    return os.fsencode("".join(f":(top,literal){rel}\0" for rel in rels))


def _commit(top: Path, changes: Changes, report: SyncReport) -> None:
    """Commit exactly `changes`. `--only` makes Git refuse during a merge."""
    from_stdin = ("--pathspec-from-file=-", "--pathspec-file-nul")
    if changes.untracked:
        _out(top, "add", "--intent-to-add", *from_stdin, input=_pathspecs(changes.untracked))
    done = _git(top, "commit", "--only", "--quiet", "-m", COMMIT_MESSAGE, *from_stdin,
                input=_pathspecs(changes.all))
    if done.returncode != 0:
        if changes.untracked:
            _out(top, "reset", "--quiet", *from_stdin, input=_pathspecs(changes.untracked))
        raise SyncStopped("`git commit` failed: "
                          + os.fsdecode(done.stderr or done.stdout).strip())
    report.commit = _out(top, "rev-parse", "HEAD")
    report.committed = _z(_out(top, "diff-tree", "--no-commit-id", "-r", "--no-renames",
                               "--name-only", "-z", report.commit))
    # A Git hook can change even the temporary index used by commit --only.
    unexpected = sorted(set(report.committed) ^ set(changes.all))
    if unexpected:
        raise SyncStopped("the commit differs from the selected paths: "
                          f"{', '.join(unexpected)}; inspect the local commit and Git hooks")


def _compare(paths: StatePaths, rels: list[str], head: dict[str, tuple[str, str]],
             held: dict[str, tuple[str, str]]) -> tuple[list[str], list[str]]:
    """The `rels` whose working content and mode `held` has, and those neither
    `held` nor `head` has. A path absent on both sides matches.
    """
    entries: dict[str, Entry] = snapshot(paths, rels, head, held)
    return ([rel for rel, entry in entries.items() if entry == held.get(rel)],
            [rel for rel, entry in entries.items()
             if entry != held.get(rel) and entry != head.get(rel)])


def published_state(paths: StatePaths, base: str) -> list[str]:
    """Unstaged Coga state changes the local base already holds exactly.

    `git/ticket-exit` drops them to return to the base. Only a path the base
    holds differently from `HEAD` can block that switch.
    """
    head, held = _tree(paths.top, "HEAD"), _tree(paths.top, f"refs/heads/{base}")
    staged = _z(_out(paths.top, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD"))
    # Leave deletions to Git. Restoring a deleted file from HEAD can erase
    # unpublished files in a directory that now occupies the same path.
    candidates = [
        rel for rel in state_candidates(paths)
        if rel not in staged and rel in held and held[rel] != head.get(rel)
    ]
    same, _ = _compare(paths, candidates, head, held)
    return same


def _droppable(paths: StatePaths, base: str, changes: Changes) -> list[str]:
    """Coga state and untracked files the local base holds exactly.

    Dropping them for the switch loses nothing. Coga state the base lacks
    refuses.
    """
    head, held = _tree(paths.top, "HEAD"), _tree(paths.top, f"refs/heads/{base}")
    state = state_candidates(paths)
    same, changed = _compare(
        paths, state + [rel for rel in changes.untracked if rel in held], head, held)
    # State listed but equal to `HEAD` is not a change, so it cannot block the switch.
    differ = [rel for rel in changed if _is_state(paths, rel)]
    if differ:
        raise SyncStopped(f"`{base}` lacks this Coga state: {', '.join(differ)}; "
                          "run `coga sync` again")
    return same


def _check_base(top: Path, base: str) -> None:
    if _ref_tip(top, f"refs/heads/{base}") is None:
        raise SyncStopped(f"`{base}` has no local branch; create it, then run "
                          "`coga sync` again")
    if _checked_out_elsewhere(top, base):
        raise SyncStopped(f"`{base}` is checked out in another worktree")


def _leave(paths: StatePaths, base: str, changes: Changes, report: SyncReport) -> None:
    top = paths.top
    _check_base(top, base)
    held = set(_droppable(paths, base, changes))
    changes = Changes(changes.tracked,
                      [rel for rel in changes.untracked if rel not in held])
    if changes.all:
        _commit(top, changes, report)
    # Check again: a commit hook or another process may have written since.
    drop = _droppable(paths, base, other_changes(paths))
    head = _tree(top, "HEAD")
    for rel in drop:
        if rel not in head and os.path.lexists(top / rel):
            (top / rel).unlink()
    tracked = [rel for rel in drop if rel in head]
    if tracked:
        _out(top, "restore", "--source=HEAD", "--worktree", "--pathspec-from-file=-",
             "--pathspec-file-nul", input=_pathspecs(tracked))
    _out(top, "switch", "--no-overwrite-ignore", base)
    report.switched_to = base


def unpushed_commits(top: Path, remote: str, base: str) -> list[str]:
    return _out(top, "log", "--format=%h %s", f"refs/remotes/{remote}/{base}..HEAD").splitlines()


def _push_base(paths: StatePaths, remote: str, base: str, report: SyncReport) -> None:
    top = paths.top
    try:
        fetch_base(base, remote, top)
    except RecurringCheckoutError as exc:
        raise SyncStopped(str(exc)) from exc
    tracking = f"refs/remotes/{remote}/{base}"
    unpushed = unpushed_commits(top, remote, base)
    if unpushed:
        raise SyncStopped(
            f"local `{base}` has commits not on `{remote}/{base}`: {'; '.join(unpushed)}; "
            "push or rebase them, then run `coga sync` again")
    before = _out(top, "rev-parse", "HEAD")
    tip = _out(top, "rev-parse", tracking)
    merged = _git(top, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore",
                  "--quiet", tip)
    if merged.returncode != 0:
        raise SyncStopped(f"could not fast-forward `{base}`: "
                          + os.fsdecode(merged.stderr or merged.stdout).strip())
    if tip != before:
        report.fast_forwarded_to = tip
    changes = other_changes(paths)
    if not changes.all:  # The fast-forward can already contain the staged edit.
        return
    _refuse_index(paths, changes)
    _commit(top, changes, report)
    assert report.commit is not None
    if _out(top, "rev-parse", f"{report.commit}^") != tip:
        raise SyncStopped(f"the commit's parent is not `{remote}/{base}`; "
                          "inspect the local commits before pushing")
    recover = ("the commit is kept locally; run `git pull --rebase`, then `git push`")
    try:
        accepted = _push(top, remote, base, report.commit)
    except SessionPublishError as exc:
        raise SyncStopped(f"{exc}; {recover}") from exc
    if not accepted:
        raise SyncStopped(f"`{remote}/{base}` moved and rejected the push; {recover}")
    report.pushed_to = f"{remote}/{base}"
    _out(top, "update-ref", tracking, report.commit)


def prepare_sync(coga_root: Path) -> Checkout | str:
    """Check local refusals before publishing. Return a reason for a no-op."""
    top = git_top(coga_root)
    if top is None:
        return "not a Git work tree"
    if not head_exists(top):
        return "the branch has no commit yet"
    branch = _out(top, "branch", "--show-current")
    if not branch:
        return "`HEAD` is detached"
    remote = _remote_for(top)
    if remote is None:
        return "there is no remote"
    paths = StatePaths.for_root(top, coga_root)
    _refuse_index(paths, other_changes(paths))
    try:
        base = _expected_base(remote, top)
    except RecurringCheckoutError as exc:
        raise SyncStopped(str(exc)) from exc
    if branch != base:
        _check_base(top, base)
    return Checkout(paths, branch, remote, base)


def sync_checkout(checkout: Checkout, report: SyncReport) -> None:
    """Recheck the checkout after publication, then commit and switch or push."""
    paths = checkout.paths
    with publish_lock(paths.top):
        if _out(paths.top, "branch", "--show-current") != checkout.branch:
            raise SyncStopped("the current branch changed during publication")
        changes = other_changes(paths)
        _refuse_index(paths, changes)
        if checkout.branch != checkout.base:
            _leave(paths, checkout.base, changes, report)
        elif changes.all:
            _push_base(paths, checkout.remote, checkout.base, report)
