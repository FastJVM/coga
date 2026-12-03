"""`coga mark <state> <slug>` — change a ticket's status.

Four subcommands: `mark active`, `mark paused`, `mark done`, and `mark
canceled`. Each verb is
the literal `status` value it sets, so the command shape mirrors the
frontmatter field.

Launching writes no status: an `active` ticket stays `active` while its step
runs. On a workflow's final step, `coga bump` delegates to the same shared `mark_done`
finalizer used here.
"""

from __future__ import annotations

import sys

import typer

from coga import pr_assist
from coga.commands.common import (
    completion_identity,
)
from coga.config import Config, ConfigError, load_config
from coga.lifecycle import CANCELABLE_STATUSES
from coga.mark import (
    BlackboardNeedsSynthesis,
    MainAgentUnavailable,
    CancellationError,
    RequiredExtensionMissing,
    WorkflowMissing,
)
from coga.mark import format_blackboard_synthesis_refusal
from coga.mark import mark_active as _mark_active
from coga.mark import mark_canceled as _mark_canceled
from coga.mark import mark_done as _mark_done
from coga.mark import mark_paused as _mark_paused
from coga.repl_supervisor import emit_done_marker
from coga.step_scripts import StepScriptError, finish_transition, preflight_exit, run_exit_after_transition
from coga.paths import RepoResourceUnreadable
from coga.notification import preflight_post
from coga.tasks import TaskNotFoundError, TaskRef, read_ticket, resolve_task
from coga.validate import TaskValidationError
from coga.workflow import WorkflowError

app = typer.Typer(
    name="mark",
    help="Change a ticket's status (active / paused / done / canceled).",
    no_args_is_help=True,
    add_completion=False,
)


_ACTIVE_FROM = {"draft", "paused"}
_PAUSED_FROM = {"active"}
_DONE_FROM = {"active"}
_CANCELED_FROM = set(CANCELABLE_STATUSES)


@app.command("active")
def active(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
    message: str | None = typer.Option(
        None,
        "--message",
        help="Optional FYI to piggy-back on the state-transition broadcast.",
    ),
) -> None:
    """Set status to `active`. Allowed from `draft` or `paused`."""
    cfg, ref, ticket = _load(task)
    _require_message_nonempty(message)
    _check_transition(ref.id_slug, ticket.status, _ACTIVE_FROM, "active")

    suffix = f" — {message}" if message else ""
    actor = f"human:{cfg.current_user}"
    log_message = f"activated ({ticket.status} → active){suffix}"

    try:
        _mark_active(
            cfg, ref, ticket,
            actor=actor,
            log_message=log_message,
            echo=f"{ref.id_slug}: active",
        )
    except WorkflowMissing:
        _bail(
            f"Cannot activate {ref.id_slug}: ticket has no workflow. A "
            "workflow-less ticket has no steps and can't be advanced via "
            "`coga bump`. Set `workflow: <name>` in `ticket.md` (see "
            f"coga/workflows/) or run `coga ticket {ref.id_slug}` to "
            "fill it in, then retry."
        )
    except WorkflowError as exc:
        _bail(
            f"Cannot activate {ref.id_slug}: its `workflow:` ref could not "
            f"be frozen — {exc}"
        )
    except MainAgentUnavailable as exc:
        _bail(f"Cannot activate {ref.id_slug}: {exc}")
    except RequiredExtensionMissing as exc:
        names = ", ".join(repr(f) for f in exc.fields)
        _bail(
            f"Cannot activate {ref.id_slug}: required extension field(s) "
            f"empty: {names}. Fill them in `ticket.md` then retry."
        )
    except BlackboardNeedsSynthesis as exc:
        _bail(
            format_blackboard_synthesis_refusal(
                ref.id_slug, action="activate", reason=exc.reason
            )
        )
    except RepoResourceUnreadable as exc:
        _bail(f"Cannot activate {ref.id_slug}: {exc}")
    except TaskValidationError as exc:
        _bail(str(exc))


