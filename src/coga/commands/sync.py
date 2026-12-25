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
    """Publish Coga state or run one ticket's `exit` script.

    With no argument, run the session exit script (default `git/session-exit`)
    and return its exit code. Use this to retry a failed session publish.
    Inside a launch, the default script publishes only Coga state.

    From a shell, the default script checks the branch and index first.
    Staged Coga state or a detached HEAD stops it before publication.
    After publishing state it commits all other changes, including
    untracked files Git does not ignore. On a feature branch it keeps the
    commit local and switches to the base. On the base it pushes directly
    without a PR. Check for secrets before running. The report lists every
    file committed.

    With a ticket, run its workflow `exit` script as a step change would,
    for example after a rejected push or offline work. This leaves lifecycle
    state unchanged and gives the script the same ticket environment as
    `bump`, `mark done|canceled` or `block`. Success clears a recorded
    `exit` failure. A failure records one.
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
