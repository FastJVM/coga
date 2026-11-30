"""Reassign a ticket’s human owner and record the change locally."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer

from coga.config import ConfigError, load_config
from coga.lifecycle import TERMINAL_STATUSES
from coga.logfile import append_log
from coga.repl_supervisor import EXPECTED_TASK_ENV
from coga.tasks import TaskNotFoundError, read_ticket, resolve_task
from coga.ticket import Ticket
from coga.validate import TaskValidationError, assert_task_valid


def owner(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
    name: str = typer.Argument(..., help="Coga name of the new owner."),
) -> None:
    """Set `owner:` to NAME. Preserve status and step. Terminal records cannot
    be reassigned."""
    name = name.strip()
    if not name:
        _bail("owner name cannot be empty")

    try:
        cfg = load_config()
    except ConfigError as exc:
        _bail(str(exc))

    try:
        ref = resolve_task(cfg, task)
    except TaskNotFoundError as exc:
        _bail(str(exc))

    ticket = read_ticket(ref)
    previous = ticket.owner
    if ticket.status in TERMINAL_STATUSES:
        _bail(
            f"Task {ref.id_slug} is {ticket.status!r}; a finished record keeps "
            "the owner it finished under."
        )
    expected_task = os.environ.get(EXPECTED_TASK_ENV)
    # The supervisor witnesses an absolute task path. The task metadata
    # also carries its path-qualified slug across feature-checkout changes;
    # use that only to refuse, never to authorize a mutation.
    own_session = (
        expected_task is not None
        and Path(expected_task).resolve() == ref.path.resolve()
    ) or os.environ.get("COGA_TASK_SLUG") == ref.id_slug
    if os.environ.get("COGA_SUPERVISED") and own_session:
        _bail(f"Stop this ticket's supervised session before reassigning {ref.id_slug}.")
    if previous == name:
        _bail(f"Task {ref.id_slug} is already owned by {name!r}.")

    # Validate the prospective ticket before writing, so a refused
    # reassignment leaves nothing on disk to reconcile (the idiom
    # `coga-dev/codebase/gotchas` prescribes for config-dependent writers).
    prospective = Ticket(frontmatter=dict(ticket.frontmatter), body=ticket.body)
    prospective.frontmatter["owner"] = name
    try:
        assert_task_valid(cfg, ref, action="owner", ticket_override=prospective)
    except TaskValidationError as exc:
        _bail(str(exc))

    prospective.write(ref.ticket_path)
    append_log(cfg, ref.id_slug, f"human:{cfg.current_user}", f"owner {previous!r} → {name!r}")
    typer.echo(f"{ref.id_slug}: owner {previous} → {name}")


def _bail(msg: str, *, exit_code: int = 2) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(exit_code)
