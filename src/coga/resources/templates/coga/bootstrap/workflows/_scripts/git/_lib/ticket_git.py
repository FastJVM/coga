"""Shared Git plumbing for the branch and recurring step scripts.

Ticket state (`<coga root>/tasks/**` and `<coga root>/log/**`) never lands
on a code branch: it lives on the base, and each step change publishes only
the current ticket and its `events.log` there. The checkout carries the live
ticket files and pending `coga/log/` files across each branch switch,
including attachment additions and deletions, and keeps each carried file's
publish base (`publish_base`) so the session publish compares the remote
with the version the live file came from, not the branch's stale copy.

Ticket logs have one writer, so they are never merged. Every publication
accounts for each ticket log the base holds under the tree it touches
(`_stage_ticket_tree`): a log that stays must extend the base's bytes, and a
log that leaves must be archived in the retired log staged in the same commit.

Every helper stops at the first failure with Git's message and leaves local
state intact; nothing retries.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from coga.blackboard import read_dev_fields
from coga.logfile import retired_bytes, ticket_log_dirs
from coga.paths import TICKET_LOG_NAME
from coga.taskfile import TaskFileError, split_body
from coga.ticket import Ticket, TicketError

import publish_base


class TicketGitError(Exception):
    """A Git step cannot proceed; the message says why."""


def _save_files(top: Path, carried: tuple[str, ...], backup: Path) -> None:
    for rel in carried:
        source = top / rel
        if source.is_symlink() or source.is_file():
            dest = backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest, follow_symlinks=False)


def _clear_changes(top: Path, carried: tuple[str, ...]) -> None:
    tracked = []
    for rel in carried:
        file = top / rel
        if subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=top,
                          capture_output=True).returncode == 0:
            tracked.append(f":(top,literal){rel}")
        elif file.is_symlink() or file.is_file():
            file.unlink()
    if tracked:
        result = subprocess.run(
            ["git", "restore", "--source=HEAD", "--worktree", "--", *tracked],
            cwd=top, text=True, capture_output=True,
        )
        if result.returncode:
            raise TicketGitError(f"git restore failed: {result.stderr.strip()}")
        # With `core.autocrlf`, a restored file can keep a stale index stat and
        # still read as modified, so a fast-forward refuses to overwrite it.
        # Re-add the restored paths: their content now equals the index blob.
        result = subprocess.run(
            ["git", "add", "--", *tracked], cwd=top, text=True, capture_output=True,
        )
        if result.returncode:
            raise TicketGitError(f"git add failed: {result.stderr.strip()}")


def _restore_files(top: Path, carried: tuple[str, ...], backup: Path) -> None:
    for rel in carried:
        target = top / rel
        if target.is_symlink() or target.is_file():
            target.unlink()
    _save_files(backup, carried, top)


def git(*args: str, check: bool = True, env: dict[str, str] | None = None,
        input: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], text=True, capture_output=True, check=check, env=env,
        input=input,
    )


def out(*args: str, env: dict[str, str] | None = None, input: str | None = None) -> str:
    try:
        return git(*args, env=env, input=input).stdout.strip()
    except subprocess.CalledProcessError as exc:
        raise TicketGitError(
            f"`git {' '.join(args)}` failed: {(exc.stderr or exc.stdout).strip()}"
        ) from exc


def run_op(operation: str, *args: str) -> None:
    """Run one Git operation with its output visible; fail naming it."""
    completed = subprocess.run(["git", *args], text=True)
    if completed.returncode != 0:
        raise TicketGitError(f"{operation} failed (exit {completed.returncode})")


def ref_tip(ref: str) -> str | None:
    completed = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    return completed.stdout.strip() or None


def is_ancestor(a: str, b: str) -> bool:
    return git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0


def current_branch() -> str:
    return out("branch", "--show-current")


def inside_work_tree() -> bool:
    """Whether the current directory is inside a Git work tree."""
    try:
        completed = git("rev-parse", "--is-inside-work-tree", check=False)
    except FileNotFoundError:  # no `git` executable
        return False
    return completed.returncode == 0 and completed.stdout.strip() == "true"


def branch_remote(branch: str) -> str | None:
    """`branch`'s upstream remote, else `origin` when configured, else None."""
    upstream = out("for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{branch}")
    if upstream:
        return upstream
    return "origin" if "origin" in out("remote").split() else None


