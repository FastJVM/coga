"""`exit` step script for recurring runs, and the runner's state publisher.

Coga runs this with no arguments after every step change (`coga bump`,
`coga mark done|canceled`, `coga block`, and the recurring runner's own
completion of a delegated run) of a run whose workflow declares
`exit: git/recurring-exit`. It publishes only the run, its `events.log` and
its own `coga/log.md` lines as one commit on `<remote>/<base>` built in a
temporary index, then fast-forwards the local base when it can. A run whose
status is `done` is published as its removal together with its retired logs,
computed from local state without changing it. Only after that push succeeds
(or when there is nothing to publish to) is the run directory deleted from
the working tree, which retires its logs to exactly the published bytes. A
failed publish leaves the run on disk, unchanged, where the kernel records
`## Step exit failure` for `coga sync` to retry.

`run.py publish-state --state <name>... --remove <run-leaf>... --log-ref <ref>...`
is the recurring runner's own publication, once per sweep or named launch:
the templates' state files (the remote's text above each blackboard fence
plus the local blackboard region), the removal of `done` leftovers the sweep
deleted with their retired logs (or, when a later firing reuses the path, the
replacement run in place of the earlier one), and every local shared-log line
for the given refs.

Neither mode ever commits, pushes or switches code: a job that changed code
publishes that itself. Outside a Git work tree, or with no remote to publish
to, it only says so. It stops at the first Git failure, a rejected push
included, with Git's message and local state intact. Nothing retries.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from coga.config import ConfigError, load_config
from coga.recurring_checkout import RecurringCheckoutError
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.taskfile import TaskFileError
from coga.tasks import TaskNotFoundError, resolve_task
from coga.ticket import Ticket, TicketError
from coga.paths import script_skill_library

sys.path.insert(0, str(script_skill_library("git/_lib")))
from recurring_publication import publish_state
from ticket_git import (
    TicketGitError,
    branch_remote,
    current_branch,
    dev_record,
    fast_forward_base,
    inside_work_tree,
    publish_recurring_run,
    ref_tip,
    ticket_paths,
)

PREFIX = "recurring-exit"


def _delete_run(slug: str) -> None:
    """Delete the finished run from the working tree, as `coga delete` would."""
    try:
        cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)
        print(run_delete_task(cfg, resolve_task(cfg, slug)).strip(), file=sys.stderr)
    except (ConfigError, TaskNotFoundError, DeleteTaskError) as exc:
        raise TicketGitError(f"published, but could not delete {slug}: {exc}") from exc


def exit_() -> int:
    paths = ticket_paths() if inside_work_tree() else None
    slug = os.environ["COGA_TASK_SLUG"]
    ticket = Path(os.environ["COGA_TASK_TICKET"])
    if not ticket.is_file():
        raise TicketGitError(f"ticket {ticket} is missing; nothing to publish")
    try:
        done = Ticket.read(ticket).status == "done" and slug.split("/")[:-1] == ["recurring"]
    except (OSError, TicketError) as exc:
        raise TicketGitError(f"cannot read {ticket}: {exc}") from exc
    if paths is None:
        print(f"{PREFIX}: not a Git work tree; nothing published", file=sys.stderr)
        if done:
            _delete_run(slug)
        return 0
    fields = dev_record(paths.ticket)
    if fields.get("branch"):
        raise TicketGitError(
            f"`## Dev` records branch: {fields['branch']}; a recurring run "
            "never runs on a ticket branch, so nothing was published"
        )
    base = fields.get("base") or current_branch()
    if not base:
        raise TicketGitError("HEAD is detached and `## Dev` records no base; nothing published")
    remote = fields.get("remote") or branch_remote(base)
    if remote is None:
        print(f"{PREFIX}: `{base}` has no remote; nothing published", file=sys.stderr)
        if done:
            _delete_run(slug)
        return 0
    commit = publish_recurring_run(paths, slug=slug, remote=remote, base=base, remove=done)
    if done:
        # Only now: a failed push above leaves the run for `coga sync`.
        _delete_run(slug)
    if commit is None:
        # A previous push may have landed before local retirement failed.
        # Its fetched tip can also contain later, unrelated commits.
        if done:
            fetched = ref_tip(f"refs/remotes/{remote}/{base}")
            if fetched and ref_tip(f"refs/heads/{base}") != fetched:
                fast_forward_base(paths, base, fetched, prefix=PREFIX, published_here=False)
        print(f"{PREFIX}: `{remote}/{base}` already has this run's state", file=sys.stderr)
        return 0
    fast_forward_base(paths, base, commit, prefix=PREFIX)
    action = "published the removal of" if done else "published"
    print(f"{PREFIX}: {action} {paths.task_rel} on `{remote}/{base}`", file=sys.stderr)
    return 0


def main(argv: list[str]) -> int:
    if argv and argv[0] != "publish-state":
        print("usage: run.py [publish-state --state P --remove P --log-ref R ...]",
              file=sys.stderr)
        return 2
    try:
        return publish_state(argv[1:]) if argv else exit_()
    except (TicketGitError, RecurringCheckoutError, ConfigError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
