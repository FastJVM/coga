"""Task directory discovery and resolution."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable, Union

from coga.config import Config
from coga.paths import (
    LocalOverrideError,
    bootstrap_resolution_paths,
    local_definition_entry,
    tasks_dir,
)
from coga.ticket import Ticket


class TaskNotFoundError(Exception):
    pass


class BootstrapOverrideError(TaskNotFoundError):
    """A local `bootstrap/<name>/` override exists but is unusable.

    A subclass of `TaskNotFoundError` so every caller that already reports an
    unresolvable target reports this too, never falling back to stock text.
    """


class TaskLayoutError(Exception):
    """The live tasks tree has a shape discovery refuses to read.

    The shared base of `DuplicateTaskSlugError` and `FileFormTaskError`, so
    every front door (`coga validate`, `coga create`, `coga bump`, launch,
    `coga status`, the runner) reports a malformed tree through one `except`
    instead of a traceback.
    """


class DuplicateTaskSlugError(TaskLayoutError):
    """Two task directories resolve to the same qualified slug.

    The qualified slug is the task's path under `tasks/` (`<dir>/<leaf>`, or
    bare `<leaf>` for a task directly under `tasks/`) and is the universal task
    reference. Because it *is* the directory path, a clash is impossible by
    construction — but discovery still fails loud if one ever appears rather
    than silently dropping a task. `coga validate` catches this and reports
    the colliding paths instead of crashing.
    """

    def __init__(self, slug: str, paths: list[Path]) -> None:
        self.slug = slug
        self.paths = paths
        listed = ", ".join(str(p) for p in paths)
        super().__init__(
            f"Duplicate task slug {slug!r}: {listed} — "
            f"a task's path under `tasks/` must be unique; rename one of them."
        )


MIGRATE_COMMAND = "coga launch bootstrap/migrate -- --apply"


class FileFormTaskError(TaskLayoutError):
    """The live tasks tree holds a loose `<slug>.md` ticket.

    Every ticket is a directory holding `ticket.md`; a loose `<slug>.md` is the
    retired single-file shape. Discovery refuses rather than guess, listing
    every offending path (relative to `tasks/`) and the fix: run the
    `bootstrap/migrate` command ticket. When the checkout sits on a `coga/*`
    ticket branch, the tree is a stale branch cut before the conversion, so the
    fix is to switch back (or bring the converted base into the branch), not
    to migrate the branch's tree.
    """

    def __init__(self, paths: list[str], *, branch: str | None = None) -> None:
        self.paths = list(paths)
        self.branch = branch
        listed = "\n".join(f"  {p}" for p in self.paths)
        if branch and branch.startswith("coga/"):
            fix = (
                f"The checkout is on ticket branch {branch!r}, cut before every "
                f"ticket became a directory. Switch back to the base branch "
                f"(`git switch <base>`) and launch again; to keep working on "
                f"the branch, bring in the converted base first: "
                f"`git switch {branch} && git rebase <base>` (or "
                f"`git merge <remote>/<base>` once its PR is pushed), then "
                f"switch back. Do not run the migration on a ticket branch."
            )
        else:
            fix = (
                f"Every ticket is a directory holding `ticket.md`. Convert them "
                f"with: {MIGRATE_COMMAND}"
            )
        super().__init__(
            f"File-form tickets found under tasks/ (a loose `<slug>.md`):\n"
            f"{listed}\n{fix}"
        )


def _current_branch(cwd: Path) -> str | None:
    """The checked-out branch at `cwd`, or None (no Git, detached, error)."""
    try:
        proc = subprocess.run(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def loose_ticket_paths(
    rel_paths: Iterable[str], *, include_parked: bool
) -> list[str]:
    """Classify file paths under `tasks/`: return the loose (file-form) tickets.

    `rel_paths` are POSIX paths relative to the tasks root — a work-tree walk
    or `git ls-tree` output. A loose ticket is a `.md` file other than
    `README.md` or `ticket.md`, whose name does not start with `_`, and which
    sits under no directory that holds a `ticket.md` (Markdown attachments of
    a task are never tickets). With `include_parked=False` every path with a
    `_`-prefixed component (`_template/`, parked trees such as `_v2/`) is
    skipped, matching discovery; with `True` those directories are classified
    too, as the migration does.

    Pure, so the three consumers — `list_tasks`, the `bootstrap/migrate`
    ticket and `git/ticket-enter`'s stale-branch check — share one rule.
    """
    paths = [PurePosixPath(p) for p in rel_paths]
    task_dirs = {
        p.parent for p in paths
        if p.name == "ticket.md" and p.parent != PurePosixPath(".")
    }
    loose: list[str] = []
    for p in paths:
        if p.suffix != ".md" or p.name in _NON_TASK_FILES or p.name.startswith("_"):
            continue
        if not include_parked and any(part.startswith("_") for part in p.parts):
            continue
        if any(parent in task_dirs for parent in p.parents):
            continue
        loose.append(p.as_posix())
    return sorted(loose)


_BOOTSTRAP_PREFIX = "bootstrap/"
SCRIPT_ENTRY_POINT = "ticket.py"


@dataclass(frozen=True)
class TaskRef:
    """A task under `coga/tasks/`: a `<slug>/` directory holding `ticket.md`.

    `path` is the task directory; `ticket_path` is its `ticket.md`, and any
    sibling file in the directory is an attachment the task owns. Addressing is
    always by `id_slug` (the directory's path under `tasks/`).
    """

    slug: str
    path: Path
    directory: str | None = None

    @property
    def id_slug(self) -> str:
        """The universal task reference — the task's path under `tasks/`.

        A task directly under `tasks/` is its bare leaf slug; a task in a
        sub-directory is `<directory>/<leaf>` (the relative path, e.g.
        `marketing/social/relaunch`) so it stays unambiguous and reads the same
        in `coga status`, Slack, and the launch arg.
        """
        if self.directory:
            return f"{self.directory}/{self.slug}"
        return self.slug

    @property
    def ticket_path(self) -> Path:
        """The task's `<dir>/ticket.md`."""
        return self.path / "ticket.md"

    @property
    def task_dir(self) -> Path:
        """The task's directory, which holds `ticket.md` and its attachments."""
        return self.path


@dataclass(frozen=True)
class BootstrapRef:
    """A package-backed bootstrap ticket under `bootstrap/<name>/`.

    Bootstrap tickets are stateless re-entry points (no status flips, no lock).
    `id_slug` matches the launch arg form so logs read naturally.
    """

    name: str
    path: Path

    @property
    def id_slug(self) -> str:
        return f"bootstrap/{self.name}"

    @property
    def ticket_path(self) -> Path:
        """A bootstrap ticket's `<dir>/ticket.md`."""
        return self.path / "ticket.md"

    @property
    def task_dir(self) -> Path:
        return self.path


TargetRef = Union[TaskRef, BootstrapRef]

# `.md` files under `tasks/` that are never a loose ticket. `ticket.md` is a
# task's own anchor (its directory is the task). `README.md` is the universal
# "docs for this directory" convention, so a task sub-directory can document
# itself the way any other directory does — plain `mkdir` + `README.md`, no
# Coga primitive invented for it (principle 3). Any other `.md` outside a task
# directory is a retired file-form ticket, which discovery refuses
# (`FileFormTaskError`).
_NON_TASK_FILES = frozenset({"ticket.md", "README.md"})


def list_tasks(cfg: Config) -> list[TaskRef]:
    """List all tasks under `coga/tasks/`.

    A task is a directory containing a `ticket.md` (`tasks/<slug>/ticket.md`),
    at any depth under `tasks/`. The task is referenced by its directory's path
    under `tasks/`, exposed as `TaskRef.id_slug`; `TaskRef.directory` is the
    relative parent path, or None at the top level. Plain sub-directories
    (those without a `ticket.md`) are recursed into. A task directory is never
    recursed into (no task inside a task). Names that start with `_` (the
    `_template/` shape, parked trees such as `_v2/`) are skipped at every
    level, and a `README.md` documents its directory (see `_NON_TASK_FILES`).

    Raises `FileFormTaskError` if the tree holds any loose `<slug>.md` ticket
    (classified by `loose_ticket_paths`), and `DuplicateTaskSlugError` if two
    tasks resolve to the same slug. Both are `TaskLayoutError`s.
    """
    tasks_root = tasks_dir(cfg)
    if not tasks_root.is_dir():
        return []
    found: dict[str, TaskRef] = {}
    candidates: list[str] = []

    def add(entry: Path) -> None:
        rel = entry.relative_to(tasks_root)
        parent = rel.parent
        directory = None if parent == Path(".") else parent.as_posix()
        ref = TaskRef(slug=entry.name, path=entry, directory=directory)
        clash = found.get(ref.id_slug)
        if clash is not None:
            raise DuplicateTaskSlugError(ref.id_slug, [clash.path, entry])
        found[ref.id_slug] = ref

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            if entry.name.startswith("_"):
                continue
            if entry.is_file() or (entry.is_symlink() and not entry.is_dir()):
                if entry.suffix == ".md":
                    candidates.append(entry.relative_to(tasks_root).as_posix())
                continue
            if not entry.is_dir():
                continue
            if (entry / "ticket.md").is_file():
                add(entry)  # a task — never recurse
            else:
                walk(entry)  # a plain sub-directory — keep descending

    walk(tasks_root)
    stray = loose_ticket_paths(candidates, include_parked=False)
    if stray:
        raise FileFormTaskError(stray, branch=_current_branch(tasks_root))
    return sorted(found.values(), key=lambda t: t.id_slug)


def is_under(directory: str | None, target: str) -> bool:
    """True if a task's `directory` is `target` itself or nested below it.

    The subtree test shared by `filter_tasks_under` (the `coga status <dir>`
    filter) and the `tasks/recurring/` split in `coga status` — `target` and
    everything under `target/`. A top-level task (`directory is None`) is under
    nothing.
    """
    if directory is None:
        return False
    return directory == target or directory.startswith(target + "/")


class UnknownDirectoryError(Exception):
    """A filter named a directory with no matching `tasks/<dir>/` on disk.

    Carries the directories that do exist so the caller can fail loud
    (principle 6) instead of rendering a silently-empty list.
    """

    def __init__(self, directory: str, available: list[str]) -> None:
        self.directory = directory
        self.available = available
        listed = ", ".join(available) if available else "(none)"
        super().__init__(
            f"Unknown directory {directory!r}. Directories under tasks/: "
            f"{listed}. Omit the directory (add --no-recurse) to list the "
            f"tasks directly under tasks/."
        )


def list_task_dirs(cfg: Config) -> list[str]:
    """List the (non-task) directories under `coga/tasks/`, at any depth.

    These are the plain directories you can filter on — every directory under
    `tasks/` that isn't itself a task (no `ticket.md`), returned as a path
    relative to `tasks/` (`marketing`, `marketing/social`). A directory exists
    because you made it (`mkdir`), so an empty one with no tasks yet is still
    listed. `_`-prefixed dirs (the `_template/` ticket shape, parked
    trees such as `_v2/`) are skipped, matching discovery.
    """
    tasks_root = tasks_dir(cfg)
    if not tasks_root.is_dir():
        return []
    dirs: list[str] = []

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir()):
            if not entry.is_dir() or entry.name.startswith("_"):
                continue
            if (entry / "ticket.md").is_file():
                continue  # a task, not a plain directory
            dirs.append(entry.relative_to(tasks_root).as_posix())
            walk(entry)

    walk(tasks_root)
    return dirs


