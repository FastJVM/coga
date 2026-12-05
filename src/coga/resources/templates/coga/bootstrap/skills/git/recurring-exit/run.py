"""`exit` step script for recurring runs, and the runner's state publisher.

Coga runs this with no arguments after every step change (`coga bump`,
`coga mark done|canceled`, `coga block`, and the recurring runner's own
completion of a delegated run) of a run whose workflow declares
`exit: git/recurring-exit`. It publishes only the run and its own
`coga/log.md` lines as one commit on `<remote>/<base>` built in a temporary
index, then fast-forwards the local base when it can. A run whose status is
`done` is published as its removal, and only after that push succeeds (or
when there is nothing to publish to) is the run directory deleted from the
working tree. A failed publish leaves the run on disk, where the kernel
records `## Step exit failure` for `coga sync` to retry.

`run.py publish-state --state <path>... --remove <path>... --log-ref <ref>...`
is the recurring runner's own publication, once per sweep or named launch:
the templates' state files (the remote's text above each blackboard fence
plus the local blackboard region), the removal of `done` leftovers the sweep
deleted, and every local log line for the given refs.

Neither mode ever commits, pushes or switches code: a job that changed code
publishes that itself. Outside a Git work tree, or with no remote to publish
to, it only says so. It stops at the first Git failure, a rejected push
included, with Git's message and local state intact. Nothing retries.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from coga.config import ConfigError, load_config
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.taskfile import TaskFileError
from coga.tasks import TaskNotFoundError, resolve_task
from coga.ticket import Ticket, TicketError
from coga_edge.ticket_git import (
    CarriedPaths,
    TicketGitError,
    branch_remote,
    current_branch,
    dev_record,
    fast_forward_base,
    inside_work_tree,
    out,
    publish_recurring_run,
    publish_recurring_state,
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
        done = Ticket.read(ticket).status == "done"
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
        print(f"{PREFIX}: `{remote}/{base}` already has this run's state", file=sys.stderr)
        return 0
    fast_forward_base(paths, base, commit, prefix=PREFIX)
    action = "published the removal of" if done else "published"
    print(f"{PREFIX}: {action} {paths.task_rel} on `{remote}/{base}`", file=sys.stderr)
    return 0


def publish_state(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.py publish-state")
    parser.add_argument("--state", action="append", default=[])
    parser.add_argument("--remove", action="append", default=[])
    parser.add_argument("--log-ref", action="append", default=[])
    args = parser.parse_args(argv)
    if not inside_work_tree():
        print(f"{PREFIX}: not a Git work tree; recurring state not published", file=sys.stderr)
        return 0
    top = Path(out("rev-parse", "--show-toplevel")).resolve()
    coga_root = Path(os.environ["COGA_COGA_OS_ROOT"]).resolve()

    def rel(path: str) -> str:
        try:
            return Path(path).resolve().relative_to(top).as_posix()
        except ValueError as exc:
            raise TicketGitError(f"{path} is outside the Git work tree {top}") from exc

    log_rel = rel(str(coga_root / "log.md"))
    state_rels = [rel(path) for path in args.state]
    remove_rels = [rel(path) for path in args.remove]
    base = current_branch()
    if not base:
        raise TicketGitError("HEAD is detached; recurring state not published")
    remote = branch_remote(base)
    if remote is None:
        print(f"{PREFIX}: `{base}` has no remote; recurring state not published", file=sys.stderr)
        return 0
    commit, problems = publish_recurring_state(
        top=top, log_rel=log_rel, state_rels=state_rels, remove_rels=remove_rels,
        log_refs=set(args.log_ref), remote=remote, base=base,
    )
    for problem in problems:
        print(f"{PREFIX}: {problem}", file=sys.stderr)
    if commit is not None:
        carried = tuple(dict.fromkeys(
            [r for r in state_rels if (top / r).is_file()] + [log_rel]
        ))
        fast_forward_base(CarriedPaths(top, log_rel, carried), base, commit, prefix=PREFIX)
        print(f"{PREFIX}: published recurring state on `{remote}/{base}`", file=sys.stderr)
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if argv and argv[0] != "publish-state":
        print("usage: run.py [publish-state --state P --remove P --log-ref R ...]",
              file=sys.stderr)
        return 2
    try:
        return publish_state(argv[1:]) if argv else exit_()
    except TicketGitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