# --- the ticket's place in the work tree ----------------------------------------


@dataclass(frozen=True)
class TicketPaths:
    """Work-tree-relative POSIX paths of the ticket state for one launch."""

    top: Path
    ticket: Path            # absolute ticket file
    ticket_rel: str         # the ticket file
    task_rel: str           # the task's directory
    tasks_rel: str          # <coga root>/tasks
    logs_rel: str = ""      # <coga root>/log (session and retired logs)

    @property
    def carried(self) -> tuple[str, ...]:
        """Ticket state whose working copy crosses a branch switch."""
        attachments = _task_files(self, with_head=True)
        pending = pending_log_paths(self.top, self.logs_rel) if self.logs_rel else ()
        return tuple(dict.fromkeys((self.ticket_rel, *attachments, *pending)))


def ticket_paths() -> TicketPaths:
    top = Path(out("rev-parse", "--show-toplevel")).resolve()
    ticket = Path(os.environ["COGA_TASK_TICKET"]).resolve()
    task_dir = Path(os.environ["COGA_TASK_DIR"]).resolve()
    coga_root = Path(os.environ["COGA_COGA_OS_ROOT"]).resolve()

    def rel(path: Path) -> str:
        try:
            return path.relative_to(top).as_posix()
        except ValueError as exc:
            raise TicketGitError(f"{path} is outside the Git work tree {top}") from exc

    if ticket != task_dir / "ticket.md":
        raise TicketGitError(
            f"COGA_TASK_TICKET {ticket} is not {task_dir / 'ticket.md'}: every "
            f"ticket is a directory holding `ticket.md`"
        )
    return TicketPaths(
        top=top,
        ticket=ticket,
        ticket_rel=rel(ticket),
        task_rel=rel(task_dir),
        tasks_rel=rel(coga_root / "tasks"),
        logs_rel=rel(coga_root / "log"),
    )


def pending_log_paths(top: Path, logs_rel: str) -> tuple[str, ...]:
    """Changed, untracked and ignored files under `<coga root>/log/`.

    Retired (and, from ticket 4, session) logs not yet on the base. They are
    carried across every switch and fast-forward and never reach a code
    branch.
    """
    spec = f":(top,literal){logs_rel}"
    changed = out("diff", "--name-only", "-z", "HEAD", "--", spec)
    others = out("ls-files", "--others", "--full-name", "-z", "--", spec)
    return tuple(sorted({p for p in (changed + "\0" + others).split("\0") if p}))


def dev_record(ticket: Path) -> dict[str, str]:
    try:
        _, region = split_body(Ticket.read(ticket).body)
    except (OSError, TicketError, TaskFileError):
        return {}
    return read_dev_fields(region or "")


def require_unstaged_carried_paths(paths: TicketPaths) -> None:
    pathspecs = [f":(top,literal){rel}" for rel in paths.carried]
    staged = out("diff", "--cached", "--name-only", "-z", "--", *pathspecs)
    if staged:
        raise TicketGitError(
            "Unstage the carried ticket files before continuing: "
            + ", ".join(staged.rstrip("\0").split("\0"))
        )


# --- carrying live state across a switch -----------------------------------------


def switch_carrying(paths: TicketPaths, target: str, *switch_args: str) -> None:
    """Switch branches with the live ticket, attachments and pending logs.

    Other tickets' files stay put, except copies `target` already holds: Git
    refuses to switch over them, so they are dropped and the switch brings
    the same bytes back. A failed switch restores them.
    """
    require_unstaged_carried_paths(paths)
    with tempfile.TemporaryDirectory() as temporary:
        backup = Path(temporary)
        carried = save_carried_files(paths, backup)
        bases = carried_bases(paths, carried)
        held = _held_by_target(paths, target, carried, backup)
        _save_files(paths.top, held, backup)
        switched = False
        try:
            clear_carried_changes(paths, (*carried, *held))
            run_op(f"git switch {target}", "switch", "--no-overwrite-ignore", *switch_args)
            switched = True
        finally:
            restore_carried_files(paths, backup, carried, switched=switched)
            if not switched:
                _restore_files(paths.top, held, backup)
    keep_publish_bases(paths, bases)