@app.command("paused")
def paused(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
    message: str | None = typer.Option(
        None,
        "--message",
        help="Optional FYI to piggy-back on the state-transition broadcast.",
    ),
) -> None:
    """Set status to `paused`. Allowed from `active`."""
    cfg, ref, ticket = _load(task)
    _require_message_nonempty(message)
    _check_transition(ref.id_slug, ticket.status, _PAUSED_FROM, "paused")
    assist = _assist_session(cfg, ref)

    suffix = f" — {message}" if message else ""
    log_message = f"paused ({ticket.status} → paused){suffix}"

    try:
        _mark_paused(
            cfg, ref, ticket,
            actor=_actor(cfg, assist),
            log_message=log_message,
            echo=f"{ref.id_slug}: paused",
        )
    except TaskValidationError as exc:
        _bail(str(exc))


@app.command("done")
def done(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
    message: str | None = typer.Option(
        None,
        "--message",
        help="Optional FYI to piggy-back on the state-transition broadcast.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Finish even if a direct/body ticket committed product code that "
        "won't reach the control branch (the code will stay stranded).",
    ),
) -> None:
    """Set status to `done`. Allowed from `active`.

    For a stateless `bootstrap/<name>` command ticket, end that command's
    supervised session instead: no ticket changes, only an audit line.
    """
    if task.startswith(_BOOTSTRAP_PREFIX):
        _finish_stateless_command(task, message=message, force=force)
        return
    cfg, ref, ticket = _load(task)
    _require_message_nonempty(message)
    _check_transition(ref.id_slug, ticket.status, _DONE_FROM, "done")
    # `done` posts its outcome live with `fatal=False`, so an unresolved
    # webhook discovered after the write is reported and dropped rather than
    # crashing the session-ending command; this is the one place a
    # misconfigured channel can still refuse.
    preflight_post(cfg)
    assist = _assist_session(cfg, ref)

    suffix = f" — {message}" if message else ""
    actor, finisher = completion_identity(
        cfg, ref, ticket, assist_agent=assist.agent if assist else None
    )
    log_message = f"task done{suffix}"
    # A workflow-less ticket has no current step, so collapse the transition.
    prev = ticket.current_step()
    transition = f": {prev['name']} → done" if prev else ""
    slack_text = (
        f"🎉 {finisher} finished *{ref.id_slug}* "
        f"\"{ticket.title}\"{transition}{suffix}"
    )

    try:
        preflight_exit(cfg, ticket.workflow)
        _mark_done(
            cfg, ref, ticket,
            actor=actor,
            log_message=log_message,
            slack_text=slack_text,
            image_url=cfg.gif_for("done"),
            echo=f"{ref.id_slug}: done",
            force=force,
        )
    except (StepScriptError, TaskValidationError) as exc:
        _bail(str(exc))

    # `mark done` is a session-end transition; tell a supervising
    # `coga launch` to tear down the agent's REPL. Other `mark`
    # transitions (active / paused) are not terminal and intentionally
    # skip the marker. The task's `id_slug` scopes the signal to this
    # ticket (see `emit_done_marker`) — worktree-independent, unlike a
    # resolved path, so it matches whichever checkout the command runs in.
    exit_code = run_exit_after_transition(cfg, ref, ticket.workflow)
    emit_done_marker(session_id=ref.id_slug)
    finish_transition(exit_code)


