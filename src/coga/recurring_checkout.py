"""The checkout a recurring period runs and publishes from.

Every recurring period publishes its ticket state onto `<remote>/<base>`
(`coga/git` "Recurring step scripts"), so the checkout must be on the base
branch and its local base must not hold commits the remote lacks. The
`git/recurring-enter` step script only checks this. The sweep
(`coga.recurring_runner`) also brings the checkout to the remote base before
it creates anything: `prepare_checkout` fast-forwards the base in place,
carrying pending `log.md` appends across. `repo_identity` lets
`coga recurring --all` sweep each repository once when several of its
checkouts are found.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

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




@dataclass(frozen=True)
class PreparedCheckout:
    """The result of `prepare_checkout`.

    `refusal` is the message to show the operator, or None when the sweep may
    proceed. `moved` says a fast-forward changed `HEAD`, so configuration and
    the owner gate must be read again before scanning.
    """

    refusal: str | None = None
    moved: bool = False


_NO_TASK = "No period task was created."


def _refused(reason: str) -> PreparedCheckout:
    return PreparedCheckout(f"Recurring sweep refused: {reason}. {_NO_TASK}")


def prepare_checkout(cwd: Path) -> PreparedCheckout:
    """Bring the checkout to the remote base once, before a sweep creates anything.

    `cwd` is the Coga root (the directory holding `coga.toml`). Outside a Git
    work tree nothing is published and the checkout is used as it is. The
    checkout must be on the base branch (`require_base_branch`). With no
    publication remote that is the whole check. Otherwise tracked
    modifications under the Coga root refuse, except unstaged appends to
    `log.md` and unstaged recurring template state (`recurring/<name>/ticket.md`):
    the sweep must never fast-forward over, or publish alongside, someone's
    uncommitted ticket edit. Untracked files never refuse. The base is then
    fetched; a local base ahead of or diverged from `<remote>/<base>` refuses,
    because every period publishes onto the remote tip. A base behind it is
    fast-forwarded in place, with pending `log.md` lines carried across.
    """
    try:
        if not inside_work_tree(cwd):
            return PreparedCheckout()
        start = current_branch(cwd)
        remote = base_remote(start, cwd) if start else None
        require_base_branch(start, remote, cwd)
        if remote is None:
            return PreparedCheckout()
        top = Path(_out(cwd, "rev-parse", "--show-toplevel")).resolve()
        coga_rel = _relative_to_top(cwd, top)
        log_rel = _join(coga_rel, "log.md")
        log_dirty = _require_exempt_dirt(cwd, coga_rel, log_rel)
        ahead, behind = fetch_and_compare(start, remote, cwd)
        if ahead:
            if behind:
                state = f"has diverged from `{remote}/{start}` ({ahead} ahead, {behind} behind)"
            else:
                state = f"is {ahead} commit(s) ahead of `{remote}/{start}`"
            return PreparedCheckout(
                f"Recurring sweep refused: local `{start}` {state}. Every period "
                f"publishes onto `{remote}/{start}`, and the sweep only "
                f"fast-forwards `{start}` to it, so push or reconcile `{start}` "
                f"first. {_NO_TASK}"
            )
        if not behind:
            return PreparedCheckout()
        target = f"refs/remotes/{remote}/{start}"
        _fast_forward_carrying_log(cwd, top, log_rel, target, start, log_dirty=log_dirty)
    except RecurringCheckoutError as exc:
        return _refused(str(exc))
    return PreparedCheckout(moved=True)


def _relative_to_top(cwd: Path, top: Path) -> str:
    try:
        return cwd.resolve().relative_to(top).as_posix()
    except ValueError as exc:
        raise RecurringCheckoutError(f"{cwd} is outside the Git work tree {top}") from exc


def _join(prefix: str, name: str) -> str:
    return name if prefix == "." else f"{prefix}/{name}"


def _require_exempt_dirt(cwd: Path, coga_rel: str, log_rel: str) -> bool:
    """Refuse tracked changes under the Coga root; return whether `log.md` is dirty."""
    spec = ":(top)" if coga_rel == "." else f":(top,literal){coga_rel}"
    completed = _git(
        cwd, "status", "--porcelain=v1", "-z", "--untracked-files=no",
        "--ignore-submodules=all", "--", spec,
    )
    if completed.returncode != 0:
        raise RecurringCheckoutError(
            f"`git status` failed: {(completed.stderr or completed.stdout).strip()}"
        )
    status = completed.stdout  # unstripped: the first column is significant
    template_state = re.compile(
        "^" + re.escape(_join(coga_rel, "recurring/")) + r"[^/]+/ticket\.md$"
    )
    log_dirty = False
    blocking: list[str] = []
    fields = iter(status.split("\0"))
    for entry in fields:
        if len(entry) < 4:
            continue
        index, path = entry[0], entry[3:]
        if index in "RC":
            next(fields, None)  # the rename or copy source
        if index == " " and path == log_rel:
            log_dirty = True
        elif not (index == " " and template_state.match(path)):
            blocking.append(path)
    if blocking:
        raise RecurringCheckoutError(
            "uncommitted changes to tracked files under the Coga root ("
            + ", ".join(f"`{path}`" for path in blocking)
            + "); commit, stash or discard them so the sweep neither "
            "fast-forwards over them nor publishes alongside them"
        )
    return log_dirty


def _fast_forward_carrying_log(
    cwd: Path, top: Path, log_rel: str, target: str, base: str, *, log_dirty: bool,
) -> None:
    """`git merge --ff-only target`, keeping pending `log.md` appends.

    Mirrors `git/recurring-exit`'s local fast-forward: only lines appended
    after `HEAD`'s copy are carried, and lines the incoming commits already
    hold are not duplicated. Any other local change an incoming commit touches
    makes Git refuse the merge.
    """
    log = top / log_rel
    original = log.read_bytes() if log_dirty and log.is_file() else None
    pending: list[str] = []
    if log_dirty:
        shown = _git(cwd, "show", f"HEAD:{log_rel}")
        before = (shown.stdout if shown.returncode == 0 else "").replace("\r\n", "\n")
        working = original.decode("utf-8").replace("\r\n", "\n") if original is not None else ""
        if not working.startswith(before):
            raise RecurringCheckoutError(
                f"`{log_rel}` has local edits to existing audit lines; reconcile "
                f"them before the sweep fast-forwards `{base}`"
            )
        pending = [line for line in working[len(before):].splitlines() if line]
    restored = False
    try:
        if log_dirty:
            _out(cwd, "restore", "--source=HEAD", "--worktree", "--", f":(top,literal){log_rel}")
            restored = True
        merged = _git(cwd, "merge", "--ff-only", "--quiet", target)
        if merged.returncode != 0:
            raise RecurringCheckoutError(
                f"could not fast-forward `{base}` to `{target.removeprefix('refs/remotes/')}`: "
                f"{(merged.stderr or merged.stdout).strip()}"
            )
    except BaseException:
        if restored and original is not None:
            log.write_bytes(original)
        raise
    if not pending:
        return
    published = log.read_bytes() if log.is_file() else b""
    present = set(published.decode("utf-8").splitlines())
    missing = [line for line in pending if line not in present]
    if not missing:
        return
    if published and not published.endswith(b"\n"):
        published += b"\n"
    log.write_bytes(published + "".join(f"{line}\n" for line in missing).encode("utf-8"))


# --- one sweep per repository ---------------------------------------------------

_SCP_LIKE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:]+):(?P<path>(?!//).*)$")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def normalize_remote_url(url: str, base: Path) -> str:
    """One spelling per repository for a Git remote URL.

    `https://`, `ssh://` and scp-style `user@host:owner/repo` spellings of
    the same repository agree: scheme, credentials, port and a trailing
    `.git` are dropped and the host is lowercased. A local path (or `file://`
    URL) resolves against `base`, the checkout's work tree.
    """
    url = url.strip()
    if "://" in url:
        parts = urlsplit(url)
        if parts.scheme == "file":
            return _local_identity(unquote(parts.path), base)
        host, path = (parts.hostname or "").lower(), parts.path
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


def repo_identity(path: Path) -> str:
    """Which repository a discovered checkout belongs to.

    The normalized URL of the base remote; with no remote, the resolved Git
    common directory, which linked worktrees share; outside Git (or when Git
    cannot be read), the resolved path itself.
    """
    try:
        if not inside_work_tree(path):
            return str(path.resolve())
        start = current_branch(path)
        if start:
            remote = base_remote(start, path)
        else:
            remote = "origin" if "origin" in _out(path, "remote").split() else None
        if remote is not None:
            url = _git(path, "remote", "get-url", remote)
            if url.returncode == 0 and url.stdout.strip():
                top = Path(_out(path, "rev-parse", "--show-toplevel"))
                return normalize_remote_url(url.stdout, top)
        common = _out(path, "rev-parse", "--git-common-dir")
        return str((path / common).resolve())
    except RecurringCheckoutError:
        return str(path.resolve())