def _held_by_target(
    paths: TicketPaths, target: str, carried: tuple[str, ...], scratch: Path,
) -> tuple[str, ...]:
    """Changed Coga state outside `carried` that local `target` holds unchanged.

    A session that edits or creates other tickets on a ticket branch publishes
    them to the base and leaves the copies here. Staged paths are never listed.
    """
    tip = ref_tip(f"refs/heads/{target}")
    if tip is None:
        return ()
    specs = [f":(top,literal){rel}" for rel in (paths.tasks_rel, paths.logs_rel) if rel]

    def listed(*args: str, env: dict[str, str] | None = None) -> set[str]:
        return set(filter(None, out(*args, "-z", "--", *specs, env=env).split("\0")))

    # Ignored files count: an ignored `events.log` blocks the switch too.
    changed = listed("diff", "--name-only", "--no-renames", "HEAD")
    changed |= listed("ls-files", "--others", "--full-name")
    changed -= {*carried, *listed("diff", "--cached", "--name-only", "--no-renames")}
    if not changed:
        return ()
    # Let Git compare the work tree with the target, modes and filters included.
    env = dict(os.environ, GIT_INDEX_FILE=str(scratch / ".target-index"))
    out("read-tree", tip, env=env)
    differ = listed("diff", "--name-only", "--no-renames", env=env)
    differ |= listed("ls-files", "--others", "--full-name", env=env)
    return tuple(sorted(changed - differ))


def _non_logs(paths: TicketPaths, carried: tuple[str, ...]) -> list[str]:
    return [rel for rel in carried if not rel.startswith(f"{paths.logs_rel}/")
            and rel.rpartition("/")[2] != TICKET_LOG_NAME]


def carried_bases(paths: TicketPaths, carried: tuple[str, ...]) -> dict[str, publish_base.Entry]:
    """Capture each file's base before leaving this checkout."""
    return publish_base.bases(paths.top, _non_logs(paths, carried))


def keep_publish_bases(paths: TicketPaths, bases: dict[str, publish_base.Entry]) -> None:
    """A destination-only attachment was absent from the source."""
    current = _non_logs(paths, paths.carried)
    publish_base.record(paths.top, {rel: bases.get(rel) for rel in current})


def save_carried_files(paths: TicketPaths, backup: Path) -> tuple[str, ...]:
    carried = paths.carried
    _save_files(paths.top, carried, backup)
    return carried


def clear_carried_changes(paths: TicketPaths, carried: tuple[str, ...]) -> None:
    _clear_changes(paths.top, carried)


def restore_carried_files(
    paths: TicketPaths, backup: Path, carried: tuple[str, ...], *,
    switched: bool, exact_paths: bool = False,
) -> None:
    """Restore live files. Exact mode requires a backup that survives refusal."""
    # Include attachments present only on the destination. The live copy's
    # absence of those attachments is a deletion, including across a rebase.
    candidates = {Path(rel) for rel in carried}
    if switched:
        candidates.update(map(Path, paths.carried))
    if not exact_paths:
        _restore_files(paths.top, tuple(rel.as_posix() for rel in candidates), backup)
        return
    sources = {
        Path(rel): source for rel in carried
        if (source := backup / rel).is_symlink() or source.is_file()
    }
    _clear_exact_restore_destinations(paths.top, candidates, set(sources))
    for rel, source in sources.items():
        target = paths.top / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target, follow_symlinks=False)
        shutil.copystat(source, target, follow_symlinks=False)


def _clear_exact_restore_destinations(
    top: Path, candidates: set[Path], replacements: set[Path],
) -> None:
    """Prepare an exact restore whose original files remain recoverable on failure."""
    files_to_remove: set[Path] = set()
    directories_to_remove: list[Path] = []
    # Plan the replacements before unlinking anything. A base can replace a
    # carried file with a directory, or a carried directory with a file.
    for rel in sorted(candidates):
        if any(parent in files_to_remove for parent in rel.parents):
            continue  # The parent itself will be removed. Never traverse a link.
        for parent in reversed(rel.parents):
            path = top / parent
            if path.is_symlink() or (
                path.exists() and (not path.is_dir() or path.resolve() != path)
            ):
                raise TicketGitError(f"cannot restore carried files through {path}")
        target = top / rel
        if target.is_symlink() or target.is_file():
            files_to_remove.add(rel)
        elif rel in replacements and target.is_dir():
            directories_to_remove.extend(_carried_directories(top, target, candidates))
        elif rel in replacements and target.exists():
            raise TicketGitError(f"cannot replace {target} with a carried file")

    for rel in sorted(files_to_remove):
        (top / rel).unlink()
    for directory in reversed(directories_to_remove):
        directory.rmdir()


