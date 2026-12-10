"""Deterministic repo validation — the engine behind the dream/drift skill.

Exposed as `coga validate` (see `coga.commands.validate`); also runnable
directly as a module:

    coga validate [--json] [--task <slug>] [--fix] [--max-blackboard-kb N] [--check-slack]
    python -m coga.validate [--json] [--task <slug>] [--fix] [--max-blackboard-kb N] [--check-slack]

Two entry points:
- `run(cfg, ...)` — whole-repo sweep (every task under `coga/tasks/`).
- `validate_task(cfg, slug, ...)` — single task. Used by the `--task` flag
  and by every Coga-owned command that mutates a task file.

Per-task primitives:
- `validate_task_dir(cfg, ref)` — file presence + frontmatter schema check.
- `validate_ticket_frontmatter(cfg, task_label, ticket)` — schema only.

Checks (whole-repo):
- Task dirs have a single ticket.md (with exactly one blackboard fence).
- A reserved ticket.py entry point compiles as Python — on a task, and on a
  recurring template, which copies its own into every period task.
- ticket.md parses as YAML frontmatter + body.
- Frontmatter has the canonical key set with the right shapes.
- contexts / skills / workflow step skills resolve to real files.
- Live frozen workflows load, and skill-less steps retain inline instructions.
- step is consistent with workflow shape and status.
- Blackboard files are not large enough to bloat composed prompts.
- Draft blackboards do not still carry prelaunch authoring notes.
- Live tickets say something: an empty `## Description` is a title-only stub.
- Assignees referenced in tickets exist in coga.toml.
- No two tasks in one directory claim the same `<n>-` drain position.
- Skill scripts that declare a `#!` shebang carry the executable bit.
- Orphan launch scratch (removed by repo-wide `--fix`) and retired state areas.
- (Opt-in) Slack webhook reachability via an empty-text probe.
- (Opt-in) Git/GitHub auth readiness via `git`/`gh` preflight probes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


from coga import run_state
from coga.aliases import split_alias
from coga.atomicio import atomic_write_text
from coga.compose import _extract_section
from coga.blackboard import (
    BLACKBOARD_WARN_BYTES,
    blackboard_size_warning,
    prelaunch_blackboard_synthesis_reason,
    render_blackboard,
)
from coga.config import (
    Config,
    ConfigError,
    SecretError,
    load_config,
    parse_inline_secrets,
)
from coga.launch_script import SCRIPT_ENTRY_POINT, resolve_step_script, script_entry_point
from coga.lifecycle import (
    MAIN_AGENT_REQUIRED_STATUSES,
    TERMINAL_STATUSES,
    VALID_STATUSES,
)
from coga.taskfile import (
    BLACKBOARD_FENCE,
    TaskFileError,
    fence_count,
    split_body,
    uncomposed_body_message,
)
from coga.period_state import read_snapshot, stale_keys
from coga.paths import (
    TICKET_LOG_NAME,
    ticket_log_path,
    context_resolution_paths,
    missing_skill_message,
    recurring_dir,
    resolve_context_path,
    resolve_skill_path,
    skill_unresolved,
    load_workflow,
    bundled_skills_root,
    skills_root,
)
from coga.service_order import leading_number
from coga.slack_response import (
    SLACK_TRANSPORT_ERRORS,
    classify_slack_response,
    format_slack_request_error,
)
from coga.tasks import (
    DuplicateTaskSlugError,
    FileFormTaskError,
    TaskLayoutError,
    TaskNotFoundError,
    TaskRef,
    list_tasks,
    resolve_bootstrap,
    resolve_task,
)
from coga.ticket import (
    CREATED_FORMAT,
    REJECTED_TICKET_KEYS,
    Ticket,
    TicketError,
    parse_created,
)
from coga.step_gate import known_gate_tokens
from coga.workflow import (
    VALID_ASSIGNEE_ROLES,
    Workflow,
    WorkflowError,
    WorkflowNotFoundError,
)

# Canonical ticket frontmatter schema. Identity is the task's path, routing is
# the frozen workflow step's role, so neither is duplicated here.
REQUIRED_TASK_KEYS: tuple[str, ...] = (
    "title",
    "status",
    "owner",
    "workflow",
)
# Optional keys that may appear in addition to the required set. `contexts`,
# `skills`, and `secrets` are declarations: absence means empty, so an empty
# list is simply not written. `agent` is the optional main-agent choice, which
# activation makes mandatory (see `_check_main_agent`).
OPTIONAL_TASK_KEYS: frozenset[str] = frozenset(
    {
        "step",
        "agent",
        "contexts",
        "skills",
        "secrets",
        "delegate",
        "created",
    }
)
_NON_EMPTY_STRING_KEYS: tuple[str, ...] = (
    "title",
    "owner",
    "agent",
)
_LIVE_WORKFLOW_STATUSES: frozenset[str] = frozenset(
    {"active", "blocked", "paused"}
)


@dataclass
class Issue:
    kind: str            # "missing-file", "broken-ref", ...
    task: str            # "id-slug"
    message: str
    severity: str = "warn"  # "warn" | "error"


@dataclass
class Fix:
    kind: str
    task: str
    message: str
    path: str


@dataclass
class Report:
    generated_at: str
    issues: list[Issue] = field(default_factory=list)
    fixes: list[Fix] = field(default_factory=list)
    ok_count: int = 0


# --- engine -------------------------------------------------------------------


def _duplicate_slug_issue(exc: DuplicateTaskSlugError) -> Issue:
    """Render a discovery-breaking slug collision as a report issue.

    Discovery raises on duplicate leaf names (every command needs unambiguous
    bare-slug resolution); validate is the one consumer that catches the error
    so it can report the colliding paths legibly instead of crashing.
    """
    paths = ", ".join(str(p) for p in exc.paths)
    return Issue(
        kind="duplicate-slug",
        task=exc.slug,
        message=f"duplicate task slug across {paths} — rename one directory",
        severity="error",
    )


def _loose_ticket_issue(exc: FileFormTaskError) -> Issue:
    """Render a tree holding loose `<slug>.md` tickets as one report issue.

    Discovery refuses the retired single-file shape; validate reports the
    refusal (every offending path plus the fix) instead of crashing.
    """
    return Issue(
        kind="file-form-ticket",
        task="(tasks)",
        message=str(exc),
        severity="error",
    )


def _layout_issue(exc: TaskLayoutError) -> Issue:
    if isinstance(exc, FileFormTaskError):
        return _loose_ticket_issue(exc)
    assert isinstance(exc, DuplicateTaskSlugError)
    return _duplicate_slug_issue(exc)


def _missing_user_issue(cfg: Config) -> Issue | None:
    """Point a user-less clone at its machine-local setup without blocking reads."""
    if cfg.current_user:
        return None
    return Issue(
        kind="missing-user",
        task="(config)",
        message=(
            "no `user` set in coga.local.toml — read-only commands work, "
            "but anything that creates or moves work will fail; add "
            '`user = "<name>"` (the file is gitignored, so every clone '
            "sets its own)"
        ),
        severity="warn",
    )


def run(
    cfg: Config,
    max_blackboard_bytes: int = BLACKBOARD_WARN_BYTES,
    check_slack: bool = False,
    fix: bool = False,
) -> Report:
    report = Report(generated_at=_now_iso())
    if cfg.obsolete_git_config:
        report.issues.append(Issue(
            kind="obsolete-key", task="(config)",
            message="Remove the obsolete [git] table",
            severity="warn",
        ))


    # `coga validate` loads config with `require_user=False` so a teammate's
    # fresh clone (no gitignored `coga.local.toml` yet) can run diagnostics at
    # all — so the missing name must surface here as a finding instead of
    # silently validating clean.
    missing_user = _missing_user_issue(cfg)
    if missing_user is not None:
        report.issues.append(missing_user)
    important_webhook = _important_webhook_issue(cfg)
    if important_webhook is not None:
        report.issues.append(important_webhook)

    try:
        refs = list_tasks(cfg)
    except TaskLayoutError as exc:
        report.issues.append(_layout_issue(exc))
        return report

    if fix:
        report.fixes.extend(apply_safe_fixes(cfg, only=refs))
    if check_slack:
        report.issues.extend(_notification_issues(cfg))


    for ref in refs:
        report.issues.extend(
            _check_one_task(
                cfg,
                ref,
                max_blackboard_bytes=max_blackboard_bytes,
            )
        )

    report.issues.extend(_check_task_numbering(refs))
    report.issues.extend(_check_recurring_templates(cfg))
    report.issues.extend(_check_shebang_executables(cfg))
    report.issues.extend(_check_retired_resources_dir(cfg))
    _check_run_state(cfg, report, fix=fix)

    report.ok_count = _ok_count(refs, report.issues)
    return report


def _check_run_state(cfg: Config, report: Report, *, fix: bool) -> None:
    """Check the current launch scratch and report the retired areas read-only."""
    try:
        if fix:
            swept = run_state.sweep_orphans(cfg)
            report.fixes.extend(
                Fix(kind="orphan-tmp", task="(state)", message="removed orphan launch tmp",
                    path=str(orphan.path))
                for orphan in swept.removed
            )
            report.issues.extend(
                Issue(kind="orphan-tmp", task="(state)", message=failure, severity="warn")
                for failure in swept.failures
            )
        else:
            report.issues.extend(
                Issue(
                    kind="orphan-tmp", task="(state)",
                    message=(
                        f"launch tmp {orphan.path} has no live launch; "
                        "`coga validate --fix` removes it"
                    ),
                )
                for orphan in run_state.find_orphans(cfg)
            )
    except run_state.RunStateError as exc:
        report.issues.append(Issue(kind="launch-work-dir", task="(state)", message=str(exc)))


def validate_task(
    cfg: Config,
    slug: str,
    *,
    fix: bool = False,
    max_blackboard_bytes: int = BLACKBOARD_WARN_BYTES,
) -> Report:
    """Validate exactly one task directory. Used by `coga validate --task`
    and by every Coga-owned command that mutates a task file."""
    report = Report(generated_at=_now_iso())
    missing_user = _missing_user_issue(cfg)
    if missing_user is not None:
        report.issues.append(missing_user)
    important_webhook = _important_webhook_issue(cfg)
    if important_webhook is not None:
        report.issues.append(important_webhook)
    try:
        ref = resolve_task(cfg, slug)
    except TaskLayoutError as exc:
        report.issues.append(_layout_issue(exc))
        return report
    except TaskNotFoundError as exc:
        report.issues.append(Issue(
            kind="unknown-task",
            task=slug,
            message=str(exc),
            severity="error",
        ))
        return report

    if fix:
        report.fixes.extend(apply_safe_fixes(cfg, only=[ref]))

    report.issues.extend(
        _check_one_task(
            cfg,
            ref,
            max_blackboard_bytes=max_blackboard_bytes,
        )
    )
    report.ok_count = _ok_count([ref], report.issues)
    return report


def validate_task_dir(
    cfg: Config,
    ref: TaskRef,
    *,
    ticket_override: Ticket | None = None,
) -> list[Issue]:
    """File-presence + frontmatter schema check for one task directory.

    ``ticket_override`` validates
    a prospective in-memory edit against the task's existing files, allowing a
    caller to reject an invalid transition before it writes terminal state.
    """
    return _check_one_task(
        cfg,
        ref,
        max_blackboard_bytes=BLACKBOARD_WARN_BYTES,
        ticket_override=ticket_override,
    )


def validate_ticket_frontmatter(
    cfg: Config, task_label: str, ticket: Ticket
) -> list[Issue]:
    """Strict canonical-schema check for one ticket's frontmatter only."""
    return list(_check_frontmatter_schema(cfg, task_label, ticket))


