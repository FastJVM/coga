"""`coga sync` — run a ticket's workflow `exit` step script on demand."""

from __future__ import annotations

import sys

import typer

from coga.config import ConfigError, load_config
from coga.step_scripts import StepScriptError, run_exit_script, step_script_ref
from coga.tasks import TaskNotFoundError, read_ticket, resolve_task
from coga.ticket import TicketError


def sync(
    task: str = typer.Argument(..., help="Task ID or id-slug (any unique prefix)."),
) -> None:
    """Run the ticket's workflow `exit` script now, as a step change would.

    The manual publish path, for example after a rejected push or offline
    work. It writes no lifecycle state: the script gets the same ticket
    environment the kernel gives it after `bump`, `mark done|canceled` or
    `block`. Success clears a recorded `exit` failure; failure records one.
    """
    try:
        cfg = load_config()
        ref = resolve_task(cfg, task)
        workflow = read_ticket(ref).workflow
        skill = step_script_ref(cfg, workflow, "exit")
    except (ConfigError, TaskNotFoundError, TicketError, StepScriptError) as exc:
        _bail(str(exc))
    if skill is None:
        name = workflow.get("name") if isinstance(workflow, dict) else workflow
        what = f"workflow {name!r}" if name else "its workflow"
        _bail(
            f"{ref.id_slug}: {what} declares no `exit` step script; "
            "there is nothing to sync."
        )
    typer.echo(f"{ref.id_slug}: running exit script {skill!r}")
    code = run_exit_script(cfg, ref, workflow, after_transition=False)
    if code:
        sys.stdout.flush()
        raise typer.Exit(code)


def _bail(message: str) -> None:
    typer.secho(message, fg=typer.colors.RED, err=True)
    raise typer.Exit(2)