def _carried_directories(top: Path, root: Path, candidates: set[Path]) -> list[Path]:
    """Check a directory can be replaced by removing only carried entries."""
    directories = []
    pending = [root]
    while pending:
        directory = pending.pop()
        if directory.resolve() != directory:
            raise TicketGitError(f"cannot replace {root}: {directory} is a linked directory")
        directories.append(directory)
        for child in directory.iterdir():
            if not child.is_symlink() and child.is_dir():
                pending.append(child)
            elif child.relative_to(top) not in candidates or not (
                child.is_symlink() or child.is_file()
            ):
                raise TicketGitError(f"cannot replace {root}: {child} is outside the carried files")
    return directories


# --- publishing the ticket to the base ---------------------------------------------


def _task_files(
    paths: TicketPaths, env: dict[str, str] | None = None, *, with_head: bool = False,
) -> list[str]:
    """Select tracked and non-ignored ticket paths using the publication index."""
    entries = set(out(
        "ls-files", "--cached", "--others", "--exclude-standard", "--full-name",
        *(["--with-tree=HEAD"] if with_head else []),
        "-z", "--", f":(top,literal){paths.task_rel}/", env=env,
    ).split("\0"))
    root = Path(paths.task_rel)
    nested = {
        Path(entry).parent for entry in entries
        if entry.endswith("/ticket.md") and entry != paths.ticket_rel
    }
    selection = []
    for entry in sorted(entries):
        if not entry or entry.endswith("/"):
            continue
        parents = Path(entry).parents
        if any(
            parent in nested or (paths.top / parent / "ticket.md").is_file()
            for parent in parents if root in parent.parents
        ):
            continue
        selection.append(entry)
    log = f"{paths.task_rel}/{TICKET_LOG_NAME}"
    if log not in selection and _exists(paths.top / log):
        # Never dropped by an adopter's `*.log` ignore rule.
        selection.append(log)
    return selection


def _exists(path: Path) -> bool:
    return path.is_symlink() or path.exists()


# --- ticket logs on publication ------------------------------------------------


def _local_log_bytes(top: Path, rel: str) -> bytes | None:
    path = top / rel
    if path != path.resolve() or (path.exists() and not path.is_file()):
        raise TicketGitError(f"cannot publish {rel}: it is a link or not a regular file")
    return path.read_bytes() if path.is_file() else None


def _base_blob(parent: str, rel: str) -> bytes | None:
    shown = subprocess.run(["git", "cat-file", "blob", f"{parent}:{rel}"],
                           capture_output=True, check=False)
    return shown.stdout if shown.returncode == 0 else None


def _base_ticket_logs(parent: str, task_rel: str) -> dict[str, bytes]:
    """The base's ticket logs under `task_rel`: each `events.log` beside a `ticket.md`."""
    listed = out("ls-tree", "-r", "-z", "--full-tree", "--name-only", parent, "--",
                 task_rel).split("\0")
    names = set(filter(None, listed))
    logs: dict[str, bytes] = {}
    for rel in sorted(names):
        directory = rel.rpartition("/")[0]
        if rel.endswith(f"/{TICKET_LOG_NAME}") and f"{directory}/ticket.md" in names:
            blob = _base_blob(parent, rel)
            if blob is not None:
                logs[rel] = blob
    return logs


def _local_ticket_logs(top: Path, task_rel: str) -> dict[str, bytes]:
    """The local ticket logs under `task_rel`; symlinked directories are not entered."""
    root = top / task_rel
    if root.is_symlink() or not root.is_dir():
        return {}
    try:
        logs = {}
        for directory in ticket_log_dirs(root, strict=True):
            path = directory / TICKET_LOG_NAME
            logs[path.relative_to(top).as_posix()] = path.read_bytes()
        return logs
    except OSError as exc:
        raise TicketGitError(f"cannot inventory logs under {task_rel}: {exc}") from exc