def format_task_issues(issues: Iterable[Issue]) -> str:
    """Render issues for stderr / exception messages."""
    return "\n".join(
        f"[{i.severity.upper()}] {i.task}: {i.kind} — {i.message}" for i in issues
    )


class TaskValidationError(RuntimeError):
    """Raised by `assert_task_valid` when a post-edit check finds errors."""

    def __init__(self, issues: list[Issue], *, action: str):
        self.issues = issues
        self.action = action
        super().__init__(
            f"task validation failed after {action}:\n{format_task_issues(issues)}"
        )


def assert_task_valid(
    cfg: Config,
    ref: TaskRef,
    *,
    action: str,
    ticket_override: Ticket | None = None,
) -> None:
    """Re-validate a task after an edit. Raise TaskValidationError on errors.

    Called by every Coga-owned command that mutates a task file, so a bad
    write is surfaced at the edge of the edit instead of later at launch /
    Dream time. Warnings are not fatal.
    """
    issues = validate_task_dir(cfg, ref, ticket_override=ticket_override)
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        raise TaskValidationError(errors, action=action)


# --- per-task checks ----------------------------------------------------------


def _check_one_task(
    cfg: Config,
    ref: TaskRef,
    *,
    max_blackboard_bytes: int,
    ticket_override: Ticket | None = None,
) -> list[Issue]:
    out: list[Issue] = []
    task_label = ref.id_slug

    # Required file: ticket.md (which carries the body and the blackboard
    # region). The ticket's events go to the CLI-written `events.log` beside it.
    if not (ref.ticket_path).is_file():
        out.append(Issue(
            kind="missing-file",
            task=task_label,
            message="missing ticket.md",
            severity="error",
        ))
        return out

    events = ticket_log_path(ref.path)
    if events.is_symlink() or (events.exists() and not events.is_file()):
        out.append(Issue(
            kind="ticket-log",
            task=task_label,
            message=f"{TICKET_LOG_NAME} is a link or not a regular file; Coga "
                    "refuses to write it and readers skip it. Replace it with "
                    "the regular file it points to",
            severity="error",
        ))

    out.extend(_check_script_entry_point(ref))

    warning = blackboard_size_warning(
        ref.ticket_path,
        max_bytes=max_blackboard_bytes,
    )
    if warning:
        out.append(Issue(
            kind="large-blackboard",
            task=task_label,
            message=warning,
            severity="warn",
        ))

    if ticket_override is None:
        try:
            ticket = Ticket.read(ref.ticket_path)
        except TicketError as exc:
            out.append(Issue(
                kind="bad-frontmatter",
                task=task_label,
                message=str(exc),
                severity="error",
            ))
            return out
    else:
        ticket = ticket_override

    # Exactly one blackboard fence: the single-file format splits body from
    # blackboard on it, so zero or many is a structural error.
    fences = fence_count(ticket.body)
    if fences != 1:
        out.append(Issue(
            kind="blackboard-fence",
            task=task_label,
            message=(
                f"ticket.md must contain exactly one blackboard fence "
                f"({BLACKBOARD_FENCE!r}); found {fences}"
            ),
            severity="error",
        ))

    out.extend(_check_frontmatter_schema(cfg, task_label, ticket))
    out.extend(_check_task_delegate(cfg, ref, ticket))
    out.extend(_check_secrets(cfg, task_label, ticket))

    out.extend(_check_operator(cfg, ref, ticket))

    out.extend(_check_refs(cfg, task_label, ticket))
    out.extend(_check_workflow_shape(cfg, task_label, ticket))

    if ticket.status == "draft" and fences == 1:
        reason = prelaunch_blackboard_synthesis_reason(
            ref.ticket_path, blackboard_required=False
        )
        if reason is not None:
            out.append(Issue(
                kind="unsynthesized-draft-blackboard",
                task=task_label,
                message=(
                    "draft blackboard has pre-launch authoring notes "
                    f"({reason}); synthesize durable content into the ticket "
                    "body or move intentional launch notes under "
                    "`## Production notes` before activation"
                ),
                severity="error",
            ))

    # A title-only ticket: the body says nothing, so the intent lives only
    # with its author and nothing downstream (launch, Dream) can act on it. Terminal tickets are history, not capture debt, so they
    # are exempt. A warning, not an error: `coga create` without
    # `--description` legitimately produces this shape, and `assert_task_valid`
    # runs on every mutating command. A bare capture belongs in a parked
    # (`_`-prefixed) directory, which discovery never reaches (`coga/tickets`).
    if fences == 1 and ticket.status not in TERMINAL_STATUSES:
        above, _ = split_body(ticket.body, blackboard_required=False)
        # Preamble prose and extra sections can hold the missing write-up.
        # Name the relocation repair instead of asking the author to recreate
        # intent that is already on disk with an empty-description warning.
        uncomposed = uncomposed_body_message(above)
        if not uncomposed and not _extract_section(above, "Description"):
            out.append(Issue(
                kind="empty-description",
                task=task_label,
                message=(
                    "`## Description` is empty — a title-only ticket whose "
                    "intent is unrecoverable from the repo; write the "
                    "description down, or cancel with a recorded reason when "
                    "the author confirms it is lost. Do not cancel it just to "
                    "clear this warning"
                ),
                severity="warn",
            ))
        if uncomposed:
            out.append(Issue(
                kind="uncomposed-section",
                task=task_label,
                message=uncomposed,
                severity="warn",
            ))

    # A `done` period task whose declared state keys still match their
    # create-time snapshot finished without advancing its cursor — the next
    # firing will redo the same range. Surface it here so a stuck cursor is
    # visible without waiting for that duplicate run. Only `done` tasks qualify:
    # an unfinished run legitimately hasn't recorded state yet.
    if ticket.status == "done":
        snapshot = read_snapshot(ref.path)
        if snapshot is not None:
            stale = stale_keys(cfg, snapshot)
            if stale:
                out.append(Issue(
                    kind="recurring-state-stuck",
                    task=task_label,
                    message=(
                        f"finished without advancing declared state key(s) "
                        f"{', '.join(stale)} in {snapshot.parent}'s blackboard"
                    ),
                    severity="warn",
                ))

    return out


