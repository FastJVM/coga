"""`coga sync` — publish now: the session exit, or one ticket's `exit` script."""

from __future__ import annotations

import sys
from typing import Optional

import typer

from coga.config import ConfigError, load_config
from coga.step_scripts import StepScriptError, run_exit_script, step_script_ref
from coga.tasks import TaskNotFoundError, read_ticket, resolve_task
from coga.ticket import TicketError


def sync(
    task: Optional[str] = typer.Argument(
        None,
        help="Task ID or id-slug (any unique prefix). Omit to publish all "
        "unpublished Coga state now and, from a shell, commit every other change.",
    ),
) -> None:
    """Publish now: all unpublished Coga state, or one ticket's `exit` script.

    With no argument, run the `[session] exit` script (default
    `git/session-exit`) now and exit with its code, even inside another
    `coga` process: it is the retry after a failed session publish. Run from
    a shell, it then commits every other uncommitted change, untracked files
    included. On a feature branch the commit is not pushed and the checkout
    switches to the base. On the base the commit is pushed. It lists every
    file it committed.

    With a ticket, run its workflow `exit` script as a step change would: the
    manual publish path, for example after a rejected push or offline work.
    It writes no lifecycle state: the script gets the same ticket environment
    the kernel gives it after `bump`, `mark done|canceled` or `block`.
    Success clears a recorded `exit` failure; failure records one.
    """
    if task is None:
        try:
            cfg = load_config(require_user=False)
        except ConfigError as exc:
            _bail(str(exc))
        from coga.session import owns_session, run_session_exit

        if not cfg.session_exit:
            typer.echo("[session] exit is empty; session publication is disabled.")
            return
        # Only a sync run from a shell commits other files and leaves the
        # branch; one nested in a launch must not disturb a working agent.
        code = run_session_exit(cfg, ("--leave",) if owns_session() else ())
        if code:
            raise typer.Exit(code)
        return
    try:
        cfg = load_config()
        ref = resolve_task(cfg, task)
        workflow = read_ticket(ref).workflow
        script = step_script_ref(cfg, workflow, "exit")
    except (ConfigError, TaskNotFoundError, TicketError, StepScriptError) as exc:
        _bail(str(exc))
    if script is None:
        name = workflow.get("name") if isinstance(workflow, dict) else workflow
        what = f"workflow {name!r}" if name else "its workflow"
        _bail(
            f"{ref.id_slug}: {what} declares no `exit` step script; "
            "there is nothing to sync."
        )
    typer.echo(f"{ref.id_slug}: running exit script {script!r}")
    code = run_exit_script(cfg, ref, workflow, after_transition=False)
    if code:
        sys.stdout.flush()
        raise typer.Exit(code)


def _bail(message: str) -> None:
    typer.secho(message, fg=typer.colors.RED, err=True)
    raise typer.Exit(2)
