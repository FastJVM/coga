"""The temporary worktree a repository's recurring work runs in.

`coga recurring`, `coga recurring launch <name>` (and its aliases) and each
repository of `coga recurring --all` never run jobs in the owner's checkout.
`run_in_worktree` fetches `<remote>/<base>`, adds a linked worktree with a
detached `HEAD` at that commit in a temporary directory, and runs the same
command there in a child process, which runs every due job in sequence. Then
it commits everything the jobs changed, rebases that once onto a fresh fetch
of `<remote>/<base>`, pushes it there, and removes the worktree, on success and on failure.
An interrupted run (Ctrl-C) commits what its jobs changed without pushing it
and alerts with that commit before the worktree goes. The owner's checkout
(branch, uncommitted edits, current ticket) is never read for state and
never modified; only its `coga.local.toml` is read (`COGA_LOCAL_CONFIG`).
`repo_identity` lets `coga recurring --all` run each repository once when
several of its checkouts are found. `coga/recurring` ("Checkout policy")
owns the contract.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from coga.config import (
    LOCAL_CONFIG_ENV, RECURRING_WORKTREE_ENV, Config, in_recurring_worktree, local_config_path,
)
from coga.notification import notify
from coga.run_state import RunStateError, launch_tmp_scope
from coga.task_env import TASK_ENV_KEYS

#: Prefix of the branches `git/ticket-enter` opens for ticket work.
TICKET_BRANCH_PREFIX = "coga/"


#: The subject of the commit that publishes a recurring run's changes.
COMMIT_MESSAGE = "coga: recurring run"


def recurring_target(root: Path) -> tuple[str, str] | None:
    """Return the parent runner's (remote, base) only in its own Coga root."""
    if not in_recurring_worktree(root):
        return None
    remote = os.environ.get("COGA_RECURRING_REMOTE")
    base = os.environ.get("COGA_RECURRING_BASE")
    return (remote, base) if remote and base else None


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


def _local_base(remote: str | None, cwd: Path | None) -> str | None:
    if remote is None:
        # A local-only repository has no remote HEAD to consult.
        configured = _git(cwd, "config", "--get", "init.defaultBranch")
        return configured.stdout.strip() or "main"
    prefix = f"refs/remotes/{remote}/"
    target = _git(cwd, "symbolic-ref", "--quiet", f"{prefix}HEAD").stdout.strip()
    if target.startswith(prefix):
        return target.removeprefix(prefix)
    return None


def _expected_base(remote: str | None, cwd: Path | None) -> str:
    base = _local_base(remote, cwd)
    if base is not None:
        return base
    assert remote is not None
    # Repositories connected with `git remote add` may lack the local symref.
    for line in _out(cwd, "ls-remote", "--symref", remote, "HEAD").splitlines():
        ref, _, name = line.partition("\t")
        if name == "HEAD" and ref.startswith("ref: refs/heads/"):
            return ref.removeprefix("ref: refs/heads/")
    raise RecurringCheckoutError(
        f"cannot determine the base branch for `{remote}`; set it with "
        f"`git remote set-head {remote} <base>`"
    )


def package_source(directory: Path, *, unstable_only: bool = False) -> str:
    """Describe a source install for a missing job, or warn once before a sweep.

    Inspect only local Git state. A wheel in a repo's virtualenv belongs
    to the environment, even when Git discovery would find the outer repo.
    """
    if "site-packages" in directory.parts or "dist-packages" in directory.parts:
        return ""
    # A branch can remove the entire recurring directory.
    cwd = directory if directory.is_dir() else directory.parent
    try:
        if not inside_work_tree(cwd):
            return ""
        branch = current_branch(cwd)
        source = f"source checkout on {branch or 'detached HEAD'}"
        if not unstable_only:
            return source
        git_dir = Path(_out(cwd, "rev-parse", "--absolute-git-dir"))
        if any((git_dir / name).exists() for name in ("rebase-merge", "rebase-apply")):
            return f"{source}, rebase in progress"
        if (git_dir / "MERGE_HEAD").exists():
            return f"{source}, merge in progress"
        if not branch:
            return source
        base = _local_base(base_remote(branch, cwd), cwd)
        if not base:
            return f"{source}, unknown default branch"
        if branch != base:
            return f"{source}, expected {base}"
        if _out(cwd, "--no-optional-locks", "status", "--porcelain"):
            return f"{source}, dirty working tree"
        return ""
    except (OSError, RecurringCheckoutError) as exc:
        return f"cannot inspect package checkout ({exc})"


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


