"""`coga delete` — remove a task directory from the working tree.

Both the command and the registered recipe use coga.delete_task.
"""

from __future__ import annotations

import sys

import typer

from coga.config import ConfigError, load_config
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.inbound_refs import find_live_references, format_warning
from coga.tasks import TaskNotFoundError, resolve_task


def delete(
    task: str = typer.Argument(..., help="Task ID or id-slug."),
) -> None:
    """Remove a task directory. Recovery is via `git restore`.

    Afterwards, warns on stderr about live links to the removed task.
    """
    try:
        cfg = load_config()
    except ConfigError as exc:
        _bail(str(exc))

    try:
        ref = resolve_task(cfg, task)
    except TaskNotFoundError as exc:
        _bail(str(exc))

    scan = find_live_references(cfg, ref)
    try:
        output = run_delete_task(cfg, ref)
    except DeleteTaskError as exc:
        _bail(str(exc))
    if output:
        typer.echo(output, nl=False)
    warning = format_warning("delete", scan)
    if warning:
        typer.secho(warning, fg=typer.colors.YELLOW, err=True)


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(2)