def filter_tasks_under(
    refs: list[TaskRef], directory: str | None, cfg: Config, *, recurse: bool = True
) -> list[TaskRef]:
    """Narrow `refs` to a directory and (optionally) its sub-tree.

    Two orthogonal axes:

    - `directory` picks the directory — None for the `tasks/` root, or a path
      (`marketing`, `marketing/social`). A path that is not an existing
      directory raises `UnknownDirectoryError` — fail loud, not a silently
      empty list.
    - `recurse` picks the depth. True (default) keeps every task at or below
      that directory, nested ones included (`find <dir>`). False keeps only
      the tasks sitting directly in it, none from sub-directories (`ls <dir>`).

    So `recurse=False` with `directory=None` is "the tasks directly under
    `tasks/`" — the top-level slice that used to need a reserved `root` arg.

    Pure in-memory selection plus one `tasks/` walk; no ticket mutation, so the
    read-only contract of `coga status` holds.
    """
    if directory is None:
        if recurse:
            return refs
        return [r for r in refs if r.directory is None]
    target = directory.strip("/")
    available = list_task_dirs(cfg)
    if target not in available:
        raise UnknownDirectoryError(target, available)
    if recurse:
        return [r for r in refs if is_under(r.directory, target)]
    return [r for r in refs if r.directory == target]