def _check_script_entry_point(ref: TaskRef) -> list[Issue]:
    """Report a reserved ``ticket.py`` that Python cannot execute.

    The filename changes launch behavior, so a broken file must fail loud at
    validation time. Other Python attachments are ordinary ticket files and
    deliberately remain outside this check.
    """

    return _check_entry_point_dir(ref.task_dir, ref.id_slug)


def _check_task_delegate(
    cfg: Config, ref: TaskRef, ticket: Ticket
) -> list[Issue]:
    """Validate the frozen dispatch snapshot on a recurring period task."""
    if "delegate" not in ticket.frontmatter:
        return []
    value = ticket.frontmatter["delegate"]
    if not _is_delegate_name(value):
        # The schema check owns the shape diagnostic.
        return []
    if ref.directory != "recurring":
        return [Issue(
            kind="invalid-delegate-owner",
            task=ref.id_slug,
            message=(
                "`delegate` is reserved for materialized tasks directly under "
                "tasks/recurring/"
            ),
            severity="error",
        )]
    if script_entry_point(ref) is not None:
        return [Issue(
            kind="conflicting-delegate-script",
            task=ref.id_slug,
            message=(
                f"materialized recurring task declares `delegate` and carries "
                f"`{SCRIPT_ENTRY_POINT}`; the two dispatch shapes are mutually "
                "exclusive"
            ),
            severity="error",
        )]
    name = value.strip()
    try:
        target = resolve_bootstrap(cfg, name)
    except TaskNotFoundError as exc:
        return [Issue(
            kind="unknown-delegate-target",
            task=ref.id_slug,
            message=f"frozen recurring delegate {name!r} does not resolve: {exc}",
            severity="error",
        )]
    if script_entry_point(target) is not None:
        return [Issue(
            kind="script-backed-delegate-target",
            task=ref.id_slug,
            message=(
                f"frozen recurring delegate {name!r} is script-backed; "
                "deterministic recurring work belongs in the recurring "
                f"template's own `{SCRIPT_ENTRY_POINT}`"
            ),
            severity="error",
        )]
    # Deferred for the same module-cycle reason as `_check_recurring_templates`.
    from coga.recurring import delegated_frozen_workflow_violation

    # The same bound the runner re-checks before dispatch and before sentinel
    # completion. Reporting it here means an edited snapshot is visible in a
    # sweep instead of only at the moment a run refuses.
    #
    # The position is only checked when the ticket carries one: a finished period
    # has had its `step:` popped, and a draft/paused one may not have been
    # activated yet. A live task missing a step it should have is the ordinary
    # workflow-shape check's finding, not this one's.
    violation = delegated_frozen_workflow_violation(
        ticket, require_step=bool(ticket.step)
    )
    if violation is not None:
        return [Issue(
            kind="unbounded-delegated-workflow",
            task=ref.id_slug,
            message=(
                f"delegated period declares {name!r} but {violation}"
            ),
            severity="error",
        )]
    return []


def _check_entry_point_dir(task_dir: Path, label: str) -> list[Issue]:
    """Shared compile check for a directory's reserved ``ticket.py``."""
    entry = task_dir / SCRIPT_ENTRY_POINT
    if not entry.exists():
        return []
    if not entry.is_file():
        return [
            Issue(
                kind="unrunnable-script-entry-point",
                task=label,
                message=f"{entry} is not a regular file",
                severity="error",
            )
        ]
    try:
        compile(entry.read_bytes(), str(entry), "exec")
    except (OSError, SyntaxError, ValueError) as exc:
        return [
            Issue(
                kind="unrunnable-script-entry-point",
                task=label,
                message=f"{entry} does not compile: {exc}",
                severity="error",
            )
        ]
    return []


def _check_frontmatter_schema(
    cfg: Config, task_label: str, ticket: Ticket
) -> list[Issue]:
    out: list[Issue] = []
    fm = ticket.frontmatter

    for key in REQUIRED_TASK_KEYS:
        if key not in fm:
            out.append(Issue(
                kind="missing-key",
                task=task_label,
                message=f"frontmatter missing required key {key!r}",
                severity="error",
            ))

    # Metadata the simplified format removed is rejected by name rather than
    # reported as a warn-level orphan extension: each of these once carried
    # routing or notification meaning, so a leftover copy looks authoritative
    # while nothing reads it. An error here is also what makes every Coga writer
    # refuse the ticket — they all run `assert_task_valid` around their write —
    # instead of silently perpetuating the old shape.
    rejected = sorted(set(fm) & REJECTED_TICKET_KEYS)
    if rejected:
        out.append(Issue(
            kind="removed-ticket-field",
            task=task_label,
            message=(
                "frontmatter carries metadata the simplified ticket format "
                f"removed: {rejected}. Delete these keys. Identity is the "
                "task's path, the human of record is `owner:`, and the current "
                "operator is derived from the frozen workflow step's role."
            ),
            severity="error",
        ))

    out.extend(_check_main_agent(cfg, task_label, ticket))

    obsolete_keys = {"launch_generation", "period_generation"} & fm.keys()
    for key in sorted(obsolete_keys):
        out.append(Issue(
            kind="obsolete-key", task=task_label,
            message=f"Remove obsolete frontmatter key {key!r}",
            severity="warn",
        ))
    extension_keys = set(cfg.ticket_fields)
    extra = (
        set(fm)
        - set(REQUIRED_TASK_KEYS)
        - OPTIONAL_TASK_KEYS
        - REJECTED_TICKET_KEYS
        - extension_keys
        - obsolete_keys
    )
    for key in sorted(extra):
        out.append(Issue(
            kind="orphan-extension",
            task=task_label,
            message=(
                f"frontmatter key {key!r} is not in the canonical schema and "
                "is not declared in `[ticket.fields]` — likely orphaned by a "
                "removed declaration; delete it from this ticket or restore "
                "the `[ticket.fields]` entry"
            ),
            severity="warn",
        ))

    # `created:` is optional until the log migration backfills older tickets,
    # so absence is silent; a present value must be the exact writer format.
    if "created" in fm and parse_created(fm["created"]) is None:
        out.append(Issue(
            kind="invalid-created",
            task=task_label,
            message=(
                f"frontmatter `created:` must be an unquoted local time in the "
                f"form YYYY-MM-DD HH:MM ({CREATED_FORMAT!r}), got "
                f"{fm['created']!r}. `coga create` writes it once; restore the "
                "original value rather than guessing one"
            ),
            severity="error",
        ))

    for field_name, spec in cfg.ticket_fields.items():
        if field_name not in fm:
            out.append(Issue(
                kind="missing-extension",
                task=task_label,
                message=(
                    f"frontmatter missing extension field {field_name!r} "
                    f"declared in `[ticket.fields.{field_name}]`"
                ),
                severity="error",
            ))
            continue
        value = fm[field_name]
        if not isinstance(value, str):
            out.append(Issue(
                kind="bad-shape",
                task=task_label,
                message=(
                    f"extension field {field_name!r} must be a string, "
                    f"got {value!r}"
                ),
                severity="error",
            ))
            continue
        # Empty values are allowed at validate time (draft tickets carry
        # them until the human or `bootstrap/ticket` fills them in). Enum
        # constraints only apply to non-empty values; `coga mark active`
        # enforces required-non-empty.
        if spec.values is not None and value != "" and value not in spec.values:
            out.append(Issue(
                kind="bad-extension-value",
                task=task_label,
                message=(
                    f"extension field {field_name!r} value {value!r} is not "
                    f"in declared values {list(spec.values)}"
                ),
                severity="error",
            ))

    for key in _NON_EMPTY_STRING_KEYS:
        if key in fm:
            value = fm[key]
            if not isinstance(value, str) or not value.strip():
                out.append(Issue(
                    kind="bad-shape",
                    task=task_label,
                    message=f"{key!r} must be a non-empty string, got {value!r}",
                    severity="error",
                ))

    if "status" in fm:
        status = fm["status"]
        if not isinstance(status, str) or status not in VALID_STATUSES:
            out.append(Issue(
                kind="invalid-status",
                task=task_label,
                message=f"status {status!r} not in {sorted(VALID_STATUSES)}"
                + (
                    "; `in_progress` was removed — migrate the ticket to "
                    "`active` as `coga/lifecycle` describes"
                    if status == "in_progress"
                    else ""
                ),
                severity="error",
            ))

    if "contexts" in fm and not _is_string_list(fm["contexts"]):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=f"contexts must be a list of strings, got {fm['contexts']!r}",
            severity="error",
        ))

    if "skills" in fm and not _is_string_list(fm["skills"]):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=f"skills must be a list of strings, got {fm['skills']!r}",
            severity="error",
        ))

    if "delegate" in fm and not _is_delegate_name(fm["delegate"]):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=(
                "delegate must be a non-empty `bootstrap/<name>` string with "
                f"one path component, got {fm['delegate']!r}"
            ),
            severity="error",
        ))

    if "workflow" in fm:
        wf = fm["workflow"]
        if wf is not None and not isinstance(wf, (dict, str)):
            out.append(Issue(
                kind="bad-shape",
                task=task_label,
                message=(
                    "workflow must be `null`, a workflow-name string, or a "
                    f"frozen mapping with `name` and `steps`, got {wf!r}"
                ),
                severity="error",
            ))
        elif isinstance(wf, dict):
            if "name" not in wf or not isinstance(wf.get("name"), str):
                out.append(Issue(
                    kind="bad-shape",
                    task=task_label,
                    message="workflow.name missing or not a string",
                    severity="error",
                ))
            out.extend(_check_frozen_git_mode(cfg, task_label, wf))
            out.extend(_check_frozen_step_scripts(cfg, task_label, wf))
            out.extend(_check_pre_step_script_snapshot(cfg, task_label, ticket, wf))
            steps = wf.get("steps")
            if not isinstance(steps, list) or not steps:
                out.append(Issue(
                    kind="bad-shape",
                    task=task_label,
                    message="workflow.steps must be a non-empty list",
                    severity="error",
                ))
            else:
                for i, step in enumerate(steps, start=1):
                    out.extend(
                        _check_step_shape(cfg, task_label, ticket, i, step)
                    )

    return out


