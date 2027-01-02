"""`exit` step script for branch workflows.

Coga runs this after every step change (`coga bump`, `coga mark done|canceled`,
`coga block`), and when a launched session ends without one, for a ticket whose
workflow declares `exit: git/ticket-exit`:

1. On the ticket branch, check that the base's copy of the ticket's
   `events.log` is one this checkout extends, then commit everything except
   `<coga root>/tasks/**` and `<coga root>/log/**`, and push the branch,
   using a lease and a reflog check so a rebased branch can replace its
   published tip.
2. Switch back to the base, carrying the live ticket and pending `coga/log/`
   files, and dropping other changed Coga state the local base already holds.
3. Publish only this ticket and its `events.log`: one commit on
   `<remote>/<base>`, built in a temporary index, pushed as
   `<oid>:<base>`; fast-forward the local base when possible.

It stops at the first Git failure, a rejected push included, with Git's
message and local state intact. Nothing retries.
"""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

from coga.recurring_checkout import recurring_target
from coga.taskfile import TaskFileError
from coga.ticket import Ticket, TicketError
from coga.paths import script_library

sys.path.insert(0, str(script_library("git/_lib")))
from ticket_git import (
    TicketGitError,
    TicketPaths,
    check_ticket_log,
    current_branch,
    dev_record,
    fast_forward_base,
    git,
    out,
    publish_ticket,
    ref_tip,
    require_unstaged_carried_paths,
    run_op,
    switch_carrying,
    ticket_paths,
)
sys.path.append(str(script_library("git/session-exit")))
from session_publish import SessionPublishError, StatePaths
from sync_checkout import published_state

PREFIX = "ticket-exit"


def handoff_message(slug: str, paths: TicketPaths) -> str:
    try:
        parsed = Ticket.read(paths.ticket)
        step = parsed.current_step()
    except (OSError, UnicodeError, TicketError):
        return f"{slug}: step handoff"
    if step is not None:
        return f"{slug}: handoff at {step['name']}"
    return f"{slug}: handoff ({parsed.status})"


def commit_code(paths: TicketPaths, slug: str) -> None:
    code_paths = (
        "--", ":(top)", f":(top,literal,exclude){paths.tasks_rel}",
        f":(top,literal,exclude){paths.logs_rel}",
    )
    run_op(
        "git add -A (without ticket state)", "-C", str(paths.top), "add", "-A",
        *code_paths,
    )
    staged = git("-C", str(paths.top), "diff", "--cached", "--quiet",
                 *code_paths, check=False)
    if staged.returncode == 1:
        run_op("git commit", "-C", str(paths.top), "commit", "--only", "-q", "-m",
               handoff_message(slug, paths), *code_paths)
    elif staged.returncode:
        raise TicketGitError(f"git diff --cached --quiet failed: {staged.stderr.strip()}")


def published_elsewhere(paths: TicketPaths, base: str) -> list[str]:
    """Changed Coga state a publish during the session already put on the base."""
    if ref_tip(f"refs/heads/{base}") is None:  # the switch creates it
        return []
    try:
        return published_state(StatePaths(paths.top, paths.tasks_rel, paths.logs_rel), base)
    except SessionPublishError as exc:
        raise TicketGitError(str(exc)) from exc


def exit_() -> int:
    paths = ticket_paths()
    slug = os.environ["COGA_TASK_SLUG"]
    if not paths.ticket.is_file():
        raise TicketGitError(f"ticket {paths.ticket_rel} is missing; nothing to publish")
    start = current_branch()
    fields = dev_record(paths.ticket)
    if not start:
        target = recurring_target(Path(os.environ["COGA_COGA_OS_ROOT"]))
        if (target == (fields.get("remote"), fields.get("base"))
                and fields.get("pr") and Ticket.read(paths.ticket).status == "done"):
            print(f"{PREFIX}: recurring run will publish {slug}", file=sys.stderr)
            return 0
        raise TicketGitError("HEAD is detached; nothing was committed or published")

    branch = fields.get("branch")
    if branch:
        base, remote = fields.get("base"), fields.get("remote")
        if not base or not remote:
            raise TicketGitError(
                f"`## Dev` records branch: {branch} without base: or remote:"
            )
        if start == branch:
            require_unstaged_carried_paths(paths)
            # Refuse a diverged ticket log before anything is committed or pushed.
            out("fetch", "--quiet", remote, base)
            parent = ref_tip(f"refs/remotes/{remote}/{base}")
            if parent is not None:
                check_ticket_log(paths, parent)
            commit_code(paths, slug)
            # Push only what the remote lacks: after a merge the host may have
            # deleted the branch, and a no-op push would recreate it.
            head = f"refs/heads/{branch}"
            if ref_tip(head) != ref_tip(f"refs/remotes/{remote}/{branch}"):
                # An explicit expected OID disables --force-if-includes. Let
                # Git check the tracking ref against the local branch reflog
                # so a fetch alone cannot authorize overwriting another push.
                run_op(f"git push {remote} {branch}", "push", "-u",
                       f"--force-with-lease={head}", "--force-if-includes",
                       "--", remote, head)
            switch_carrying(paths, base, "--", base,
                            published=published_elsewhere(paths, base))
            print(f"{PREFIX}: pushed `{branch}` and returned to `{base}`", file=sys.stderr)
        elif start != base:
            raise TicketGitError(
                f"HEAD is on `{start}`, neither the ticket branch `{branch}` nor "
                f"its base `{base}`; nothing was committed or published"
            )
    else:
        # Not entered yet (an owner step before any launch): the ticket
        # lives on the current branch, which is its base.
        base = start
        remote = out(
            "for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{start}"
        ) or "origin"

    commit = publish_ticket(paths, slug=slug, remote=remote, base=base)
    if commit is None:
        print(f"{PREFIX}: `{remote}/{base}` already has this ticket's state", file=sys.stderr)
        return 0
    fast_forward_base(paths, base, commit)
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
    # Unwind on SIGTERM too, so a switch in progress puts the live ticket back.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main(sys.argv[1:]))