@app.command("canceled")
def canceled(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
    message: str = typer.Option(
        ...,
        "--message",
        help="Required reason for cancellation; persisted in the audit log.",
    ),
) -> None:
    """Set status to `canceled`. Allowed from every non-terminal status."""
    cfg, ref, ticket = _load(task)
    reason = message.strip()
    if not reason:
        _bail("--message cannot be empty")
    _check_transition(ref.id_slug, ticket.status, _CANCELED_FROM, "canceled")
    preflight_post(cfg)
    assist = _assist_session(cfg, ref)

    canceler = assist.agent if assist is not None else cfg.current_user

    try:
        preflight_exit(cfg, ticket.workflow)
        _mark_canceled(
            cfg,
            ref,
            ticket,
            actor=_actor(cfg, assist),
            reason=reason,
            slack_text=(
                f"🚫 {canceler} canceled *{ref.id_slug}* "
                f'"{ticket.title}": {reason}'
            ),
            image_url=cfg.gif_for("canceled"),
            echo=f"{ref.id_slug}: canceled — {reason}",
        )
    except (CancellationError, StepScriptError, TaskValidationError) as exc:
        _bail(str(exc))

    # Cancellation is terminal and can happen from inside a launched agent
    # session. Release the same supervisor sentinel as `mark done` / `block`.
    exit_code = run_exit_after_transition(cfg, ref, ticket.workflow)
    emit_done_marker(session_id=ref.id_slug)
    finish_transition(exit_code)


# --- stateless command completion ----------------------------------------------

_BOOTSTRAP_PREFIX = "bootstrap/"
STATELESS_DONE_LOG = "done (stateless command)"


def _finish_stateless_command(task: str, *, message: str | None, force: bool) -> None:
    """End a stateless agent-backed command's session after its audit line lands.

    A bootstrap target has no ticket, workflow or status to change, so this is
    only the completion boundary `bump`/`block` give ordinary tickets. The
    marker is requested only once the audit line is confirmed on control (or
    appended locally with Git disabled); a publication miss keeps the line,
    exits 75, and leaves the session open.
    """
    from coga.bump import OperatorResolutionError, resolve_main_agent
    from coga.logfile import append_log
    from coga.tasks import BootstrapRef, resolve_target

    if message is not None or force:
        _bail(
            "mark done on a bootstrap/<name> command takes no --message or "
            "--force; post any roll-up with `coga slack` first."
        )
    try:
        cfg = load_config()
    except ConfigError as exc:
        _bail(str(exc))
    try:
        ref = resolve_target(cfg, task)
    except TaskNotFoundError as exc:
        _bail(str(exc))
    assert isinstance(ref, BootstrapRef)
    ticket = read_ticket(ref)
    # Lifecycle exception (owner decision): the command ticket's configured
    # agent is credited, as `coga slack` credits it, since a stateless command
    # has no supervised task identity to verify.
    try:
        operator = resolve_main_agent(
            cfg,
            ticket.agent,
            task_label=ref.id_slug,
            allow_prospective_default="agent" not in ticket.frontmatter,
        )
    except OperatorResolutionError as exc:
        _bail(str(exc))
    actor = f"agent:{operator}" if operator else f"human:{cfg.current_user}"

    append_log(cfg, ref.id_slug, actor, STATELESS_DONE_LOG)
    typer.echo(f"{ref.id_slug}: done")
    emit_done_marker(session_id=ref.id_slug)


# --- helpers -----------------------------------------------------------------


def _load(task: str):
    try:
        cfg = load_config()
    except ConfigError as exc:
        _bail(str(exc))

    try:
        ref = resolve_task(cfg, task)
    except TaskNotFoundError as exc:
        _bail(str(exc))

    return cfg, ref, read_ticket(ref)


def _assist_session(cfg: Config, ref: TaskRef) -> pr_assist.AssistSession | None:
    """The inherited human-step assist identity, if this command runs in one."""
    return pr_assist.assist_session_from_env(cfg, ref)


def _actor(cfg: Config, assist: pr_assist.AssistSession | None) -> str:
    return f"agent:{assist.agent}" if assist is not None else f"human:{cfg.current_user}"


def _require_message_nonempty(message: str | None) -> None:
    if message is not None and not message.strip():
        _bail("--message cannot be empty")


def _check_transition(
    id_slug: str, current: str, allowed_from: set[str], target: str
) -> None:
    if current == target:
        _bail(f"Task {id_slug} is already {target!r}.")
    if current not in allowed_from:
        allowed = " or ".join(repr(s) for s in sorted(allowed_from))
        _bail(
            f"Task {id_slug} is {current!r}; mark {target} requires {allowed}."
        )


def _bail(msg: str, *, exit_code: int = 2) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(exit_code)
