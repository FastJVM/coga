"""One-time migration of `draft` and `paused` tickets to the current status set.

simplify/5 removed both statuses. `draft` becomes `active`, with or without a
workflow: launch checks readiness. `paused` becomes `blocked`, with a
`## Blockers` entry "migrated from paused" so the owner sees the ask. `step:`
is kept. A migrated ticket that carries a `step:` but no `agent:` gets the
configured default agent, because launch only seeds `agent:` when it seeds the
step.

Every ticket under `tasks/` is a candidate, parked `_`-prefixed trees
included, so un-parking one never meets `invalid-status`.

Run from the checkout that holds ticket state (the base for branch
workflows), after upgrading coga::

    coga launch bootstrap/migrate-removed-statuses                # report only
    coga launch bootstrap/migrate-removed-statuses -- --apply     # rewrite in place
    coga launch bootstrap/migrate-removed-statuses -- --apply --path coga/tasks/<slug>/ticket.md

`--apply` rewrites each affected ticket and appends one audit line to its
`events.log`. It does not commit; review and commit the result like any other
ticket-state change.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from coga.atomicio import atomic_write_text
from coga.blackboard import append_blocker_text
from coga.config import Config, ConfigError, load_config
from coga.logfile import append_log
from coga.migration_files import record_changes
from coga.paths import tasks_dir, ticket_log_path
from coga.task_env import SCRIPT_READ_ONLY_ENV, invocation_path
from coga.taskfile import TaskFileError, split_body, with_blackboard
from coga.ticket import Ticket, TicketError

NEW_STATUS = {"draft": "active", "paused": "blocked"}
PAUSED_REASON = "migrated from paused"


def ticket_paths(cfg: Config) -> list[Path]:
    """Every `ticket.md` under `tasks/`, parked trees included.

    A `ticket.md` below another task's directory is an attachment, not a
    ticket.
    """
    root = tasks_dir(cfg)
    found: list[Path] = []
    for current, dirs, names in os.walk(root):
        if Path(current) != root and "ticket.md" in names:
            found.append(Path(current) / "ticket.md")
            dirs.clear()
        dirs.sort()
    return sorted(found)


def migrate_text(text: str, default_agent: str | None) -> tuple[str, str] | None:
    """Return `(new_text, old_status)`, or None when the status is current.

    Raises `TicketError` / `TaskFileError` when the ticket cannot be migrated.
    """
    ticket = Ticket.parse(text)
    old = ticket.frontmatter.get("status")
    if old not in NEW_STATUS:
        return None
    ticket.frontmatter["status"] = NEW_STATUS[old]
    if ticket.step is not None and ticket.frontmatter.get("agent") is None:
        if default_agent is None:
            raise TicketError("has a step but no agent, and no agent type is configured")
        ticket.frontmatter["agent"] = default_agent
    if old == "paused":
        region = split_body(ticket.body)[1] or ""
        ticket.body = with_blackboard(
            ticket.body, append_blocker_text(region, "system", PAUSED_REASON)[0]
        )
    return ticket.render(), old


def _ref(cfg: Config, path: Path) -> str:
    return path.parent.relative_to(tasks_dir(cfg)).as_posix()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="coga launch bootstrap/migrate-removed-statuses --",
        description="Rewrite `draft` tickets to `active` and `paused` tickets to `blocked`.",
    )
    parser.add_argument("--apply", action="store_true", help="Rewrite the tickets in place.")
    parser.add_argument("--path", type=Path, help="Limit the run to this ticket file.")
    args = parser.parse_args(argv)
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        return 2
    if args.apply and os.environ.get(SCRIPT_READ_ONLY_ENV) == "1":
        print("--apply requires ordinary launch. Omit --read-only to rewrite tickets.",
              file=sys.stderr)
        return 2

    try:
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    candidates = ticket_paths(cfg)
    if args.path is not None:
        selected = invocation_path(args.path).resolve()
        candidates = [path for path in candidates if path.resolve() == selected]
        if not candidates:
            print(f"{args.path} is not a task ticket in this repo.", file=sys.stderr)
            return 2
    default = cfg.default_agent()
    default_agent = default.name if default is not None else None

    failed = False
    found = 0
    for path in candidates:
        ref = _ref(cfg, path)
        try:
            text = path.read_text(encoding="utf-8")
            if Ticket.parse(text).status not in NEW_STATUS:
                continue
        except (OSError, UnicodeError, TicketError):
            continue  # `coga validate` reports an unreadable ticket
        try:
            result = migrate_text(text, default_agent)
        except (TicketError, TaskFileError) as exc:
            print(f"{ref}: {exc}", file=sys.stderr)
            failed = True
            continue
        assert result is not None
        found += 1
        old = result[1]
        if not args.apply:
            print(f"{ref}: {old} → {NEW_STATUS[old]}")
            continue
        with record_changes(cfg, lambda: (path, ticket_log_path(path.parent))) as working:
            target = working.repo_root / path.relative_to(cfg.repo_root)
            try:
                result = migrate_text(target.read_text(encoding="utf-8"), default_agent)
                if result is None:
                    continue
                atomic_write_text(target, result[0])
            except (OSError, UnicodeError, TicketError, TaskFileError) as exc:
                print(f"{ref}: {exc}", file=sys.stderr)
                failed = True
                continue
            append_log(
                working, ref, "system",
                f"migrated ({old} → {NEW_STATUS[old]}): the {old} status was removed",
            )
        print(f"{ref}: {NEW_STATUS[old]}")
    if not found:
        print("No `draft` or `paused` tickets.")
    elif not args.apply:
        print("Rerun with --apply to rewrite these tickets.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