def fetch_base(base: str, remote: str, cwd: Path | None = None) -> str:
    """Fetch `<remote>/<base>` into its tracking ref; return that ref.

    The explicit `+refs/heads/<base>:refs/remotes/<remote>/<base>` refspec
    updates the tracking ref even when the remote has a narrow fetch refspec.
    """
    tracking = f"refs/remotes/{remote}/{base}"
    # The caller reads the tracking ref. Leave the owner's FETCH_HEAD alone.
    _out(cwd, "fetch", "--quiet", "--no-write-fetch-head", remote, f"+refs/heads/{base}:{tracking}")
    return tracking


def fetch_and_compare(base: str, remote: str, cwd: Path | None = None) -> tuple[int, int]:
    """Fetch the exact branch even when the remote has a narrow fetch refspec."""
    local = f"refs/heads/{base}"
    tracking = fetch_base(base, remote, cwd)
    counts = _out(cwd, "rev-list", "--left-right", "--count", f"{local}...{tracking}")
    ahead, behind = counts.split()
    return int(ahead), int(behind)


def detach_from_invoker() -> None:
    """Drop the invoking ticket so a failed sweep cannot report onto it."""
    for key in TASK_ENV_KEYS:
        os.environ.pop(key, None)


def run_in_worktree(cfg: Config, argv: list[str]) -> int | None:
    """Run `coga <argv>` in a temporary worktree of `<remote>/<base>`; return its exit.

    None means `cfg.repo_root` is not in a Git work tree: there is nothing to
    fetch or publish, and the caller runs the work in place. A repository
    without a remote refuses (exit 2). The child's exit code is returned, or
    2 when the publication failed. Nothing retries a conflicting rebase or a
    failed push: the alert names the unpushed commits for a human to reconcile.

    The worktree lives in this checkout's locked launch scratch
    (`coga.run_state.launch_tmp_scope`), named after the host repository. A
    crashed run's scratch is removed by the next launch's orphan sweep, before
    `git worktree prune` clears its registration. Fetch and push run in the
    original checkout, so a relative remote URL resolves as configured.
    """
    root = cfg.repo_root.resolve()
    try:
        if not inside_work_tree(root):
            return None
        top = Path(_out(root, "rev-parse", "--show-toplevel")).resolve()
        coga_rel = root.relative_to(top)
        remote = publication_remote(root)
        if remote is None:
            raise RecurringCheckoutError(
                f"{top} has no Git remote; recurring work runs in a worktree of "
                "`<remote>/<base>` and publishes there"
            )
        base = _expected_base(remote, root)
    except (RecurringCheckoutError, ValueError) as exc:
        return _alert(cfg, f"recurring did not run: {exc}")
    try:
        with launch_tmp_scope(cfg) as scope:
            tree = scope.path / top.name
            try:
                _out(top, "worktree", "prune")
                start = _out(root, "rev-parse", fetch_base(base, remote, root))
                _out(top, "worktree", "add", "--quiet", "--detach", str(tree), start)
            except RecurringCheckoutError as exc:
                return _alert(cfg, f"recurring did not run: {exc}")
            code = 2
            try:
                if not (tree / coga_rel / "coga.toml").is_file():
                    return _alert(cfg, f"recurring did not run: `{remote}/{base}` has no "
                                       f"Coga root at `{coga_rel.as_posix()}`")
                env = {
                    **os.environ,
                    RECURRING_WORKTREE_ENV: str(tree / coga_rel),
                    "COGA_RECURRING_REMOTE": remote,
                    "COGA_RECURRING_BASE": base,
                    LOCAL_CONFIG_ENV: str(local_config_path(root)),
                }
                child = subprocess.Popen(
                    [sys.executable, "-m", "coga.cli", *argv], cwd=tree / coga_rel, env=env,
                )
                try:
                    code = child.wait()
                except KeyboardInterrupt:
                    # Ctrl-C reached the child too: let it stop, then keep the
                    # finished jobs' results before the worktree is removed.
                    child.wait()
                    _preserve(cfg, tree, coga_rel, start, remote, base)
                    raise
                published = _publish(cfg, root, tree, coga_rel, start, remote, base)
            except (RecurringCheckoutError, OSError) as exc:
                published = not _alert(cfg, f"recurring work was not published: {exc}")
            finally:
                _git(top, "worktree", "remove", "--force", str(tree))
                _git(top, "worktree", "prune")
    except RunStateError as exc:
        return _alert(cfg, f"recurring did not run: {exc}")
    return code or (0 if published else 2)


