"""Canonical paths inside a Coga repo's `coga/`."""

from __future__ import annotations

from contextlib import suppress
import difflib
import errno
from importlib.resources import files
import os
from pathlib import Path
import stat

from coga.config import Config, find_checkout_root, require_context_artifact
from coga.workflow import Workflow, WorkflowError, WorkflowNotFoundError


_REMOVED_BUNDLED_SKILL_MESSAGES = {
    "coga/megalaunch/run": (
        "megalaunch is now on-demand only; delete "
        "`coga/recurring/megalaunch/` and `coga/workflows/megalaunch/`"
    ),
}


class PackagedResourceMissing(RuntimeError):
    """A packaged `coga/resources/` file could not be read at runtime.

    Normally impossible — these ship in the wheel — but the read is lazy, so a
    long-running process (a `coga megalaunch` sweep, a `coga launch`
    supervisor) reads them long after import. Reinstalling or upgrading the
    CLI underneath that process swaps the files out from under it, and an
    editable reinstall removes them from `site-packages` entirely. Raised
    instead of letting a bare `FileNotFoundError` unwind so the caller can
    report it against the one task it hit and keep going.
    """


def read_packaged_resource(name: str) -> str:
    """Read a top-level `coga/resources/` file, failing loud but catchably."""
    try:
        return files("coga.resources").joinpath(name).read_text(encoding="utf-8")
    except OSError as exc:
        raise PackagedResourceMissing(
            f"{name} is missing from the installed Coga package "
            "(reinstall or upgrade `coga`); if a sweep is running, its CLI "
            "was replaced mid-run — rerun it"
        ) from exc


def packaged_template_path(*parts: str) -> Path:
    """Path to a packaged template resource inside the installed coga package."""
    return Path(files("coga.resources").joinpath("templates", "coga", *parts))


def workflow_path(cfg: Config, name: str) -> Path:
    return cfg.repo_root / "workflows" / f"{name}.md"


def bootstrap_workflow_path(cfg: Config, name: str) -> Path:
    return packaged_template_path("bootstrap", "workflows", f"{name}.md")


def resolve_workflow_path(cfg: Config, name: str) -> Path:
    """Resolve a workflow ref from local workflows first, then bundled bootstrap.

    Mirrors `resolve_skill_path` / `resolve_context_path`: a repo's own
    `workflows/<name>.md` overrides a package-backed
    `bootstrap/workflows/<name>.md`. Unlike those resolvers this returns a
    `Path` rather than `None` when neither exists — it falls back to the local
    path so a caller's `Workflow.load(...)` raises a not-found error naming the
    conventional `workflows/` location. Callers resolving a user-supplied name
    use `load_workflow`, which turns that error into a one-line diagnosis.
    """
    local = workflow_path(cfg, name)
    for candidate in (local, bootstrap_workflow_path(cfg, name)):
        try:
            candidate.lstat()
        except FileNotFoundError:
            # Windows reports a non-directory ancestor as ENOENT, whereas
            # POSIX reports ENOTDIR. It is an invalid override, not absence.
            if os.name == "nt":
                for parent in candidate.parents:
                    if parent.exists() and not parent.is_dir():
                        exc = NotADirectoryError(
                            errno.ENOTDIR, "Not a directory", str(parent),
                        )
                        raise WorkflowError(
                            f"Cannot inspect workflow {candidate}: {exc}"
                        ) from exc
            continue
        except OSError as exc:
            raise WorkflowError(f"Cannot inspect workflow {candidate}: {exc}") from exc
        # Existing entries, including directories and broken links, must be
        # diagnosed by the loader rather than silently selecting other text.
        return candidate
    return local


def _workflow_names_under(root: Path) -> set[str]:
    """Workflow refs (`<dir>/<name>`, no `.md`) defined under one root.

    Underscore-prefixed entries, such as the `_template.md` authoring
    starter, are not workflows anyone should be pointed at.
    """
    try:
        entries = list(root.rglob("*.md"))
    except OSError:
        return set()
    refs = set()
    for entry in entries:
        rel = entry.relative_to(root).with_suffix("")
        with suppress(OSError):
            if entry.is_file() and not any(part.startswith("_") for part in rel.parts):
                refs.add(rel.as_posix())
    return refs