def _check_main_agent(
    cfg: Config, task_label: str, ticket: Ticket
) -> list[Issue]:
    """Check the optional main-agent choice, and the activation invariant.

    `agent:` is optional on drafts, terminal records, templates, and stateless
    targets. It stops being optional at activation: a ticket with approved work
    must name the agent it routes to, the same way a live ticket must carry a
    frozen workflow. A hand-authored live ticket missing the field is therefore
    an error, not something a later launch quietly fills in.

    An explicitly present value must name a configured agent. Deleting a
    selected agent's `[agents.*]` table breaks a real routing input, so it
    reports here rather than letting the next launch substitute a different
    agent.
    """
    fm = ticket.frontmatter
    if "agent" in fm:
        value = fm["agent"]
        if isinstance(value, str) and value.strip() and value.strip() not in cfg.agents:
            return [Issue(
                kind="unknown-agent",
                task=task_label,
                message=(
                    f"agent {value.strip()!r} is not a configured agent type "
                    f"(configured: {sorted(cfg.agents)}); restore its "
                    "`[agents.*]` table or choose a configured agent"
                ),
                severity="error",
            )]
        # A malformed value (null, blank, non-string) is the schema check's.
        return []
    status = fm.get("status")
    if isinstance(status, str) and status in MAIN_AGENT_REQUIRED_STATUSES:
        return [Issue(
            kind="missing-main-agent",
            task=task_label,
            message=(
                f"status {status!r} requires a main-agent choice but no `agent:` "
                "is recorded; activation selects the configured default, so a "
                "live ticket without one was hand-authored — add `agent: "
                "<type>`"
            ),
            severity="error",
        )]
    return []


def _check_operator(cfg: Config, ref: TaskRef, ticket: Ticket) -> list[Issue]:
    """Check that this ticket's current operator can actually be derived.

    Reports the same structural refusal a launch or transition would hit, so a
    broken routing input surfaces in a sweep instead of at dispatch time. Purely
    read-only: it resolves the *prospective* default agent for a draft that has
    not chosen one, and persists nothing.
    """
    # Deferred to avoid the coga.bump -> coga.validate module cycle.
    from coga.bump import OperatorResolutionError, resolve_operator

    try:
        resolve_operator(cfg, ref, ticket, allow_prospective_default=True)
    except OperatorResolutionError as exc:
        return [Issue(
            kind="unresolvable-operator",
            task=ref.id_slug,
            message=f"cannot derive the current operator: {exc}",
            severity="error",
        )]
    return []


def _check_secrets(cfg: Config, task_label: str, ticket: Ticket) -> list[Issue]:
    """Validate a ticket's inline `secrets:` declaration.

    Secrets are declared inline (no `[secrets]` catalog): `secrets:` must be
    `null`/`[]` or a list of single-key `{NAME: ref}` maps where each ref is an
    `op://vault/item/field` or `env:VAR` indirection. A malformed shape, a
    bare-string (removed catalog-key form), or a raw literal value is a hard
    error — reusing `parse_inline_secrets` so validate and launch agree exactly.

    Env presence is a warning, not an error, since which env vars are exported is
    per-shell: an `env:VAR` reference whose var is unset in this environment
    warns so a launch-time fail-loud isn't a surprise. An `op://` reference is
    intentionally **not** probed here — validate never requires a real 1Password
    account, so it does no live `op read` (that belongs to explicit launch /
    `coga secret get`).
    """
    out: list[Issue] = []
    fm = ticket.frontmatter
    if "secrets" not in fm:
        return out
    declared = fm["secrets"]
    if declared is None:
        return out
    try:
        parsed = parse_inline_secrets(declared)
    except SecretError as exc:
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=str(exc),
            severity="error",
        ))
        return out
    for name, ref in parsed:
        if ref.startswith("env:"):
            var = ref[len("env:") :]
            if os.environ.get(var) is None:
                out.append(Issue(
                    kind="unset-secret-env",
                    task=task_label,
                    message=(
                        f"declared secret {name!r} points at env var "
                        f"{var!r}, which is unset in this environment"
                    ),
                    severity="warn",
                ))
    return out


def _check_step_shape(
    cfg: Config,
    task_label: str,
    ticket: Ticket,
    idx: int,
    step: Any,
) -> list[Issue]:
    out: list[Issue] = []
    if not isinstance(step, dict):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=f"workflow step #{idx} must be a mapping, got {step!r}",
            severity="error",
        ))
        return out
    if "skill" in step:
        out.append(Issue(
            kind="legacy-step-skill",
            task=task_label,
            message=(
                f"workflow step #{idx} uses legacy singular `skill:` — "
                "rewrite as `skills: [<ref>]` (list)"
            ),
            severity="error",
        ))
    if not isinstance(step.get("name"), str) or not step["name"].strip():
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=f"workflow step #{idx} missing non-empty `name`",
            severity="error",
        ))
    skills = step.get("skills", [])
    if not _is_string_list(skills):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=(
                f"workflow step #{idx} `skills` must be a list of strings, "
                f"got {skills!r}"
            ),
            severity="error",
        ))
    ticket_agent = ticket.agent
    agent_absent = "agent" not in ticket.frontmatter
    assignee = step.get("assignee")
    if assignee is not None and assignee not in VALID_ASSIGNEE_ROLES:
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=(
                f"workflow step #{idx} assignee {assignee!r} must be one of "
                f"{sorted(VALID_ASSIGNEE_ROLES)}"
            ),
            severity="error",
        ))
    elif (
        assignee == "other-agent"
        and (
            agent_absent
            or (isinstance(ticket_agent, str) and ticket_agent.strip())
        )
    ):
        # Deferred to avoid the coga.bump -> coga.validate module cycle.
        from coga.bump import OperatorResolutionError, resolve_other_agent

        try:
            resolve_other_agent(
                cfg, ticket_agent, allow_prospective_default=agent_absent
            )
        except OperatorResolutionError as exc:
            out.append(Issue(
                kind="unresolvable-step-assignee",
                task=task_label,
                message=f"workflow step #{idx} assignee='other-agent': {exc}",
                severity="error",
            ))
    requires = step.get("requires")
    if requires is not None and (
        not isinstance(requires, str) or requires not in known_gate_tokens()
    ):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=(
                f"workflow step #{idx} requires {requires!r} must be one of "
                f"{sorted(known_gate_tokens())} (a registered completion gate)"
            ),
            severity="error",
        ))
    run = step.get("run")
    if run is not None:
        out.extend(_check_step_run(cfg, task_label, ticket.workflow["steps"], idx, run))
    if "checkout" in step:
        out.append(Issue(
            kind="obsolete-key", task=task_label,
            message=f"workflow step #{idx} ignores its legacy checkout key",
            severity="warn",
        ))
    return out