def _publish(
    cfg: Config, root: Path, tree: Path, coga_rel: Path, start: str, remote: str, base: str,
) -> bool:
    """Commit everything in `tree` and push it to `<remote>/<base>`; True on success."""
    target = f"`{remote}/{base}`"
    branch = current_branch(tree)
    if branch:
        return not _alert(cfg, f"a recurring job left the worktree on branch `{branch}`; "
                               f"nothing was pushed to {target}")
    head = _out(tree, "rev-parse", "HEAD")
    if _git(tree, "merge-base", "--is-ancestor", start, head).returncode:
        return not _alert(cfg, f"a recurring job moved the worktree off {target}; "
                               "nothing was pushed")
    head = _commit(tree, coga_rel)
    if head == start:
        return True
    # The base moves while jobs run (the owner's own publishes, merged pull
    # requests, a job's direct push): land on its current tip, once.
    tip = _out(root, "rev-parse", fetch_base(base, remote, root))
    if _git(tree, "rebase", "--quiet", "--onto", tip, start).returncode:
        _git(tree, "rebase", "--abort")
        return not _alert(cfg, f"recurring commits {start}..{head} conflict with {target}; "
                               f"nothing was pushed. Reconcile them by hand, for example "
                               f"with `git cherry-pick {start}..{head}`")
    start, head = tip, _out(tree, "rev-parse", "HEAD")
    pushed = _git(root, "push", "--quiet", remote, f"{head}:refs/heads/{base}")
    if pushed.returncode:
        reason = (pushed.stderr or pushed.stdout).strip()
        return not _alert(cfg, f"pushing recurring commits {start}..{head} to {target} "
                               f"failed: {reason}. Reconcile them by hand, for example "
                               f"with `git cherry-pick {start}..{head}`")
    print(f"recurring: pushed {head[:12]} to {target}", file=sys.stderr)
    return True


def _commit(tree: Path, coga_rel: Path) -> str:
    """Commit everything the jobs changed in `tree`; return `HEAD`."""
    _out(tree, "add", "--all")
    # Logs are state even where a user ignore rule (such as `*.log`) hides them.
    logs = [f":(literal){(coga_rel / 'log').as_posix()}",
            f":(glob){(coga_rel / 'tasks').as_posix()}/**/events.log"]
    ignored = _out(tree, "ls-files", "-z", "--others", "--ignored", "--exclude-standard",
                   "--", *logs)
    if ignored:
        _out(tree, "add", "--force", "--", *(f":(literal){p}" for p in ignored.split("\0") if p))
    if _git(tree, "diff", "--cached", "--quiet").returncode:
        _out(tree, "commit", "--quiet", "--no-verify", "-m", COMMIT_MESSAGE)
    return _out(tree, "rev-parse", "HEAD")


def _preserve(
    cfg: Config, tree: Path, coga_rel: Path, start: str, remote: str, base: str,
) -> None:
    """Commit an interrupted run's results without pushing; alert with the commit."""
    head = _commit(tree, coga_rel)
    if head != start:
        _alert(cfg, f"recurring was interrupted; its results {start}..{head} were not "
                    f"pushed to `{remote}/{base}`. Reconcile them by hand, for example "
                    f"with `git cherry-pick {start}..{head}`")


