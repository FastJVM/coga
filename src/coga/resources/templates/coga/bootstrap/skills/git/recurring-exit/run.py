"""`exit` step script for recurring periods.

Coga runs this after every step change (`coga bump`, `coga mark done|canceled`,
`coga block`, and the recurring runner's own completion of a delegated period)
of a period whose workflow declares `exit: git/recurring-exit`. It publishes
only the period ticket and its own `coga/log.md` lines, serviced-period ledger
lines included, as one commit on `<remote>/<base>` built in a temporary index,
then fast-forwards the local base when it can. It never commits, pushes or
switches code: a job that changed code publishes that itself.

Outside a Git work tree, or with no remote to publish to, it only says so. It
stops at the first Git failure, a rejected push included, with Git's message
and local state intact. Nothing retries.
"""

from __future__ import annotations

import os
import sys

from coga.taskfile import TaskFileError
from coga_edge.ticket_git import (
    TicketGitError,
    branch_remote,
    current_branch,
    dev_record,
    fast_forward_base,
    inside_work_tree,
    publish_ticket,
    ticket_paths,
)

PREFIX = "recurring-exit"


def exit_() -> int:
    if not inside_work_tree():
        print(f"{PREFIX}: not a Git work tree; nothing published", file=sys.stderr)
        return 0
    paths = ticket_paths()
    slug = os.environ["COGA_TASK_SLUG"]
    if not paths.ticket.is_file():
        raise TicketGitError(f"ticket {paths.ticket_rel} is missing; nothing to publish")
    fields = dev_record(paths.ticket)
    if fields.get("branch"):
        raise TicketGitError(
            f"`## Dev` records branch: {fields['branch']}; a recurring period "
            "never runs on a ticket branch, so nothing was published"
        )
    base = fields.get("base") or current_branch()
    if not base:
        raise TicketGitError("HEAD is detached and `## Dev` records no base; nothing published")
    remote = fields.get("remote") or branch_remote(base)
    if remote is None:
        print(f"{PREFIX}: `{base}` has no remote; nothing published", file=sys.stderr)
        return 0
    commit = publish_ticket(paths, slug=slug, remote=remote, base=base)
    if commit is None:
        print(f"{PREFIX}: `{remote}/{base}` already has this period's state", file=sys.stderr)
        return 0
    fast_forward_base(paths, base, commit, prefix=PREFIX)
    print(f"{PREFIX}: published {paths.task_rel} to `{remote}/{base}`", file=sys.stderr)
    return 0


def main(argv: list[str]) -> int:
    if argv:
        print("usage: run.py", file=sys.stderr)
        return 2
    try:
        return exit_()
    except TicketGitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
