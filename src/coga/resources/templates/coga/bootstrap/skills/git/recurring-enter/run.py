"""`enter` step script for recurring periods.

Coga runs this before each step of a period whose workflow declares
`enter: git/recurring-enter`. A recurring run works in a disposable clone or
linked worktree that the operator prepared on the base (`coga/recurring`
"Checkout policy"), so this script never creates or switches a branch. It
checks that the checkout is on the period's base and has not diverged from
`<remote>/<base>`, and records `base:`/`remote:` under `## Dev` on the first
step. Outside a Git work tree, or with no remote to publish to, it only says
so. It stops at the first refusal or Git failure with local state intact.
"""

from __future__ import annotations

import sys

from coga.blackboard import set_dev_fields
from coga.taskfile import TaskFileError, read_blackboard, replace_blackboard
from coga_edge.ticket_git import (
    TicketGitError,
    branch_remote,
    current_branch,
    dev_record,
    inside_work_tree,
    is_ancestor,
    out,
    ref_tip,
    ticket_paths,
)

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
    base = base or start
    remote = fields.get("remote") or branch_remote(base)
    if remote is None:
        print(f"{PREFIX}: `{base}` has no remote; this period will not be published",
              file=sys.stderr)
    else:
        out("fetch", "--quiet", remote, base)
        tracking = ref_tip(f"refs/remotes/{remote}/{base}")
        if tracking is None:
            raise TicketGitError(f"`{remote}/{base}` does not exist after fetch")
        local = ref_tip(f"refs/heads/{base}")
        if local and local != tracking:
            if is_ancestor(local, tracking):
                print(f"{PREFIX}: local `{base}` is behind `{remote}/{base}`",
                      file=sys.stderr)
            elif not is_ancestor(tracking, local):
                raise TicketGitError(
                    f"local `{base}` and `{remote}/{base}` have diverged; start the "
                    "recurring run from a fresh checkout of the base"
                )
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
    except TicketGitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
