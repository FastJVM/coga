"""The checkout a recurring period runs and publishes from.

Every recurring period publishes its ticket state onto `<remote>/<base>`
(`coga/git` "Recurring step scripts"), so the checkout must be on the base
branch and its local base must not hold commits the remote lacks. The
`git/recurring-enter` step script only checks this. The sweep
(`coga.recurring_runner`) also brings the checkout to the remote base before
it creates anything: `prepare_checkout` fast-forwards the base in place,
carrying pending `log.md` appends and one-writer event logs (ticket
`events.log` files and `coga/log/` files) across. `repo_identity` lets
`coga recurring --all` sweep each repository once when several of its
checkouts are found.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from coga import git_carry
from coga.taskfile import TaskFileError, split_body, with_blackboard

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


def fetch_base(base: str, remote: str, cwd: Path | None = None) -> str:
    """Fetch `<remote>/<base>` into its tracking ref; return that ref.

    The explicit `+refs/heads/<base>:refs/remotes/<remote>/<base>` refspec
    updates the tracking ref even when the remote has a narrow fetch refspec.
    """
    tracking = f"refs/remotes/{remote}/{base}"
    _out(cwd, "fetch", "--quiet", remote, f"+refs/heads/{base}:{tracking}")
    return tracking


def fetch_and_compare(base: str, remote: str, cwd: Path | None = None) -> tuple[int, int]:
    """Fetch the exact branch even when the remote has a narrow fetch refspec."""
    local = f"refs/heads/{base}"
    tracking = fetch_base(base, remote, cwd)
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
    modifications under the Coga root refuse, except appends to
    `log.md`, recurring template blackboards (`recurring/<name>/ticket.md`)
    and event logs (a ticket's `events.log`, files under `log/`), whose
    appends are carried with `git_carry.carry_log_bytes`:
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
        changes = _carried_changes(top, coga_rel, log_rel)
        event_logs = {path for path in changes if _is_event_log(top, coga_rel, path)}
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
        target = _out(top, "rev-parse", f"refs/remotes/{remote}/{start}")
        # Untracked (or ignored) event logs the incoming base adds would stop
        # the fast-forward; carry them by the same rule.
        for path in _untracked_event_logs(top, coga_rel, target):
            changes.setdefault(path, False)
            event_logs.add(path)
        baselines, index = _plan_carry(top, changes, log_rel, target, frozenset(event_logs))
        if behind:
            _fast_forward(top, start, target, f"{remote}/{start}", log_rel, baselines, index,
                          frozenset(event_logs))
    except (RecurringCheckoutError, git_carry.GitCarryError, TaskFileError, OSError, UnicodeError) as exc:
        return _refused(str(exc))
    return PreparedCheckout(moved=bool(behind))


def _relative_to_top(cwd: Path, top: Path) -> str:
    try:
        return cwd.resolve().relative_to(top).as_posix()
    except ValueError as exc:
        raise RecurringCheckoutError(f"{cwd} is outside the Git work tree {top}") from exc


def _join(prefix: str, name: str) -> str:
    return name if prefix == "." else f"{prefix}/{name}"


def _is_event_log(top: Path, coga_rel: str, path: str) -> bool:
    """A one-writer event log: a file under `log/`, or a ticket's `events.log`."""
    if path.startswith(_join(coga_rel, "log/")):
        return True
    tasks = _join(coga_rel, "tasks/")
    directory, _, name = path.rpartition("/")
    return (path.startswith(tasks) and name == "events.log"
            and (top / directory / "ticket.md").is_file())


def _untracked_event_logs(top: Path, coga_rel: str, target: str) -> list[str]:
    specs = [f":(top,literal){_join(coga_rel, 'log')}", f":(top,glob){_join(coga_rel, 'tasks')}/**/events.log"]
    listed = _out(top, "ls-files", "--others", "--full-name", "-z", "--", *specs)
    paths = [p for p in listed.split("\0") if p and _is_event_log(top, coga_rel, p)]
    return [p for p in paths if _git(top, "cat-file", "-e", f"{target}:{p}").returncode == 0]


def _carried_changes(top: Path, coga_rel: str, log_rel: str) -> dict[str, bool]:
    """Map exempt tracked modifications to whether the index also changed."""
    spec = f":(top,literal){coga_rel}" if coga_rel != "." else "."
    status = _git(top, "status", "--porcelain=v1", "-z", "--untracked-files=no",
                  "--no-renames", "--ignore-submodules=untracked", "--", spec)
    if status.returncode:
        raise RecurringCheckoutError(f"git status failed: {status.stderr.strip()}")
    template = re.compile(re.escape(_join(coga_rel, "recurring/")) + r"[^/]+/ticket\.md")
    changes = {}
    for entry in filter(None, status.stdout.split("\0")):
        xy, path = entry[:2], entry[3:]
        if xy in (" M", "M ", "MM") and (
            path == log_rel or template.fullmatch(path) or _is_event_log(top, coga_rel, path)
        ):
            # Only regular-file content is state. Do not carry a mode or type change.
            spec = f":(top,literal){path}"
            if (not (top / path).is_symlink() and (top / path).is_file()
                    and not _out(top, "diff", "--summary", "HEAD", "--", spec)
                    and not _out(top, "diff", "--cached", "--summary", "HEAD", "--", spec)):
                changes[path] = xy[0] == "M"
                continue
        raise RecurringCheckoutError(f"uncommitted changes to tracked files under the Coga root "
                                     f"(`{path}`); commit, stash or discard them first")
    return changes


