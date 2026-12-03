"""The checkout a recurring period runs and publishes from.

Every recurring period publishes its ticket state onto `<remote>/<base>`
(`coga/git` "Recurring step scripts"), so the checkout must be on the base
branch and its local base must not hold commits the remote lacks. Both the
sweep preflight (`coga.recurring_runner`) and the `git/recurring-enter` step
script ask the same questions here; neither ever moves a branch.
"""

from __future__ import annotations

import os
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


def inside_work_tree(cwd: Path | None = None) -> bool:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"], cwd=cwd,
            env={**os.environ, "LC_ALL": "C"}, text=True, capture_output=True,
        )
    except FileNotFoundError:  # no `git` executable
        return False
    if completed.returncode == 0:
        return completed.stdout.strip() == "true"
    # Git distinguishes normal repository discovery from a broken gitfile,
    # unsafe ownership and other failures that must stop the sweep.
    if completed.stderr.startswith("fatal: not a git repository (or any "):
        return False
    raise RecurringCheckoutError(completed.stderr.strip() or "cannot inspect Git checkout")


def current_branch(cwd: Path | None = None) -> str:
    return _out(cwd, "branch", "--show-current")


def base_remote(branch: str, cwd: Path | None = None) -> str | None:
    """`branch`'s upstream remote, else `origin` when configured, else None."""
    upstream = _out(cwd, "for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{branch}")
    if upstream:
        return upstream
    return "origin" if "origin" in _out(cwd, "remote").split() else None


def _expected_base(remote: str | None, cwd: Path | None) -> str:
    if remote is None:
        # A local-only repository has no remote HEAD to consult.
        configured = _git(cwd, "config", "--get", "init.defaultBranch")
        return configured.stdout.strip() or "main"
    prefix = f"refs/remotes/{remote}/"
    target = _git(cwd, "symbolic-ref", "--quiet", f"{prefix}HEAD").stdout.strip()
    if target.startswith(prefix):
        return target.removeprefix(prefix)
    # Repositories connected with `git remote add` may lack the local symref.
    for line in _out(cwd, "ls-remote", "--symref", remote, "HEAD").splitlines():
        ref, _, name = line.partition("\t")
        if name == "HEAD" and ref.startswith("ref: refs/heads/"):
            return ref.removeprefix("ref: refs/heads/")
    raise RecurringCheckoutError(
        f"cannot determine the base branch for `{remote}`; set it with "
        f"`git remote set-head {remote} <base>`"
    )


def require_base_branch(start: str, remote: str | None, cwd: Path | None = None) -> None:
    """Require the repository's base before adopting it for a new period."""
    if not start:
        raise RecurringCheckoutError(
            "HEAD is detached; check out the base branch in the recurring checkout"
        )
    if start.startswith(TICKET_BRANCH_PREFIX):
        raise RecurringCheckoutError(
            f"HEAD is on the ticket branch `{start}`; run recurring work from a "
            "checkout of the base branch"
        )
    base = _expected_base(remote, cwd)
    if start != base:
        raise RecurringCheckoutError(
            f"HEAD is on `{start}`, not the base `{base}`; run recurring work "
            "from a checkout of the base branch"
        )


def fetch_and_compare(base: str, remote: str, cwd: Path | None = None) -> tuple[int, int]:
    """Fetch the exact branch even when the remote has a narrow fetch refspec."""
    local = f"refs/heads/{base}"
    tracking = f"refs/remotes/{remote}/{base}"
    _out(cwd, "fetch", "--quiet", remote, f"+{local}:{tracking}")
    counts = _out(cwd, "rev-list", "--left-right", "--count", f"{local}...{tracking}")
    ahead, behind = counts.split()
    return int(ahead), int(behind)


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