def _check_step_run(
    cfg: Config, task_label: str, steps: list, index: int, run: object,
) -> list[Issue]:
    from coga.bump import effective_step_role

    try:
        if not isinstance(run, str) or not run.strip():
            raise ConfigError("run must be a skill ref")
        if effective_step_role(steps, index) == "owner":
            raise ConfigError("an owner step cannot declare run")
        resolve_step_script(cfg, run)
    except (ConfigError, OSError, ValueError) as exc:
        return [Issue(
            kind="bad-shape",
            task=task_label,
            message=f"workflow step #{index}: {exc}",
            severity="error",
        )]
    return []


def _check_frozen_git_mode(cfg: Config, task_label: str, wf: dict) -> list[Issue]:
    """A frozen `git:` other than the old `main` default was removed."""
    from coga.workflow import REMOVED_GIT_FIELD_HINT

    if wf.get("git", "main") == "main":
        return []
    return [Issue(
        kind="bad-shape",
        task=task_label,
        message=f"workflow.git {wf['git']!r}: {REMOVED_GIT_FIELD_HINT}",
        severity="error",
    )]


def _check_frozen_step_scripts(cfg: Config, task_label: str, wf: dict) -> list[Issue]:
    """Frozen `enter:` / `exit:` must name skills whose `run.py` resolves."""
    from coga.workflow import STEP_SCRIPT_KEYS

    out: list[Issue] = []
    for key in STEP_SCRIPT_KEYS:
        if key not in wf:
            continue
        ref = wf[key]
        if not isinstance(ref, str) or not ref.strip() or ref != ref.strip():
            out.append(Issue(
                kind="bad-shape",
                task=task_label,
                message=f"workflow.{key} {ref!r} must be a skill ref",
                severity="error",
            ))
            continue
        try:
            resolve_step_script(cfg, ref)
        except (ConfigError, OSError, ValueError) as exc:
            out.append(Issue(
                kind="bad-shape",
                task=task_label,
                message=f"workflow.{key} {ref!r}: {exc}",
                severity="error",
            ))
    return out


MIGRATE_STEP_SCRIPTS_HINT = (
    "run the step-script migration coga/git describes"
)


def _check_pre_step_script_snapshot(
    cfg: Config, task_label: str, ticket: Ticket, wf: dict
) -> list[Issue]:
    """A live snapshot frozen before `enter`/`exit` existed never publishes."""
    reason = stale_workflow_reason(cfg, ticket.status, wf)
    if reason is None:
        return []
    return [Issue(
        kind="stale-workflow",
        task=task_label,
        message=(
            f"frozen workflow {reason}, so step changes do not publish ticket "
            f"state; {MIGRATE_STEP_SCRIPTS_HINT}"
        ),
        severity="warn",
    )]


def stale_workflow_reason(
    cfg: Config,
    status: object,
    wf: object,
    lookup: Callable[[str], object] | None = None,
) -> str | None:
    """Why a live frozen workflow predates step scripts, or None.

    It has an `open-branch` step, or its workflow definition now declares step
    scripts the snapshot has neither of. Either way the ticket's state stays
    uncommitted in the checkout until someone commits it by hand. Terminal
    tickets and snapshots carrying an `enter` or `exit` key never qualify.
    `lookup` loads a definition by workflow name (default `load_workflow`);
    a lookup failure means "not stale".
    """
    from coga.workflow import STEP_SCRIPT_KEYS

    if not isinstance(wf, dict) or (isinstance(status, str) and status in TERMINAL_STATUSES):
        return None
    if any(key in wf for key in STEP_SCRIPT_KEYS):
        return None
    steps = wf.get("steps")
    if isinstance(steps, list) and any(
        isinstance(step, dict) and step.get("name") == "open-branch"
        for step in steps
    ):
        return "has an `open-branch` step"
    name = wf.get("name")
    if not isinstance(name, str):
        return None
    try:
        definition = (lookup or (lambda n: load_workflow(cfg, n)))(name)
    except (ConfigError, OSError, ValueError, WorkflowError):
        return None
    declared = [k for k in STEP_SCRIPT_KEYS if getattr(definition, k, None)]
    if not declared:
        return None
    return (
        f"lacks the {', '.join(f'`{k}:`' for k in declared)} "
        f"that workflow {name!r} now declares"
    )


def _check_workflow_runs(cfg: Config, task_label: str, workflow: Workflow) -> list[Issue]:
    steps = workflow.freeze()["steps"]
    return [
        issue
        for index, step in enumerate(steps, start=1)
        if "run" in step
        for issue in _check_step_run(cfg, task_label, steps, index, step["run"])
    ]


def _check_refs(cfg: Config, task_label: str, ticket: Ticket) -> list[Issue]:
    out: list[Issue] = []

    if _is_string_list(ticket.frontmatter.get("contexts", [])):
        for ref_name in ticket.contexts:
            try:
                context = resolve_context_path(cfg, ref_name)
            except ConfigError as exc:
                out.append(Issue(
                    kind="broken-context", task=task_label,
                    message=str(exc), severity="error",
                ))
                continue
            if context is None:
                out.append(Issue(
                    kind="broken-context",
                    task=task_label,
                    message=(
                        f"context {ref_name!r} does not exist "
                        f"(checked: {_format_paths(context_resolution_paths(cfg, ref_name))})"
                    ),
                    severity="error",
                ))

    if _is_string_list(ticket.frontmatter.get("skills", [])):
        for ref_name in ticket.skills:
            if skill_unresolved(cfg, ref_name):
                out.append(Issue(
                    kind="broken-skill",
                    task=task_label,
                    message=(
                        missing_skill_message(cfg, ref_name, source="ticket")
                    ),
                    severity="error",
                ))

    wf = ticket.workflow
    if isinstance(wf, dict):
        for step in wf.get("steps", []) or []:
            if not isinstance(step, dict):
                continue
            for ref_name in step.get("skills", []) or []:
                if not isinstance(ref_name, str):
                    continue
                if skill_unresolved(cfg, ref_name):
                    out.append(Issue(
                        kind="broken-skill",
                        task=task_label,
                        message=(
                            missing_skill_message(
                                cfg,
                                ref_name,
                                source=f"step {step.get('name', '?')!r}",
                            )
                        ),
                        severity="error",
                    ))
    elif isinstance(wf, str):
        try:
            workflow = load_workflow(cfg, wf)
        except WorkflowNotFoundError as exc:
            out.append(Issue(
                kind="broken-workflow",
                task=task_label,
                message=str(exc),
                severity="error",
            ))
            return out
        except WorkflowError:
            pass
        else:
            out.extend(_check_workflow_runs(cfg, task_label, workflow))
        out.append(Issue(
            kind="unfrozen-workflow",
            task=task_label,
            message=(
                f"workflow {wf!r} is not a frozen dict — likely a hand-authored "
                "ticket awaiting first launch"
            ),
            severity="warn",
        ))

    return out


def _check_task_numbering(refs: list[TaskRef]) -> list[Issue]:
    """Warn when two tasks in one directory claim the same drain position.

    A `1-schema` / `2-migrate` sub-directory is a pipeline: the numbers *are*
    the order megalaunch drains in (`coga.service_order`). Two tasks numbered
    the same is the one case where that written-down order is ambiguous — the
    sort still produces an answer (it falls back to creation time), which is
    exactly the confidently-wrong-and-invisible outcome principle 6 says to
    surface. Gaps (`1-`, `2-`, `5-`) and unnumbered siblings are deliberate
    layouts, not drift, so neither is flagged.
    """
    by_directory: dict[str, dict[int, list[str]]] = {}
    for ref in refs:
        if not ref.directory:
            # Top-level `1-foo` is just a name — `tasks/` is not a pipeline.
            continue
        number = leading_number(ref.slug)
        if number is None:
            continue
        by_directory.setdefault(ref.directory, {}).setdefault(number, []).append(
            ref.slug
        )

    out: list[Issue] = []
    for directory, numbered in sorted(by_directory.items()):
        for number, leaves in sorted(numbered.items()):
            if len(leaves) < 2:
                continue
            listed = ", ".join(sorted(leaves))
            out.append(Issue(
                kind="duplicate-task-number",
                task=directory,
                message=(
                    f"{listed} all claim drain position {number} — megalaunch "
                    "falls back to creation time between them; renumber so "
                    "the intended order is the one that runs"
                ),
                severity="warn",
            ))
    return out