def _retired_rel(logs_rel: str, tasks_rel: str, ticket_log_rel: str) -> str:
    ref = ticket_log_rel.removeprefix(f"{tasks_rel}/").rpartition("/")[0]
    return f"{logs_rel}/retired/{ref}.log"


def _stage_blob(env: dict[str, str], rel: str, data: bytes) -> None:
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=data,
                          capture_output=True, check=False)
    if blob.returncode:
        raise TicketGitError(f"cannot store {rel}: {os.fsdecode(blob.stderr).strip()}")
    out("update-index", "--add", "--cacheinfo",
        f"100644,{blob.stdout.decode('ascii').strip()},{rel}", env=env)


@dataclass
class _TicketLogPlan:
    replace_tree: bool
    live: dict[str, bytes]
    retired: dict[str, bytes]


def _ticket_log_plan(paths: TicketPaths, parent: str) -> _TicketLogPlan:
    """Account for live and retired bytes before changing an index or pushing code."""
    root = f"{paths.task_rel}/{TICKET_LOG_NAME}"
    base_root = _base_blob(parent, root)
    local_root = _local_log_bytes(paths.top, root)
    replace_tree = base_root is not None and (
        local_root is None or not local_root.startswith(base_root)
    )
    base_logs = {root: base_root} if base_root is not None else {}
    local_logs = {root: local_root} if local_root is not None else {}
    if replace_tree:
        base_logs = _base_ticket_logs(parent, paths.task_rel)
        local_logs = _local_ticket_logs(paths.top, paths.task_rel)

    # Replacing the parent retires the entire earlier instance, even if a
    # child of the new run happened to record the same events.
    projected: dict[str, bytes] = {}
    if replace_tree:
        for rel in sorted(base_logs):
            target = _retired_rel(paths.logs_rel, paths.tasks_rel, rel)
            projected[target] = retired_bytes(_local_log_bytes(paths.top, target) or b"", b"")
            if rel in base_logs and base_logs[rel] not in projected[target]:
                raise TicketGitError(
                    f"{rel} on the base has events this checkout neither holds nor "
                    f"archived in {target}; another checkout wrote this ticket's log. "
                    "Reconcile it before publishing"
                )

    # The replaced instance's archive namespace also holds its unpublished
    # children's retired logs.
    if replace_tree:
        root_archive = _retired_rel(paths.logs_rel, paths.tasks_rel, root)
        child_prefix = root_archive.removesuffix(".log") + "/"
        for rel in pending_log_paths(paths.top, paths.logs_rel):
            if rel == root_archive or (rel.startswith(child_prefix) and rel.endswith(".log")):
                if rel not in projected:
                    data = _local_log_bytes(paths.top, rel)
                    if data is not None:
                        projected[rel] = data

    for rel, data in projected.items():
        if not data.startswith(_base_blob(parent, rel) or b""):
            raise TicketGitError(
                f"{rel} on the base is not a prefix of this checkout's copy; "
                "another checkout retired this ticket's log. Reconcile it before publishing"
            )
    return _TicketLogPlan(replace_tree, local_logs, projected)


def _stage_ticket_tree(env: dict[str, str], parent: str, paths: TicketPaths) -> None:
    plan = _ticket_log_plan(paths, parent)
    spec = f":(top,literal){paths.task_rel}"
    files: list[str] = []
    if plan.replace_tree:
        # Select before clearing the index so tracked, now-ignored attachments survive.
        listed = out("ls-files", "--cached", "--others", "--exclude-standard",
                     "--full-name", "-z", "--", spec, env=env)
        files = [rel for rel in listed.split("\0") if rel and _exists(paths.top / rel)]
        out("rm", "-r", "-q", "-f", "--cached", "--ignore-unmatch", "--", spec, env=env)
    else:
        files = _task_files(paths, env)
    files = [rel for rel in files if rel not in plan.live]
    if files:
        out("add", "-f", "-A", "--pathspec-from-file=-", "--pathspec-file-nul", env=env,
            input="".join(f":(top,literal){rel}\0" for rel in files))
    for rel, data in (plan.live | plan.retired).items():
        _stage_blob(env, rel, data)


