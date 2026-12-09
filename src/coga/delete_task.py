"""The single implementation of Coga task deletion.

Both `coga delete` and `coga run delete-task` remove the resolved local
task. Recovery is via `git restore` when the task was committed.

A task is a `<slug>/` directory holding `ticket.md`; deletion removes that
one task directory and nothing else, after confirming it holds the ticket.
First every ticket log in the tree (the ticket's and each nested ticket's
`events.log`) moves to `coga/log/retired/<ref>.log`, so its history outlives
the ticket (`logfile.retire_ticket_logs`). A failed move stops before anything
is removed; logs already moved stay moved and a retry finishes.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from coga.config import Config
from coga.logfile import retire_ticket_logs
from coga.tasks import TaskNotFoundError, TaskRef, resolve_task


class DeleteTaskError(RuntimeError):
    """Task deletion refused to remove its target, or could not complete it."""


def run_delete_task(cfg: Config, ref: TaskRef) -> str:
    """Delete one resolved task and return the report line."""
    ticket = ref.ticket_path
    try:
        if not ticket.is_file():
            raise DeleteTaskError(f"{ticket} is not a file — refusing to delete")
        if ticket.name != "ticket.md":
            raise DeleteTaskError(
                f"{ticket} is not a task's `ticket.md` — refusing to delete"
            )
        target = ticket.parent
        retire_ticket_logs(cfg, target)
        shutil.rmtree(target)
    except OSError as exc:
        raise DeleteTaskError(f"could not delete {ticket}: {exc}") from exc

    return f"{ref.id_slug}: deleted {target}\n"


def run_delete_task_recipe(cfg: Config, argv: list[str]) -> int:
    """Remove one task from the working tree."""
    if len(argv) != 1 or not argv[0].strip():
        sys.stderr.write(
            "Usage: coga run delete-task <task> — exactly one task ref is "
            f"required (got {len(argv)}).\n"
        )
        return 2

    try:
        ref = resolve_task(cfg, argv[0].strip())
    except TaskNotFoundError as exc:
        sys.stderr.write(f"delete-task: {exc}\n")
        return 2

    try:
        report = run_delete_task(cfg, ref)
    except DeleteTaskError as exc:
        sys.stderr.write(f"delete-task: {exc}\n")
        return 2

    sys.stdout.write(report)
    return 0


__all__ = ["DeleteTaskError", "run_delete_task", "run_delete_task_recipe"]