def _check_retired_resources_dir(cfg: Config) -> list[Issue]:
    """Refuse a leftover `<coga root>/resources/` override directory.

    Coga once read `resources/<name>` in place of its packaged prompt layers
    and ticket templates. Those are now kernel source, always read from the
    package, so a surviving directory would silently stop changing anything.
    """
    root = cfg.repo_root / "resources"
    if not os.path.lexists(root):
        return []
    return [Issue(
        kind="retired-resource-overrides",
        task="(resources)",
        message=(
            f"{root} is no longer read: prompt layers and ticket templates "
            "always come from the installed Coga package. Move wording you "
            "still need into `context.md`, a context, or a skill, then "
            "delete the directory"
        ),
        severity="error",
    )]


def _check_recurring_aliases(cfg: Config) -> list[Issue]:
    """Check static launch targets even when the job has no schedule entry."""
    from typer.main import get_command

    from coga.recurring import template_source_for_selection, valid_template_name

    out: list[Issue] = []
    group = None
    for alias, expansion in cfg.aliases.items():
        try:
            tokens = split_alias(alias, expansion)
        except ConfigError as exc:
            out.append(Issue(kind="bad-alias", task="(config)", message=str(exc), severity="error"))
            continue
        if tokens[:1] != ["recurring"] or "launch" not in tokens:
            continue
        if group is None:
            from coga.commands.recurring import app

            group = get_command(app)
        # Parse with the command's own option definitions, without invoking it.
        with group.context_class(group, resilient_parsing=True) as ctx:
            _, rest, _ = group.make_parser(ctx).parse_args(tokens[1:])
        if rest[:1] != ["launch"]:
            continue
        launch = group.commands["launch"]
        with launch.make_context("launch", rest[1:], resilient_parsing=True) as ctx:
            name = ctx.params.get("name")
        if not name:
            continue
        if valid_template_name(name):
            # An alias names a definition independently of jobs.toml. A local
            # resolution error has its own diagnostic in the template check.
            source = template_source_for_selection(cfg, name, {})
            if source.definition_dir is not None or source.error is not None:
                continue
        out.append(Issue(
            kind="broken-recurring-alias", task="(config)", severity="error",
            message=(
                f"{cfg.repo_root / 'coga.toml'} alias {alias!r} targets "
                f"recurring/{name}, which has no definition. Remove the alias "
                "or point it at an existing recurring job."
            ),
        ))
    return out


def _check_recurring_templates(cfg: Config) -> list[Issue]:
    """Check schedules, template frontmatter, and workflow-step skills."""
    # Imported here, not at module scope: `coga.recurring` imports this module
    # for `TaskValidationError`, so a top-level import would be circular.
    from coga.recurring import (
        DEFAULT_PERIOD_WORKFLOW,
        OBSOLETE_SCOPE_REPO,
        SELECTION_DISABLED,
        RecurringError,
        LegacyLedger,
        Template,
        branch_step_script_violation,
        delegated_workflow_violation,
        iter_template_sources,
        jobs_file_path,
        serviced_period,
        validate_schedule,
    )

    now = datetime.now()
    out = _check_recurring_aliases(cfg)
    legacy = LegacyLedger(cfg)
    # The same effective catalog the scanners use: enabled definitions (local
    # or packaged) are checked; selection errors and malformed or incomplete
    # repo state (carriers, stray definition files) are reported; disabled,
    # unselected and parked jobs keep the existing skip.
    for source in iter_template_sources(cfg):
        if source.error is not None:
            out.append(Issue(
                kind="bad-recurring-template",
                task=f"recurring/{source.name}",
                message=source.error,
                severity="error",
            ))
            continue
        if source.selection == SELECTION_DISABLED and source.definition_dir is None:
            out.append(Issue(
                kind="stale-recurring-selection", task=f"recurring/{source.name}",
                message=(
                    f"{jobs_file_path(cfg)} disables {source.name!r}, which has no "
                    "local or bundled definition. Remove the unused entry."
                ),
                severity="warn",
            ))
        if source.enabled or (
            source.selection == SELECTION_DISABLED and (source.state_dir / "ticket.md").is_file()
        ):
            # The sweep-owned `## Recurring` / `serviced_period:` must parse, and a
            # template still carrying old `coga/log.md` ledger records needs the
            # one-shot migration before it runs (or trim-log erases them).
            try:
                serviced_period(cfg, source.name, legacy)
            except RecurringError as exc:
                out.append(Issue(
                    kind="bad-recurring-state",
                    task=f"recurring/{source.name}",
                    message=str(exc),
                    severity="error",
                ))

        if not source.enabled or source.definition_dir is None:
            continue
        path = source.definition_dir
        ticket_path = path / "ticket.md"
        if not ticket_path.is_file():
            continue
        # Read the raw ticket for the schedule checks below. `Template.load`
        # *raises* on a missing or malformed cron, so loading first would
        # collapse the actionable schedule remedy into a generic bad-template
        # message.
        try:
            ticket = Ticket.read(ticket_path)
        except TicketError:
            continue

        # A template's blackboard fence is what bounds its Description. The
        # body above the fence is the template's instructions — copied into
        # every period task, composed into every firing's prompt — while the
        # region below it is the cross-run state a firing rewrites. Lose the
        # fence and the whole file becomes Description, so the next firing
        # composes the previous run's notes as its own instructions, unbounded.
        #
        # `_check_task` already enforces this for `tasks/`, but it walks
        # `list_tasks(cfg)` and never sees `recurring/`. That gap is why a
        # template that had been overwritten by its own firing passed a full
        # `validate-drift` scan with nothing reported.
        fences = fence_count(ticket.body)
        if fences != 1:
            out.append(Issue(
                kind="recurring-template-fence",
                task=f"recurring/{path.name}",
                message=(
                    f"recurring template {path.name!r} must contain exactly one "
                    f"blackboard fence ({BLACKBOARD_FENCE!r}); found {fences}. "
                    f"Without it the whole of {ticket_path} is Description, and "
                    f"the next firing composes it as instructions. Read the "
                    f"file's git history before repairing: if a run overwrote "
                    f"the template, restore the original Description and put "
                    f"the run's notes back below the fence — do not just append "
                    f"a fence to the end, which would keep the run's output as "
                    f"the template's instructions. A template that never had "
                    f"one — newly hand-authored, with no run to have eaten it — "
                    f"just needs the fence and a blackboard region added."
                ),
                severity="error",
            ))

        # A template's `schedule:` is what makes it fire at all. Without a
        # static check a missing or malformed cron only surfaces at scan time —
        # until then the template just silently never runs.
        schedule_bad = True
        if "schedule" not in ticket.frontmatter:
            out.append(Issue(
                kind="invalid-recurring-schedule",
                task=f"recurring/{path.name}",
                message=(
                    f"recurring template {path.name!r} has no `schedule:` — add a "
                    f"5-field cron string (e.g. `schedule: \"0 9 * * 1\"`) to "
                    f"{ticket_path}, or rename the directory to `_{path.name}` to "
                    f"park it."
                ),
                severity="error",
            ))
        else:
            try:
                validate_schedule(ticket.frontmatter["schedule"], now)
                schedule_bad = False
            except RecurringError as exc:
                out.append(Issue(
                    kind="invalid-recurring-schedule",
                    task=f"recurring/{path.name}",
                    message=(
                        f"recurring template {path.name!r} has an invalid "
                        f"schedule: {str(exc).rstrip('.')}. Fix `schedule:` in "
                        f"{ticket_path}."
                    ),
                    severity="error",
                ))

        # `scope: repo` was the default of the removed clone scope; it is now
        # inert. Any other `scope` value fails `Template.load` below.
        if ticket.frontmatter.get("scope") == OBSOLETE_SCOPE_REPO:
            out.append(Issue(
                kind="obsolete-key",
                task=f"recurring/{path.name}",
                message=(
                    f"Remove obsolete frontmatter key 'scope' from {ticket_path}: "
                    "every recurring template is an ordinary repo job"
                ),
                severity="warn",
            ))

        # A template's `ticket.py` is copied into every period task it
        # creates, so a broken one is a broken *run* — and the file's presence
        # is the whole mode declaration. Catch it here, before a period task
        # exists, exactly as the deleted `recipe:` registry check did.
        out.extend(_check_entry_point_dir(path, f"recurring/{path.name}"))

        # The remaining declarations (`state_keys:`, frontmatter shape) are
        # enforced by `Template.load`. A template whose
        # schedule already failed above raises there for that same reason, so
        # only report the load failure when the schedule was fine — otherwise
        # one bad cron yields two issues for the same defect. The workflow-step
        # skill checks below still run either way.
        template = None
        try:
            template = Template.load(path)
        except RecurringError as exc:
            if not schedule_bad:
                out.append(Issue(
                    kind="bad-recurring-template",
                    task=f"recurring/{path.name}",
                    message=str(exc),
                    severity="error",
                ))
                continue

        # A `delegate:` target is a launch-time lookup; resolve it statically
        # so a template pointing at a missing bootstrap ticket fails
        # validation instead of failing the sweep that fires it.
        if template is not None and template.delegate is not None:
            try:
                target = resolve_bootstrap(cfg, template.delegate)
            except TaskNotFoundError as exc:
                out.append(Issue(
                    kind="unknown-delegate-target",
                    task=f"recurring/{path.name}",
                    message=(
                        f"recurring template {path.name!r} delegates to "
                        f"{template.delegate!r}: {exc}"
                    ),
                    severity="error",
                ))
            else:
                if script_entry_point(target) is not None:
                    out.append(Issue(
                        kind="script-backed-delegate-target",
                        task=f"recurring/{path.name}",
                        message=(
                            f"recurring template {path.name!r} delegates to "
                            f"script-backed {template.delegate!r}; put "
                            "deterministic recurring work in the template's "
                            f"own `{SCRIPT_ENTRY_POINT}`"
                        ),
                        severity="error",
                    ))

        workflow_name = (
            ticket.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
        )
        if not isinstance(workflow_name, str):
            continue
        try:
            workflow = load_workflow(cfg, workflow_name)
        except WorkflowNotFoundError as exc:
            out.append(Issue(
                kind="broken-workflow",
                task=f"recurring/{path.name}",
                message=str(exc),
                severity="error",
            ))
            continue
        except WorkflowError:
            continue
        out.extend(_check_workflow_runs(cfg, f"recurring/{path.name}", workflow))
        step_script_violation = branch_step_script_violation(workflow, workflow_name)
        if step_script_violation is not None:
            out.append(Issue(
                kind="bad-shape",
                task=f"recurring/{path.name}",
                message=f"recurring template {path.name!r}: {step_script_violation}",
                severity="error",
            ))
        # Report the delegated bound on the *template*, so an ineligible
        # combination is visible in a sweep rather than only when the sweep that
        # fires it refuses to materialize a period.
        if template is not None and template.delegate is not None:
            violation = delegated_workflow_violation(workflow)
            if violation is not None:
                out.append(Issue(
                    kind="unbounded-delegated-workflow",
                    task=f"recurring/{path.name}",
                    message=(
                        f"recurring template {path.name!r} delegates to "
                        f"{template.delegate!r} but declares workflow "
                        f"{workflow_name!r}: {violation}"
                    ),
                    severity="error",
                ))
        for step in workflow.steps:
            for ref_name in step.skills:
                if skill_unresolved(cfg, ref_name):
                    out.append(Issue(
                        kind="broken-recurring-template-skill",
                        task=f"recurring/{path.name}",
                        message=missing_skill_message(
                            cfg,
                            ref_name,
                            source=(
                                f"recurring template {path.name!r} workflow "
                                f"{workflow_name!r} step {step.name!r}"
                            ),
                        ),
                        severity="error",
                    ))
                    continue
    return out


