"""The checkout a recurring period runs and publishes from.

Every recurring period publishes its ticket state onto `<remote>/<base>`
(`coga/git` "Recurring step scripts"), so the checkout must be on the base
branch and its local base must not hold commits the remote lacks. Both the
sweep preflight (`coga.recurring_runner`) and the `git/recurring-enter` step
script ask the same questions here; neither ever moves a branch.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

#: Prefix of the branches `git/ticket-enter` opens for ticket work.
TICKET_BRANCH_PREFIX = "coga/"


class RecurringCheckoutError(Exception):
    """The checkout cannot host a recurring period; the message says why."""


def _git(cwd: Path | None, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=cwd, text=True, capture_output=True, check=False,
    )


def _out(cwd: Path | None, *args: str) -> str:
    completed = _git(cwd, *args)
    if completed.returncode != 0:
        raise RecurringCheckoutError(
            f"`git {' '.join(args)}` failed: "
            f"{(completed.stderr or completed.stdout).strip()}"
        )
    return completed.stdout.strip()


def _tip(cwd: Path | None, ref: str) -> str | None:
    return _git(cwd, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").stdout.strip() or None


def _count(cwd: Path | None, revs: str) -> int:
    return int(_out(cwd, "rev-list", "--count", revs) or 0)


def inside_work_tree(cwd: Path | None = None) -> bool:
    try:
        completed = _git(cwd, "rev-parse", "--is-inside-work-tree")
    except FileNotFoundError:  # no `git` executable
        return False
    return completed.returncode == 0 and completed.stdout.strip() == "true"


def current_branch(cwd: Path | None = None) -> str:
    return _out(cwd, "branch", "--show-current")


def base_remote(branch: str, cwd: Path | None = None) -> str | None:
    """`branch`'s upstream remote, else `origin` when configured, else None."""
    upstream = _out(cwd, "for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{branch}")
    if upstream:
        return upstream
    return "origin" if "origin" in _out(cwd, "remote").split() else None


def remote_default_branch(remote: str, cwd: Path | None = None) -> str | None:
    """The branch `refs/remotes/<remote>/HEAD` names, when the clone knows it."""
    target = _git(cwd, "symbolic-ref", "--quiet", f"refs/remotes/{remote}/HEAD").stdout.strip()
    prefix = f"refs/remotes/{remote}/"
    return target[len(prefix):] if target.startswith(prefix) else None


def require_base_branch(start: str, remote: str | None, cwd: Path | None = None) -> None:
    """Refuse a current branch that is not the repository's base.

    The base is `<remote>`'s default branch when the clone records it
    (`git remote set-head <remote> --auto`); otherwise any branch except a
    `coga/` ticket branch. A first step adopts the branch this accepts.
    """
    if not start:
        raise RecurringCheckoutError(
            "HEAD is detached; check out the base branch in the recurring checkout"
        )
    default = remote_default_branch(remote, cwd) if remote else None
    if default and start != default:
        raise RecurringCheckoutError(
            f"HEAD is on `{start}`, not the base `{default}` (`{remote}/HEAD`); run "
            "recurring work from a checkout of the base branch"
        )
    if not default and start.startswith(TICKET_BRANCH_PREFIX):
        raise RecurringCheckoutError(
            f"HEAD is on the ticket branch `{start}`; run recurring work from a "
            "checkout of the base branch (usually `main`)"
        )


def fetch_and_compare(base: str, remote: str, cwd: Path | None = None) -> tuple[int, int]:
    """Fetch `<remote>/<base>`; return (ahead, behind) of local `base` against it."""
    _out(cwd, "fetch", "--quiet", remote, base)
    tracking = _tip(cwd, f"refs/remotes/{remote}/{base}")
    if tracking is None:
        raise RecurringCheckoutError(f"`{remote}/{base}` does not exist after fetch")
    local = _tip(cwd, f"refs/heads/{base}")
    if local is None or local == tracking:
        return 0, 0
    return (_count(cwd, f"{tracking}..{local}"), _count(cwd, f"{local}..{tracking}"))


def sweep_preflight(cwd: Path) -> str | None:
    """Check once, before a sweep creates anything, that periods can publish.

    Returns None when the checkout is usable (or is not a Git work tree, where
    nothing is published), otherwise the refusal to show the operator. The
    checkout must be on the base branch, and local `<base>` must equal
    `<remote>/<base>` or be behind it: every period's exit publishes onto the
    remote tip, so a local base that is ahead (or diverged) would diverge after
    the first publish and fail every later period.
    """
    try:
        if not inside_work_tree(cwd):
            return None
        start = current_branch(cwd)
        remote = base_remote(start, cwd) if start else None
        require_base_branch(start, remote, cwd)
        if remote is None:
            return None
        ahead, behind = fetch_and_compare(start, remote, cwd)
    except RecurringCheckoutError as exc:
        return f"Recurring sweep refused: {exc}. No period task was created."
    if ahead and behind:
        state = f"has diverged from `{remote}/{start}` ({ahead} ahead, {behind} behind)"
    elif ahead:
        state = f"is {ahead} commit(s) ahead of `{remote}/{start}`"
    else:
        return None
    return (
        f"Recurring sweep refused: local `{start}` {state}. Every period publishes "
        f"onto `{remote}/{start}`, so push or reconcile `{start}` first, or run "
        "the sweep from a fresh checkout or worktree of the base. No period task "
        "was created."
    )