def _carry_bytes(
    path: str, before: bytes, local: bytes, incoming: bytes, log_rel: str,
    event_logs: frozenset[str],
) -> bytes:
    if path in event_logs:
        return git_carry.carry_log_bytes(path, before, local, incoming)

    # Templates and the shared Markdown log historically use universal newlines.
    def text(data: bytes) -> str:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

    published = text(incoming)
    result = _carry_text(path, text(before), text(local), published, log_rel)
    return incoming if result == published else result.encode("utf-8")


def _carry_text(path: str, before: str, local: str, incoming: str, log_rel: str) -> str:
    if path == log_rel:
        try:
            return git_carry.carry_log_appends(before, local, incoming)
        except git_carry.GitCarryError as exc:
            raise RecurringCheckoutError(f"`{path}` has {exc}") from exc
    definition, old_board = split_body(before)
    working_definition, board = split_body(local)
    if working_definition != definition:
        raise RecurringCheckoutError(f"uncommitted edits above the blackboard fence in `{path}`")
    _, new_board = split_body(incoming)
    if board == old_board or board == new_board:
        return incoming
    if new_board != old_board:
        raise RecurringCheckoutError(f"both checkouts changed the blackboard in `{path}`; reconcile it first")
    assert board is not None
    return with_blackboard(incoming, board)


def _plan_carry(
    top: Path, changes: dict[str, bool], log_rel: str, target: str,
    event_logs: frozenset[str] = frozenset(),
) -> tuple[dict[str, bytes], dict[str, tuple[str, str]]]:
    # Compute and validate both the index and working result before clearing
    # anything. Touch only paths that the incoming commit also changes.
    baselines: dict[str, bytes] = {}
    index: dict[str, tuple[str, str]] = {}
    for path, staged in changes.items():
        tracked = _git(top, "cat-file", "-e", f"HEAD:{path}").returncode == 0
        before = _git_blob(top, f"HEAD:{path}") if tracked or path not in event_logs else b""
        local = (top / path).read_bytes()
        spec = f":(top,literal){path}"
        changed = _out(top, "diff", "--name-only", "HEAD", target, "--", spec)
        incoming = before
        if changed:
            mode = _out(top, "ls-tree", target, "--", spec).partition(" ")[0]
            if mode not in ("100644", "100755"):
                raise RecurringCheckoutError(f"the incoming base removes or replaces `{path}`; reconcile it first")
            incoming = _git_blob(top, f"{target}:{path}")
        if staged:
            staged_data = _git_blob(top, f":{path}")
            merged_stage = _carry_bytes(path, before, staged_data, incoming, log_rel, event_logs)
            if changed:
                blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=top,
                                      input=merged_stage, capture_output=True)
                if blob.returncode:
                    raise RecurringCheckoutError(f"cannot save staged `{path}`: {os.fsdecode(blob.stderr).strip()}")
                index[path] = (mode, blob.stdout.decode("ascii").strip())
        _carry_bytes(path, before, local, incoming, log_rel, event_logs)
        if changed:
            baselines[path] = before
    return baselines, index


def _fast_forward(
    top: Path, base: str, target: str, tracking: str,
    log_rel: str, baselines: dict[str, bytes], index: dict[str, tuple[str, str]],
    event_logs: frozenset[str] = frozenset(),
) -> None:
    carried = tuple(baselines)
    old_index = _out(top, "write-tree") if index else None
    with tempfile.TemporaryDirectory() as temporary:
        backup = Path(temporary)
        git_carry.save_carried_files(top, carried, backup)
        try:
            git_carry.clear_carried_changes(top, carried, staged=bool(index))
            merged = _git(top, "merge", "--ff-only", "--no-autostash",
                          "--no-overwrite-ignore", "--quiet", target)
            if merged.returncode:
                raise RecurringCheckoutError(f"could not fast-forward `{base}` to `{tracking}`: "
                                             f"{(merged.stderr or merged.stdout).strip()}")
            # Include appends from Git's post-merge hook and the actual files
            # saved just before the merge, as the publication script does.
            for path, before in baselines.items():
                dest = top / path
                if dest.is_symlink() or not dest.is_file():
                    raise RecurringCheckoutError(f"cannot restore state into `{path}` after the pull")
                local = (backup / path).read_bytes()
                published = dest.read_bytes()
                content = _carry_bytes(path, before, local, published, log_rel, event_logs)
                if content != published:
                    dest.write_bytes(content)
            for path, (mode, oid) in index.items():
                _out(top, "update-index", "--cacheinfo", mode, oid, path)
        except BaseException:
            try:
                if old_index:
                    _out(top, "restore", "--source", old_index, "--staged", "--",
                         *(f":(top,literal){path}" for path in index))
            finally:
                git_carry.restore_carried_files(top, carried, backup)
            raise


def _git_blob(top: Path, revision: str) -> bytes:
    result = subprocess.run(["git", "cat-file", "blob", revision], cwd=top, capture_output=True)
    if result.returncode:
        raise RecurringCheckoutError(f"cannot read `{revision}`: {os.fsdecode(result.stderr).strip()}")
    return result.stdout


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


def _identity_remote(path: Path) -> str | None:
    """Use the base branch's upstream even in a detached or feature worktree."""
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
        remote = _identity_remote(path)
        if remote is not None:
            url = _git(path, "remote", "get-url", remote)
            if url.returncode == 0 and url.stdout.strip():
                top = Path(_out(path, "rev-parse", "--show-toplevel"))
                return normalize_remote_url(url.stdout, top)
        common = _out(path, "rev-parse", "--git-common-dir")
        return str((path / common).resolve())
    except (RecurringCheckoutError, ValueError, OSError, RuntimeError):
        return str(path.resolve())
