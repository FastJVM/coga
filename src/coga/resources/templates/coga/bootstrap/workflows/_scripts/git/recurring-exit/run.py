"""`exit` step script for recurring runs.

Coga runs this with no arguments after every step change (`coga bump`,
`coga mark done|canceled`, `coga block`, and the recurring runner's own
completion of a delegated run) of a run whose workflow declares
`exit: git/recurring-exit`. It never commits or pushes: the run executes in
a temporary worktree whose final push publishes everything the run changed
(`coga/recurring` "Checkout policy"). When the run is `done`, it deletes the
run from the working tree as `coga delete` would, retiring its logs, so the
final push publishes the removal.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from coga.config import ConfigError, load_config
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.tasks import TaskNotFoundError, resolve_task
from coga.ticket import Ticket, TicketError

PREFIX = "recurring-exit"


class RecurringExitError(Exception):
    """The finished run could not be deleted; the message says why."""


def exit_() -> int:
    slug = os.environ["COGA_TASK_SLUG"]
    ticket = Path(os.environ["COGA_TASK_TICKET"])
    try:
        done = Ticket.read(ticket).status == "done"
    except (OSError, TicketError) as exc:
        raise RecurringExitError(f"cannot read {ticket}: {exc}") from exc
    if not done or slug.split("/")[:-1] != ["recurring"]:
        return 0
    try:
        cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)
        print(run_delete_task(cfg, resolve_task(cfg, slug)).strip(), file=sys.stderr)
    except (ConfigError, TaskNotFoundError, DeleteTaskError) as exc:
        raise RecurringExitError(f"could not delete {slug}: {exc}") from exc
    return 0


def main(argv: list[str]) -> int:
    if argv:
        print("usage: run.py", file=sys.stderr)
        return 2
    try:
        return exit_()
    except RecurringExitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