def _known_workflow_names(cfg: Config) -> list[str]:
    """Every workflow ref resolvable locally or from the bundled set, sorted."""
    local_root = cfg.repo_root / "workflows"
    bundled_root = packaged_template_path("bootstrap", "workflows")
    return sorted(_workflow_names_under(local_root) | _workflow_names_under(bundled_root))


def _workflow_not_found_message(cfg: Config, name: str) -> str:
    """One-line diagnosis for a workflow ref that resolves to no definition.

    A ref naming a workflow directory (`code`) lists the workflows inside it;
    otherwise close matches across local and bundled workflows are offered.
    """
    known = _known_workflow_names(cfg)
    group = name.strip("/")
    members = [ref for ref in known if group and ref.startswith(f"{group}/")]
    if members:
        return (
            f"Workflow not found: {name!r} is a workflow group; use one of: "
            + ", ".join(members)
        )
    message = (
        f"Workflow not found: {name!r} "
        f"(no {workflow_path(cfg, name)} and no bundled definition)"
    )
    matches = difflib.get_close_matches(name, known, n=3, cutoff=0.6)
    if matches:
        message += "; did you mean: " + ", ".join(matches) + "?"
    return message


def load_workflow(cfg: Config, name: str) -> Workflow:
    """Load a workflow by ref, local-first, with a readable not-found error.

    Raises `WorkflowNotFoundError` with suggestions when neither definition
    exists. Invalid or unreadable definitions retain their original errors.
    """
    path = resolve_workflow_path(cfg, name)
    try:
        return Workflow.load(path)
    except WorkflowNotFoundError as exc:
        message = _workflow_not_found_message(cfg, name)
        raise WorkflowNotFoundError(message.replace("\r", r"\r").replace("\n", r"\n")) from exc


def skills_root(cfg: Config) -> Path:
    """The project-local skills tree, ``<coga root>/skills``."""
    return cfg.repo_root / "skills"


def bundled_skills_root(cfg: Config) -> Path:
    """The package's bundled skills tree, ``bootstrap/skills``."""
    return packaged_template_path("bootstrap", "skills")


def skill_path(cfg: Config, ref: str) -> Path:
    return cfg.repo_root / "skills" / ref / "SKILL.md"


def skill_dir(cfg: Config, ref: str) -> Path:
    return cfg.repo_root / "skills" / ref


def bootstrap_skill_path(cfg: Config, ref: str) -> Path:
    return packaged_template_path("bootstrap", "skills", *ref.split("/"), "SKILL.md")


def bootstrap_skill_dir(cfg: Config, ref: str) -> Path:
    return packaged_template_path("bootstrap", "skills", *ref.split("/"))


def resolve_skill_library(coga_os: Path | None, ref: str) -> Path:
    """Directory of a skill ref, local-first, as a whole directory.

    Returns `<coga_os>/skills/<ref>` when it exists (or is a link), else the
    packaged `bootstrap/skills/<ref>`. `coga_os=None` selects the packaged
    directory. The ref need not be a skill: `git/_lib` has no `SKILL.md` and
    holds the Python helpers the Git step scripts import. Raises
    `FileNotFoundError` when the chosen directory is missing.
    """
    parts = ref.split("/")
    if any(part in {"", ".", ".."} for part in parts) or "\\" in ref or ":" in ref:
        raise ValueError(f"Invalid skill ref {ref!r}")
    chosen = packaged_template_path("bootstrap", "skills", *parts)
    if coga_os is not None:
        local = coga_os / "skills" / Path(*parts)
        if local.exists() or local.is_symlink():
            chosen = local
    if not chosen.is_dir():
        raise FileNotFoundError(f"skill directory {chosen} is missing")
    return chosen


def script_skill_library(ref: str) -> Path:
    """`resolve_skill_library` for a packaged or local script's own process.

    The Coga OS root is `COGA_COGA_OS_ROOT` when the launch exported it, else
    the one discovered from the working directory; with neither, the
    packaged directory.
    """
    root_env = os.environ.get("COGA_COGA_OS_ROOT")
    coga_os: Path | None
    if root_env:
        coga_os = Path(root_env)
    else:
        from coga.task_env import discover_coga_os_root

        coga_os = discover_coga_os_root(Path.cwd())
    return resolve_skill_library(coga_os, ref)


