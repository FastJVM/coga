"""`enter` step script for recurring periods.

A recurring run executes in the temporary worktree its sweep or named launch
created (`coga/recurring` "Checkout policy"), and that command publishes it
when it ends, so there is nothing to check or record before a step. The
script refuses only a run whose `## Dev` records a ticket branch: a
recurring period never runs on one. A job that needs another branch creates
it inside the worktree and returns to the detached `HEAD`.
"""

from __future__ import annotations

import sys

from coga.paths import script_library

sys.path.insert(0, str(script_library("git/_lib")))
from ticket_git import TicketGitError, dev_record, inside_work_tree, ticket_paths

PREFIX = "recurring-enter"


def enter() -> int:
    if not inside_work_tree():
        return 0
    branch = dev_record(ticket_paths().ticket).get("branch")
    if branch:
        raise TicketGitError(
            f"`## Dev` records branch: {branch}; a recurring period never runs "
            "on a ticket branch"
        )
    return 0


def main(argv: list[str]) -> int:
    if argv:
        print("usage: run.py", file=sys.stderr)
        return 2
    try:
        return enter()
    except TicketGitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
