"""`coga unblock` — record the answer and release blocked work.

Unblocking resolves the open asks and sets a `blocked` ticket back to
`active`. It does not prepare the ticket for launch: the next `coga launch`
checks readiness (workflow, description, routing) and names any fix. So an
ask on a still-undesigned stub can be answered here and the stub finished
afterwards.
"""

from __future__ import annotations

import os

import typer

from coga.blackboard import Blocker, open_blockers, parse_blockers_text, resolve_open_blockers_text
from coga.config import Config, ConfigError, load_config
from coga.logfile import append_log
from coga.task_env import INVOKING_AGENT_ENV
from coga.taskfile import TaskFileError, split_body, with_blackboard
from coga.tasks import (
    TaskLayoutError, TaskNotFoundError, TaskRef, list_tasks, read_ticket, resolve_task,
)
from coga.ticket import Ticket, TicketError
from coga.validate import TaskValidationError, validate_task_dir


app = typer.Typer(add_completion=False)


class _UnblockError(Exception):
    """A single ticket could not be unblocked (reported, loop continues)."""


@app.command()
def unblock(
    task: str | None = typer.Argument(
        None, help="Task ID or id-slug. Omit when using --all."
    ),
    answer: str | None = typer.Option(
        None,
        "--answer",
        help="Answer or resolution to record for all open blockers.",
    ),
    all_blocked: bool = typer.Option(
        False,
        "--all",
        help="Walk every blocked task, show its cause, and prompt for an "
        "answer per ticket (blank to skip).",
    ),
) -> None:
    """Resolve open blockers and release the ticket to `active`."""
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)
    try:
        cfg = load_config()
    except ConfigError as exc:
        _bail(str(exc))

    if all_blocked and task is not None:
        _bail("Pass a task id or --all, not both.")
    if not all_blocked and task is None:
        _bail("Provide a task id, or --all to walk every blocked task.")
    if all_blocked and answer is not None:
        _bail(
            "--answer is per-ticket; omit it with --all and answer each task "
            "when prompted."
        )

    if all_blocked:
        _unblock_all(cfg)
        return

    try:
        ref = resolve_task(cfg, task)
    except (TaskNotFoundError, TaskLayoutError) as exc:
        _bail(str(exc))

    try:
        asks = None
        if answer is None:
            asks = _check_unblockable(ref, read_ticket(ref))
            typer.echo(f"Open blocker(s) for {ref.id_slug}:")
            for blocker in asks:
                typer.echo(f"- {blocker.reason}")
            answer = typer.prompt("Answer/resolution")
        answer = answer.strip()
        if not answer:
            _bail("--answer cannot be empty")
        _apply_unblock(cfg, ref, answer, asks)
    except (TaskFileError, TicketError, _UnblockError) as exc:
        _bail(str(exc))


def _unblock_all(cfg: Config) -> None:
    """Interactively walk every blocked task, answering each in turn."""
    blocked: list[TaskRef] = []
    try:
        refs = list_tasks(cfg)
    except TaskLayoutError as exc:
        _bail(str(exc))
    for ref in refs:
        try:
            ticket = read_ticket(ref)
        except TicketError:
            continue
        if ticket.status == "blocked":
            blocked.append(ref)

    if not blocked:
        typer.echo("No blocked tasks.")
        return

    typer.echo(f"{len(blocked)} blocked task(s). Blank answer skips a task.")
    unblocked = 0
    skipped = 0
    for ref in blocked:
        typer.echo("")
        typer.echo(f"=== {ref.id_slug} ===")
        try:
            blockers = open_blockers(ref.ticket_path)
        except (OSError, TaskFileError) as exc:
            typer.secho(f"{ref.id_slug}: {exc}", fg=typer.colors.RED, err=True)
            skipped += 1
            continue
        if blockers:
            for blocker in blockers:
                typer.echo(f"- {blocker.reason}")
        else:
            typer.echo("(blocked; no open blocker recorded)")

        answer = typer.prompt(
            "Answer/resolution", default="", show_default=False
        ).strip()
        if not answer:
            typer.echo(f"skipped {ref.id_slug}")
            skipped += 1
            continue

        try:
            _apply_unblock(cfg, ref, answer, blockers)
            unblocked += 1
        except _UnblockError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            skipped += 1

    typer.echo("")
    typer.echo(f"Unblocked {unblocked}, skipped {skipped}.")


def _check_unblockable(ref: TaskRef, ticket: Ticket) -> list[Blocker]:
    if ticket.status not in {"blocked", "active"}:
        raise _UnblockError(
            f"Task {ref.id_slug} is {ticket.status!r}; unblock requires "
            "'blocked' (or 'active' with open asks)."
        )
    region = split_body(ticket.body)[1] or ""
    asks = [b for b in parse_blockers_text(region) if not b.resolved]
    if not asks:
        raise _UnblockError(
            f"Task {ref.id_slug} is {ticket.status} but has no open blockers."
        )
    return asks


def _apply_unblock(
    cfg: Config, ref: TaskRef, answer: str, prompted_asks: list[Blocker] | None,
) -> None:
    """Resolve asks and update the ticket in one local write."""
    # Credit who ran the command, not the step's operator: a person may answer
    # an agent step from their own terminal.
    agent = os.environ.get(INVOKING_AGENT_ENV)
    actor = f"agent:{agent}" if agent else f"human:{cfg.current_user}"
    try:
        ticket = read_ticket(ref)
        asks = _check_unblockable(ref, ticket)
        if prompted_asks is not None and asks != prompted_asks:
            raise _UnblockError(f"Open asks changed for {ref.id_slug}. Review them and answer again.")
        prior = ticket.status
        region = split_body(ticket.body)[1] or ""
        resolved = resolve_open_blockers_text(region, actor, answer)
        ticket.body = with_blackboard(ticket.body, resolved)

        if prior == "blocked":
            ticket.frontmatter["status"] = "active"
            # An answer can release a ticket whose workflow no longer resolves.
            # Keep reporting other ticket errors at the transition.
            errors = [
                issue for issue in validate_task_dir(cfg, ref, ticket_override=ticket)
                if issue.severity == "error" and issue.kind != "broken-workflow"
            ]
            if errors:
                raise TaskValidationError(errors, action="unblock")
        ticket.write(ref.ticket_path)
        status = ticket.status
        detail = f"{prior} → {status}" if prior != status else f"asks resolved, still {status}"
        append_log(cfg, ref.id_slug, actor, f"unblocked ({detail}): {answer}")
        if prior == status:
            typer.echo(f"{ref.id_slug}: open asks resolved (still {status})")
        else:
            typer.echo(f"{ref.id_slug}: {status} (unblocked)")
    except (TaskFileError, TaskValidationError, TicketError) as exc:
        raise _UnblockError(str(exc)) from exc


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(2)


if __name__ == "__main__":
    app(prog_name="coga unblock")