def _alert(cfg: Config, message: str) -> int:
    print(message, file=sys.stderr)
    notify(cfg, f"⚠️ {cfg.repo_root.name}: {message}",
           kind="recurring-error", important=True, fatal=False)
    return 2



# --- one sweep per repository ---------------------------------------------------

_SCP_LIKE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:]+):(?P<path>(?!//).*)$")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def normalize_remote_url(url: str, base: Path) -> str:
    """One spelling per repository for a Git remote URL.

    `https://`, `ssh://` and scp-style `user@host:owner/repo` spellings of
    the same repository agree: scheme, credentials, default port and a trailing
    `.git` are dropped and the host is lowercased. A local path (or `file://`
    URL) resolves against `base`, the checkout's work tree.
    """
    url = url.strip()
    if "://" in url:
        parts = urlsplit(url)
        if parts.scheme == "file":
            local_path = unquote(parts.path)
            if parts.netloc and parts.netloc.lower() != "localhost":
                local_path = f"//{parts.netloc}{local_path}"
            if os.name == "nt" and _WINDOWS_DRIVE.match(local_path.lstrip("/")):
                local_path = local_path.lstrip("/")
            return _local_identity(local_path, base)
        host, path = (parts.hostname or "").lower(), parts.path
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
        if port and port != {"ssh": 22, "https": 443, "http": 80, "git": 9418}.get(parts.scheme):
            host += f":{port}"
    elif (match := _SCP_LIKE.match(url)) and not _WINDOWS_DRIVE.match(url):
        host, path = match["host"].lower(), match["path"]
    else:
        return _local_identity(url, base)
    path = path.strip("/").removesuffix(".git").rstrip("/")
    return f"{host}/{path}"


def _local_identity(path: str, base: Path) -> str:
    local = Path(path).expanduser()
    if not local.is_absolute():
        local = base / local
    return str(local.resolve())


def publication_remote(path: Path) -> str | None:
    """The remote recurring work publishes to: the base branch's upstream,
    found even from a detached or ticket-branch checkout; None without one."""
    remotes = _out(path, "remote").splitlines()
    if not remotes:
        return None
    if remotes == ["origin"]:
        return "origin"
    start = current_branch(path)
    selected = base_remote(start, path) if start else None
    # Resolve the active branch first when it can be a publication base.
    # An off-base checkout then uses origin's advertised base, if available.
    preferred = ["origin"] if "origin" in remotes else []
    order = ([selected] if selected and not start.startswith(TICKET_BRANCH_PREFIX) else [])
    fallback = None
    for remote in dict.fromkeys([*order, *preferred, *remotes]):
        try:
            base = _expected_base(remote, path)
        except RecurringCheckoutError:
            continue
        upstream = base_remote(base, path)
        if remote == selected and start == base:
            return selected
        if remote == "origin":
            return upstream
        if upstream and not fallback:
            fallback = upstream
        if fallback and "origin" not in remotes:
            return fallback
    if fallback:
        return fallback
    return base_remote(_expected_base(None, path), path) or selected


def repo_identity(path: Path) -> str:
    """Which repository a discovered checkout belongs to.

    The normalized URL of the base remote; with no remote, the resolved Git
    common directory, which linked worktrees share; outside Git (or when Git
    cannot be read), the resolved path itself.
    """
    try:
        if not inside_work_tree(path):
            return str(path.resolve())
        remote = publication_remote(path)
        if remote is not None:
            url = _git(path, "remote", "get-url", remote)
            if url.returncode == 0 and url.stdout.strip():
                top = Path(_out(path, "rev-parse", "--show-toplevel"))
                return normalize_remote_url(url.stdout, top)
        common = _out(path, "rev-parse", "--git-common-dir")
        return str((path / common).resolve())
    except (RecurringCheckoutError, ValueError, OSError, RuntimeError):
        return str(path.resolve())