# Directory names that never hold a skill's own scripts: VCS metadata, tool
# state, bytecode caches, vendored dependencies.
_SKIPPED_SCRIPT_DIRS: frozenset[str] = frozenset(
    {".git", "__pycache__", "node_modules", ".venv"}
)


def _check_shebang_executables(cfg: Config) -> list[Issue]:
    """A skill script that declares a `#!` shebang must be executable.

    A SKILL.md that says to run `scripts/foo.sh` fails permission-denied on
    every fresh clone when the file was committed `100644` — and only an agent
    following the instruction finds out. The shebang is the author's own
    declaration that the file is run directly, so keying off it needs no
    allowlist: import-only modules carry none and stay `100644` legitimately.

    Scope is the repo's installed skills plus the packaged bootstrap skills.
    Use POSIX working-tree modes unless local Git config sets `core.fileMode=false`.
    That setting and non-POSIX platforms (Windows) use the local git index
    instead; skip a root when neither source is trustworthy. POSIX directories
    without git still use stat. These git queries are read-only and local.
    """
    out: list[Issue] = []
    roots = (
        ("skills", skills_root(cfg)),
        ("bootstrap/skills", bundled_skills_root(cfg)),
    )
    for label, root in roots:
        if not root.is_dir():
            continue
        if os.name != "posix":
            continue
        for directory, subdirs, filenames in os.walk(root):
            subdirs[:] = sorted(name for name in subdirs if name not in _SKIPPED_SCRIPT_DIRS)
            for filename in sorted(filenames):
                path = Path(directory) / filename
                rel = path.relative_to(root)
                if path.is_symlink() or not path.is_file() or not _has_shebang(path):
                    continue
                executable = bool(path.stat().st_mode & 0o111)
                if executable:
                    continue
                remediation = (
                    "upgrade or reinstall Coga with its owning installer, or "
                    "fix the executable mode in the upstream Coga package"
                    if label == "bootstrap/skills"
                    else "`chmod +x` it and commit mode 100755; when Git ignores "
                    "filesystem modes, stage it with `git add --chmod=+x`"
                )
                out.append(Issue(
                    kind="non-executable-script",
                    task=f"{label}/{rel.as_posix()}",
                    message=(
                        f"{path} declares a `#!` shebang but is not executable "
                        f"— {remediation}"
                    ),
                    severity="error",
                ))
    return out


def _has_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def _format_paths(paths: tuple[Path, ...] | tuple[Path, Path]) -> str:
    return ", ".join(str(path) for path in paths)


def _check_workflow_shape(
    cfg: Config, task_label: str, ticket: Ticket
) -> list[Issue]:
    out: list[Issue] = []
    wf = ticket.workflow
    step = ticket.step
    status = ticket.status

    terminal_has_step = status in TERMINAL_STATUSES and step is not None
    if terminal_has_step:
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=f"`step:` must be absent when status is `{status}`",
            severity="error",
        ))

    if wf is None:
        if step is not None and not terminal_has_step:
            out.append(Issue(
                kind="bad-shape",
                task=task_label,
                message="`step:` set but `workflow:` is null",
                severity="error",
            ))
        # The governing rule: a workflow is mandatory everywhere EXCEPT while a
        # ticket is a `draft`. `draft` is the authoring grace period — a
        # workflow-less draft (concept-capture: stash an idea before its shape
        # settles) is valid and intentional, so it is NOT flagged. Once a
        # ticket is `active`/`blocked`/`paused`, a missing workflow means it
        # can never be bumped — structurally stuck — so that is an error.
        # Terminal tickets (`done` / `canceled`) are left alone: a closed
        # workflow-less task is harmless and flagging it would only nag closed
        # history. Machine-authored tasks that
        # used to be workflow-less here — recurring/Dream and retire — now
        # create with the `direct/body` workflow, so no whitelist is needed.
        if ticket.status in _LIVE_WORKFLOW_STATUSES:
            out.append(Issue(
                kind="active-no-workflow",
                task=task_label,
                message=(
                    f"{ticket.status} ticket has no `workflow:` — it can never "
                    "be advanced (`coga bump` has no step to move). A workflow "
                    "is required once a ticket leaves `draft`. Set "
                    "`workflow: <name>` (e.g. `direct/body` to run the body "
                    "directly) or rewind it to `draft`."
                ),
                severity="error",
            ))
        return out

    if not isinstance(wf, dict):
        return out  # already reported by shape/ref checks

    if status in _LIVE_WORKFLOW_STATUSES:
        workflow_name = wf.get("name")
        if isinstance(workflow_name, str):
            # Match compose's degradation boundary: every load failure drops
            # the current workflow's inline instructions from the prompt.
            try:
                current_workflow = load_workflow(cfg, workflow_name)
            except Exception as exc:
                out.append(Issue(
                    kind="broken-workflow",
                    task=task_label,
                    message=(
                        f"frozen workflow {workflow_name!r} cannot load its "
                        f"current definition: {exc}"
                    ),
                    severity="error",
                ))
            else:
                for frozen_step in wf.get("steps", []) or []:
                    if not isinstance(frozen_step, dict):
                        continue
                    if frozen_step.get("skills") or frozen_step.get("run"):
                        continue
                    step_name = frozen_step.get("name")
                    if not isinstance(step_name, str):
                        continue
                    if current_workflow.instructions_for(step_name):
                        continue
                    out.append(Issue(
                        kind="missing-step-instructions",
                        task=task_label,
                        message=(
                            f"frozen workflow {workflow_name!r} step "
                            f"{step_name!r} has no skills and no non-empty "
                            "inline instructions in the current workflow "
                            "definition"
                        ),
                        severity="error",
                    ))

    if status in TERMINAL_STATUSES:
        return out

    if step is None:
        out.append(Issue(
            kind="missing-step",
            task=task_label,
            message="`workflow:` is set but `step:` is missing",
            severity="error",
        ))
        return out

    idx = ticket.step_index()
    steps = wf.get("steps") or []
    if idx is None or not (1 <= idx <= len(steps)):
        out.append(Issue(
            kind="bad-shape",
            task=task_label,
            message=(
                f"step {step!r} does not point at a valid workflow step "
                f"(1..{len(steps)})"
            ),
            severity="error",
        ))
    return out


