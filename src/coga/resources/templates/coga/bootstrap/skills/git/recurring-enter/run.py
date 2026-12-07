"""`enter` step script for recurring periods.

Coga runs this before each step of a period whose workflow declares
`enter: git/recurring-enter`. A recurring run works in the checkout the sweep
brought to the base (`coga/recurring` "Checkout policy"), so this script
never creates, switches or moves a branch. It
checks that the checkout is on the period's base and has not diverged from
`<remote>/<base>`, and records `base:`/`remote:` under `## Dev` on the first
step, which must start on the repository's base branch, never on a ticket
branch. Outside a Git work tree, or with no remote to publish to, it says so.
It stops at the first refusal or Git failure with local state intact.
"""

from __future__ import annotations

import sys

from coga.blackboard import set_dev_fields
from coga.recurring_checkout import (
    RecurringCheckoutError,
    base_remote,
    current_branch,
    fetch_and_compare,
    inside_work_tree,
    require_base_branch,
)
from coga.taskfile import TaskFileError, read_blackboard, replace_blackboard
from coga.paths import script_skill_library

sys.path.insert(0, str(script_skill_library("git/_lib")))
from ticket_git import TicketGitError, dev_record, ticket_paths

PREFIX = "recurring-enter"


def enter() -> int:
    if not inside_work_tree():
        print(f"{PREFIX}: not a Git work tree; nothing to check", file=sys.stderr)
        return 0
    paths = ticket_paths()
    start = current_branch()
    if not start:
        raise TicketGitError(
            "HEAD is detached; check out the base branch in the recurring "
            "checkout, then launch again"
        )
    fields = dev_record(paths.ticket)
    if fields.get("branch"):
        raise TicketGitError(
            f"`## Dev` records branch: {fields['branch']}; a recurring period "
            "never runs on a ticket branch"
        )
    base = fields.get("base")
    if base and start != base:
        raise TicketGitError(
            f"HEAD is on `{start}`, not the period's base `{base}`; switch back "
            "to the base before the next step"
        )
    remote = fields.get("remote") or base_remote(start)
    if not base:
        require_base_branch(start, remote)
        base = start
    if remote is None:
        print(f"{PREFIX}: `{base}` has no remote; this period will not be published",
              file=sys.stderr)
    else:
        ahead, behind = fetch_and_compare(base, remote)
        if ahead and behind:
            raise TicketGitError(
                f"local `{base}` and `{remote}/{base}` have diverged; start the "
                "recurring run from a fresh checkout of the base"
            )
        if behind:
            print(f"{PREFIX}: local `{base}` is behind `{remote}/{base}`", file=sys.stderr)
    record = {"base": base} if remote is None else {"base": base, "remote": remote}
    if any(fields.get(key) != value for key, value in record.items()):
        region = read_blackboard(paths.ticket)
        replace_blackboard(paths.ticket, set_dev_fields(region, **record))
    return 0


def main(argv: list[str]) -> int:
    if argv:
        print("usage: run.py", file=sys.stderr)
        return 2
    try:
        return enter()
    except (TicketGitError, RecurringCheckoutError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