def check_ticket_log(paths: TicketPaths, parent: str) -> None:
    """Run the publication's accounting check before committing or pushing code."""
    _ticket_log_plan(paths, parent)


def publish_ticket(paths: TicketPaths, *, slug: str, remote: str, base: str) -> str | None:
    """Push one commit onto `<remote>/<base>` with only this ticket's state.

    Returns the new commit, or None when the base already matches. The commit
    is built in a temporary index from `<remote>/<base>`; other tickets' files
    and unpushed local base commits are never published.
    """
    out("fetch", "--quiet", remote, base)
    remote_ref = f"refs/remotes/{remote}/{base}"
    parent = ref_tip(remote_ref)
    if parent is None:
        raise TicketGitError(f"`{remote}/{base}` does not exist after fetch")

    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        out("read-tree", parent, env=env)
        _stage_ticket_tree(env, parent, paths)
        tree = out("write-tree", env=env)
    if tree == out("rev-parse", f"{parent}^{{tree}}"):
        return None
    commit = out("commit-tree", tree, "-p", parent, "-m", f"{slug}: ticket state")
    run_op(f"git push {remote} {commit[:12]}:{base}", "push", "--quiet", remote,
           f"{commit}:refs/heads/{base}")
    out("update-ref", remote_ref, commit)
    return commit


def fast_forward_base(
    paths: TicketPaths, base: str, commit: str, *, prefix: str = "ticket-exit",
    published_here: bool = True,
) -> bool:
    """Move the checked-out local base to `commit` when it is an ancestor.

    Keep the carried working files as they are.
    """
    local = ref_tip(f"refs/heads/{base}")
    if local is None or not is_ancestor(local, commit):
        print(
            f"{prefix}: local `{base}` has commits not on the published "
            f"base; left it where it is",
            file=sys.stderr,
        )
        return False
    if current_branch() != base:
        base_ref = f"refs/heads/{base}"
        if out("for-each-ref", "--format=%(worktreepath)", base_ref):
            print(
                f"{prefix}: published, but local `{base}` is checked out in "
                "another worktree; fast-forward it there",
                file=sys.stderr,
            )
            return False
        out("update-ref", base_ref, commit, local)
        return True
    try:
        require_unstaged_carried_paths(paths)
    except TicketGitError as exc:
        print(f"{prefix}: published, but left local `{base}` where it is: {exc}",
              file=sys.stderr)
        return False
    # The published commit's own paths hold this checkout's bytes: carry them
    # too, so a file the commit adds (a nested ticket on replacement, a new
    # retired log) never blocks the fast-forward as an untracked file.
    own = []
    if published_here:
        own = [p for p in out("diff", "--name-only", "-z", f"{commit}^", commit).split("\0")
               if p and os.path.lexists(paths.top / p)]
    with tempfile.TemporaryDirectory() as temporary:
        backup = Path(temporary)
        carried = tuple(dict.fromkeys((*paths.carried, *own)))
        _save_files(paths.top, carried, backup)
        merged = None
        try:
            clear_carried_changes(paths, carried)
            merged = git("merge", "--ff-only", "--quiet", commit, check=False)
        finally:
            restore_carried_files(paths, backup, carried,
                                  switched=merged is not None and merged.returncode == 0)
    if merged.returncode != 0:
        # The publish already landed; only the local catch-up failed.
        print(
            f"{prefix}: published, but could not fast-forward local "
            f"`{base}`: {(merged.stderr or merged.stdout).strip()}",
            file=sys.stderr,
        )
        return False
    return True


__all__ = [
    "TicketGitError",
    "TicketPaths",
    "carried_bases",
    "clear_carried_changes",
    "current_branch",
    "dev_record",
    "fast_forward_base",
    "git",
    "is_ancestor",
    "keep_publish_bases",
    "out",
    "publish_ticket",
    "check_ticket_log",
    "pending_log_paths",
    "ref_tip",
    "require_unstaged_carried_paths",
    "restore_carried_files",
    "run_op",
    "save_carried_files",
    "switch_carrying",
    "ticket_paths",
]