def _is_delegate_name(value: Any) -> bool:
    """Whether a value has the canonical one-level bootstrap target shape."""
    if not isinstance(value, str):
        return False
    name = value.strip()
    suffix = name[len("bootstrap/"):] if name.startswith("bootstrap/") else ""
    return bool(suffix.strip()) and suffix not in {".", ".."} and not any(
        separator in suffix for separator in ("/", "\\")
    )


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _ok_count(refs: list[TaskRef], issues: list[Issue]) -> int:
    task_labels = {ref.id_slug for ref in refs}
    bad = {
        issue.task
        for issue in issues
        if issue.severity == "error" and issue.task in task_labels
    }
    return len(refs) - len(bad)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _important_webhook_issue(cfg: Config) -> Issue | None:
    """Warn before enabled Slack first exercises the important route."""
    if (
        not cfg.slack_enabled
        or "slack" not in cfg.notification_channels
        or cfg.slack_important_webhook
    ):
        return None
    return Issue(
        kind="slack-important-webhook-unresolved",
        task="(slack)",
        message=(
            "no important Slack webhook resolved — automatic recurring failure "
            "alerts require [notification.slack].important_webhook once recurring "
            "jobs run; configure the key and export any referenced env var"
        ),
        severity="warn",
    )


def _notification_issues(cfg: Config) -> list[Issue]:
    issues: list[Issue] = []
    if "slack" not in cfg.notification_channels:
        return issues
    if not cfg.slack_enabled:
        return issues
    if not cfg.slack_webhook:
        issues.append(
            Issue(
                kind="slack-misconfigured",
                task="(slack)",
                message=(
                    "no Slack webhook configured — Slack is selected in "
                    "[notification].channels; set [notification.slack].webhook, "
                    "remove slack from [notification].channels, or set "
                    "[notification.slack].enabled = false"
                ),
                severity="error",
            )
        )
        return issues
    status, detail = probe_slack(cfg.slack_webhook)
    if status == "live":
        return issues
    if status == "revoked":
        issues.append(
            Issue(
                kind="slack-revoked",
                task="(slack)",
                message=f"webhook URL not recognized by Slack: {detail}",
                severity="error",
            )
        )
        return issues
    issues.append(
        Issue(
            kind="slack-unreachable",
            task="(slack)",
            message=f"could not reach Slack: {detail}",
            severity="error",
        )
    )
    return issues


def apply_safe_fixes(cfg: Config, only: list[TaskRef] | None = None) -> list[Fix]:
    """Apply deterministic repairs that do not change task state.

    Current safe set:
      - append a missing blackboard fence + rendered region to a `ticket.md`
        that lacks one (single-file format), so compose can split it.

    The frontmatter and existing body are never rewritten, and `ticket.md` is
    never reconstructed from inference.
    """
    fixes: list[Fix] = []
    targets = list(only) if only is not None else list_tasks(cfg)
    for ref in targets:
        ticket_path = ref.ticket_path
        if not ticket_path.is_file():
            continue
        text = ticket_path.read_text(encoding="utf-8")
        if fence_count(text) >= 1:
            continue
        title = ref.id_slug
        try:
            title = Ticket.read(ticket_path).title or ref.id_slug
        except (TicketError, FileNotFoundError):
            pass
        blackboard = render_blackboard(title)
        new = (
            text.rstrip("\n")
            + "\n\n"
            + BLACKBOARD_FENCE
            + "\n\n"
            + blackboard.lstrip("\n")
        )
        if not new.endswith("\n"):
            new += "\n"
        atomic_write_text(ticket_path, new)
        fixes.append(
            Fix(
                kind="blackboard-fence",
                task=ref.id_slug,
                message="added blackboard fence + region",
                path=str(ticket_path),
            )
        )

    return fixes


# --- slack probe -------------------------------------------------------------


def probe_slack(webhook_url: str) -> tuple[str, str]:
    """POST an empty-text payload to a Slack webhook and classify the response.

    Returns (status, detail) where status is one of:
      "live"        — Slack received the request (any 2xx/4xx that isn't a 404
                      or a `no_service` body)
      "revoked"     — webhook URL not recognized (HTTP 404 or `no_service`)
      "unreachable" — network-level failure or 5xx

    Slack's incoming-webhook wire format isn't pinned by contract; the
    implementation matches by `in` rather than equality so minor body changes
    don't break things.
    """
    import requests

    try:
        resp = requests.post(webhook_url, json={"text": ""}, timeout=5)
    except SLACK_TRANSPORT_ERRORS as exc:
        return "unreachable", format_slack_request_error(exc)

    return classify_slack_response(resp.status_code, resp.text)


# --- CLI entry ----------------------------------------------------------------


class ValidationOptionError(ValueError):
    """An option combination the validation entries refuse with exit 2."""

    def __init__(self, option: str, concern: str) -> None:
        self.short = f"{option} is not supported with --task"
        super().__init__(
            f"{self.short}; it probes {concern}, which is a whole-repo concern."
        )


def execute_validation(
    cfg: Config,
    *,
    task: str | None = None,
    fix: bool = False,
    max_blackboard_kb: float = BLACKBOARD_WARN_BYTES / 1024,
    check_slack: bool = False,
) -> Report:
    """Shared option-to-report contract for the CLI and module entry."""
    if task is not None and check_slack:
        raise ValidationOptionError("--check-slack", "the Slack webhook")
    if task is not None:
        return validate_task(
            cfg, task, fix=fix,
            max_blackboard_bytes=int(max_blackboard_kb * 1024),
        )
    return run(
        cfg,
        max_blackboard_bytes=int(max_blackboard_kb * 1024),
        check_slack=check_slack, fix=fix,
    )


def emit_report(report: Report, *, json_output: bool) -> int:
    """Emit the stable validation payload or text and return its 0/1 verdict."""
    if json_output:
        payload: dict[str, Any] = {
            "generated_at": report.generated_at,
            "ok_count": report.ok_count,
            "fixes": [asdict(f) for f in report.fixes],
            "issues": [asdict(i) for i in report.issues],
        }
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
        for issue in report.issues:
            if issue.kind == "file-form-ticket":
                print(issue.message, file=sys.stderr)
    else:
        for fix_item in report.fixes:
            print(f"[FIX] {fix_item.task}: {fix_item.kind} — {fix_item.message}")
        if not report.issues:
            print(f"All good ({report.ok_count} tasks checked).")
        else:
            for issue in report.issues:
                sev = issue.severity.upper()
                stream = sys.stderr if issue.kind == "file-form-ticket" else sys.stdout
                print(f"[{sev}] {issue.task}: {issue.kind} — {issue.message}", file=stream)

    return 1 if any(i.severity == "error" for i in report.issues) else 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Coga repo validator")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    parser.add_argument(
        "--task",
        type=str,
        default=None,
        help="Validate exactly one task slug.",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Apply conservative safe repairs before reporting.",
    )
    parser.add_argument(
        "--max-blackboard-kb",
        type=float,
        default=BLACKBOARD_WARN_BYTES / 1024,
        help="Blackboard size above which to warn about prompt bloat.",
    )
    parser.add_argument(
        "--check-slack",
        action="store_true",
        help="Also probe the Slack webhook with an empty-text payload (network call).",
    )
    args = parser.parse_args(argv)

    try:
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    try:
        report = execute_validation(
            cfg, task=args.task, fix=args.fix,
            max_blackboard_kb=args.max_blackboard_kb,
            check_slack=args.check_slack,
        )
    except ValidationOptionError as exc:
        # The module entry historically uses a shorter probe refusal.
        sys.stderr.write(exc.short + "\n")
        return 2
    return emit_report(report, json_output=args.json)


if __name__ == "__main__":
    sys.exit(_main())