def resolve_task(cfg: Config, task_arg: str) -> TaskRef:
    """Resolve a task arg to a TaskRef.

    Matches against the qualified slug (`TaskRef.id_slug`, the task's path
    under `tasks/`): a top-level task by its bare leaf (`fix-retry-logic`), a
    nested task by its path (`marketing/coga-crm`). Accepts an exact match or
    any unique prefix (`marketing/rel`), git-short-SHA-style. A nested task's
    bare leaf does not resolve. Ambiguous prefixes raise with the matching
    slugs listed.
    """
    tasks = list_tasks(cfg)
    if not tasks:
        raise TaskNotFoundError(f"No tasks found (looked for {task_arg!r})")

    exact = [t for t in tasks if t.id_slug == task_arg]
    if exact:
        return exact[0]

    matches = [t for t in tasks if t.id_slug.startswith(task_arg)]
    if not matches:
        raise TaskNotFoundError(f"No task matches {task_arg!r}")
    if len(matches) > 1:
        slugs = ", ".join(t.id_slug for t in matches)
        raise TaskNotFoundError(
            f"Ambiguous task ref {task_arg!r}: matches {slugs}. "
            f"Use a longer prefix to disambiguate."
        )
    return matches[0]


def resolve_bootstrap(cfg: Config, name: str) -> BootstrapRef:
    """Resolve a bootstrap ticket by name (e.g. "ticket" or "bootstrap/ticket").

    Local-first, mirroring skills/contexts/workflows: a repo-local
    `coga/bootstrap/<name>/ticket.md` overrides the package resource. That is
    the seam that makes command tickets user-authorable — a repo mints a new
    stateless launch target (and, with an `[aliases]` line, a new `coga <verb>`)
    by dropping a ticket there, with no core change.
    """
    if name.startswith(_BOOTSTRAP_PREFIX):
        name = name[len(_BOOTSTRAP_PREFIX):]
    candidates = bootstrap_resolution_paths(cfg, name)
    local, bundled = candidates
    try:
        if local_definition_entry(
            local / "ticket.md", kind="bootstrap ticket", owner=local,
        ):
            packaged_script = bundled / SCRIPT_ENTRY_POINT
            if packaged_script.is_file():
                local_script = local / SCRIPT_ENTRY_POINT
                try:
                    if not local_script.is_file():
                        raise FileNotFoundError(local_script)
                    with local_script.open("rb"):
                        pass
                except OSError as exc:
                    raise BootstrapOverrideError(
                        f"Local bootstrap override {local} requires a readable "
                        f"{SCRIPT_ENTRY_POINT}. Restore the packaged script entry "
                        f"from {packaged_script} or remove the override."
                    ) from exc
            return BootstrapRef(name=name, path=local)
    except LocalOverrideError as exc:
        raise BootstrapOverrideError(str(exc)) from exc
    if (bundled / "ticket.md").is_file():
        return BootstrapRef(name=name, path=bundled)
    checked = ", ".join(str(path / "ticket.md") for path in candidates)
    raise TaskNotFoundError(
        f"No bootstrap ticket `bootstrap/{name}` found. Checked: {checked}."
    )


def resolve_target(cfg: Config, arg: str) -> TargetRef:
    """Resolve a target arg to either a task slug or a bootstrap ticket."""
    if arg.startswith(_BOOTSTRAP_PREFIX):
        return resolve_bootstrap(cfg, arg)
    return resolve_task(cfg, arg)


def read_ticket(ref: TargetRef) -> Ticket:
    return Ticket.read(ref.ticket_path)


__all__ = [
    "TaskRef",
    "BootstrapRef",
    "TargetRef",
    "TaskNotFoundError",
    "BootstrapOverrideError",
    "TaskLayoutError",
    "DuplicateTaskSlugError",
    "FileFormTaskError",
    "MIGRATE_COMMAND",
    "loose_ticket_paths",
    "UnknownDirectoryError",
    "is_under",
    "list_tasks",
    "list_task_dirs",
    "filter_tasks_under",
    "resolve_task",
    "resolve_bootstrap",
    "resolve_target",
    "read_ticket",
]