class LocalOverrideError(ValueError):
    """A repo-local definition exists for a ref but cannot be used.

    Resolution is by artifact: an override that is present but malformed (a
    directory where a file belongs, a dangling link, supporting files with no
    definition) fails visibly. Selecting the packaged text instead would
    silently discard the repo's deliberate choice.
    """


# Runtime caches that never make a directory a definition override.
IGNORABLE_OVERRIDE_ENTRIES = frozenset({"__pycache__", ".DS_Store"})


def local_definition_entry(
    definition: Path, *, kind: str, owner: Path | None = None,
) -> bool:
    """Whether a local definition file selects the local artifact.

    False when nothing local exists for the ref; True when the definition file
    is present (a regular file or a link to one). Raises `LocalOverrideError`
    when the local artifact exists but is unusable: the entry is not a regular
    file, is a dangling link, or `owner` (the override directory) holds
    supporting files without the definition. A directory holding only nested
    refs (a namespace) is not an override.
    """
    try:
        mode = definition.lstat().st_mode
    except FileNotFoundError:
        mode = None
    except OSError as exc:
        raise LocalOverrideError(
            f"local {kind} override {definition} cannot be inspected: {exc}"
        ) from exc
    if mode is not None:
        if stat.S_ISLNK(mode) and not definition.is_file():
            raise LocalOverrideError(
                f"local {kind} override {definition} is a link to no regular "
                "file; repair or remove it to use the packaged copy"
            )
        if not (stat.S_ISLNK(mode) or stat.S_ISREG(mode)):
            raise LocalOverrideError(
                f"local {kind} override {definition} is not a regular file; "
                "repair or remove it to use the packaged copy"
            )
        return True
    if owner is not None:
        if (owner.exists() or owner.is_symlink()) and not owner.is_dir():
            raise LocalOverrideError(f"local {kind} override {owner} is not a directory")
        try:
            stray = sorted(
                child.name
                for child in owner.iterdir()
                if child.name not in IGNORABLE_OVERRIDE_ENTRIES
                and not (child.is_dir() and any(child.rglob(definition.name)))
            ) if owner.is_dir() else []
        except OSError as exc:
            raise LocalOverrideError(
                f"local {kind} override {owner} cannot be inspected: {exc}"
            ) from exc
        if stray:
            raise LocalOverrideError(
                f"local {kind} override {owner} has supporting files "
                f"({', '.join(stray)}) but no {definition.name}; restore the "
                "definition or remove the incomplete override"
            )
    return False


def resolve_skill_path(cfg: Config, ref: str) -> Path | None:
    """Resolve a skill ref from local skills first, then bundled bootstrap skills.

    A local skill owns its whole directory; an unusable local override raises
    `LocalOverrideError` instead of falling through to the packaged skill.
    """
    local = skill_path(cfg, ref)
    if local_definition_entry(local, kind="skill", owner=local.parent):
        return local
    bundled = bootstrap_skill_path(cfg, ref)
    if bundled.is_file():
        return bundled
    return None


def skill_unresolved(cfg: Config, ref: str) -> bool:
    """True when a skill ref selects no usable definition.

    An invalid local override counts as unresolved (never as the packaged
    copy); `missing_skill_message` then names the override problem.
    """
    try:
        return resolve_skill_path(cfg, ref) is None
    except LocalOverrideError:
        return True


def skill_resolution_paths(cfg: Config, ref: str) -> tuple[Path, Path]:
    return (skill_path(cfg, ref), bootstrap_skill_path(cfg, ref))


def missing_skill_message(cfg: Config, ref: str, *, source: str) -> str:
    """Describe an unresolved skill, including known package migrations."""
    local = skill_path(cfg, ref)
    try:
        local_definition_entry(local, kind="skill", owner=local.parent)
    except LocalOverrideError as exc:
        return f"{source} references skill {ref!r}, but {exc}."
    migration = _REMOVED_BUNDLED_SKILL_MESSAGES.get(ref)
    if migration is not None:
        return f"{source} references removed bundled skill {ref!r}: {migration}."
    checked = ", ".join(str(path) for path in skill_resolution_paths(cfg, ref))
    return (
        f"{source} references skill {ref!r}, but no skill file exists for it. "
        f"Checked: {checked}."
    )


def context_path(cfg: Config, ref: str) -> Path:
    return cfg.contexts_root / ref / "SKILL.md"


def bootstrap_context_path(cfg: Config, ref: str) -> Path:
    return packaged_template_path("bootstrap", "contexts", *ref.split("/"), "SKILL.md")


def bootstrap_context_dir(cfg: Config, ref: str) -> Path:
    return packaged_template_path("bootstrap", "contexts", *ref.split("/"))


def resolve_context_path(cfg: Config, ref: str) -> Path | None:
    """Resolve a context ref from local contexts first, then bundled bootstrap contexts."""
    local = context_path(cfg, ref)
    require_context_artifact(
        cfg.contexts_root, local, checkout=find_checkout_root(cfg.repo_root),
    )
    if local.is_file():
        return local
    bundled = bootstrap_context_path(cfg, ref)
    if bundled.is_file():
        return bundled
    return None


def context_resolution_paths(cfg: Config, ref: str) -> tuple[Path, Path]:
    return (context_path(cfg, ref), bootstrap_context_path(cfg, ref))


def recurring_dir(cfg: Config) -> Path:
    return cfg.repo_root / "recurring"


def repo_context_path(cfg: Config) -> Path:
    return cfg.repo_root / "context.md"


def log_path(cfg: Config) -> Path:
    """The legacy shared audit log, never a prompt layer.

    Frozen: no command appends to it any more. Readers still collate its
    legacy lines until the log migration folds them into per-file logs. A
    live ticket's events go to its own `events.log`, and events with no
    ticket go to the session log (`session_log_path`). `coga.logfile` owns
    event IO; the trim-log ticket owns retention of this file.
    """
    return cfg.repo_root / "log.md"


def tasks_dir(cfg: Config) -> Path:
    return cfg.repo_root / "tasks"


TICKET_LOG_NAME = "events.log"
"""A ticket's own append-only event log, beside its `ticket.md`."""


def ticket_log_path(task_dir: Path) -> Path:
    """The `events.log` of the ticket whose directory is `task_dir`."""
    return task_dir / TICKET_LOG_NAME


def logs_dir(cfg: Config) -> Path:
    """`coga/log/`: session logs and `retired/` ticket logs."""
    return cfg.repo_root / "log"


def session_log_path(cfg: Config) -> Path:
    """`coga/log/<session-id>.log`: this session's events with no ticket."""
    from coga.session import session_id

    return logs_dir(cfg) / f"{session_id(cfg)}.log"


def retired_log_path(cfg: Config, ref: str) -> Path:
    """Where a deleted ticket's log is kept: `coga/log/retired/<ref>.log`.

    A slash-qualified ref makes subdirectories.
    """
    return logs_dir(cfg) / "retired" / f"{ref}.log"


def bootstrap_dir(cfg: Config) -> Path:
    return packaged_template_path("bootstrap")


def bootstrap_path(cfg: Config, name: str) -> Path:
    return packaged_template_path("bootstrap", name)


def local_bootstrap_path(cfg: Config, name: str) -> Path:
    """A repo-local bootstrap ticket directory (`coga/bootstrap/<name>/`)."""
    return cfg.repo_root / "bootstrap" / name


def bootstrap_resolution_paths(cfg: Config, name: str) -> tuple[Path, Path]:
    """Local-first candidates for a bootstrap ticket, mirroring skills/contexts."""
    return (local_bootstrap_path(cfg, name), bootstrap_path(cfg, name))


__all__ = [
    "packaged_template_path",
    "workflow_path",
    "bootstrap_workflow_path",
    "resolve_workflow_path",
    "load_workflow",
    "skill_path",
    "skill_dir",
    "bootstrap_skill_path",
    "bootstrap_skill_dir",
    "resolve_skill_path",
    "LocalOverrideError",
    "skill_unresolved",
    "local_definition_entry",
    "skill_resolution_paths",
    "missing_skill_message",
    "context_path",
    "bootstrap_context_path",
    "bootstrap_context_dir",
    "resolve_context_path",
    "context_resolution_paths",
    "recurring_dir",
    "repo_context_path",
    "log_path",
    "TICKET_LOG_NAME",
    "ticket_log_path",
    "logs_dir",
    "retired_log_path",
    "tasks_dir",
    "bootstrap_dir",
    "bootstrap_path",
    "local_bootstrap_path",
    "bootstrap_resolution_paths",
]


def symlink_component(path: Path) -> Path | None:
    """Return a symlink in this lexical path, including broken links."""
    return next((part for part in (path, *path.parents) if part.is_symlink()), None)
