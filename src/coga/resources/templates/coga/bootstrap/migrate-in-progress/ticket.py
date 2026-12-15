"""One-time migration of live `in_progress` tickets to `active`.

The `in_progress` status was removed: `coga launch` no longer writes a status
when a step starts, so a launched ticket stays `active` until a transition
moves it. Tickets written by an earlier version may still carry
`status: in_progress`, which `coga validate` now reports as `invalid-status`.

Run from the checkout that holds ticket state (the base for branch
workflows), after upgrading coga::

    coga launch bootstrap/migrate-in-progress                # report only
    coga launch bootstrap/migrate-in-progress -- --apply     # rewrite in place
    coga launch bootstrap/migrate-in-progress -- --apply --path coga/tasks/<slug>/ticket.md

`--apply` rewrites only the `status:` line of each affected ticket's
frontmatter, keeping `step:` and everything else, and appends one audit line
to each ticket’s `events.log`. `--path` limits the run to one ticket. It does
not commit; review and commit the result like any other ticket-state change.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from coga.atomicio import atomic_write_bytes
from coga.config import ConfigError, load_config
from coga.task_env import SCRIPT_READ_ONLY_ENV, invocation_path
from coga.logfile import append_log
from coga.migration_files import record_changes
from coga.paths import ticket_log_path
from coga.tasks import list_tasks
from coga.ticket import Ticket, TicketError

_STATUS_LINE = re.compile(
    r"^(status[ \t]*:[ \t]*)(['\"]?)in_progress\2([ \t]*(?:#[^\r\n]*)?)(?=\r?$)",
    re.MULTILINE,
)
_FRONTMATTER_END = re.compile(r"\r?\n---[ \t]*(?=\r?\n|\Z)")


def rewrite_status(text: str) -> str | None:
    """Return `text` with its frontmatter `in_progress` status set to `active`.

    Returns None when the frontmatter has no `status: in_progress` line. Only
    the YAML header is searched, so a body that quotes the old line is left
    alone.
    """
    if not text.startswith("---"):
        return None
    end = _FRONTMATTER_END.search(text, 3)
    if end is None:
        return None
    header, rest = text[:end.start()], text[end.start():]
    updated, count = _STATUS_LINE.subn(r"\1\2active\2\3", header, count=1)
    return updated + rest if count else None


def find_in_progress(paths: list[Path]) -> list[Path]:
    found = []
    for path in paths:
        try:
            if Ticket.read(path).status == "in_progress":
                found.append(path)
        except (OSError, TicketError):
            continue
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="coga launch bootstrap/migrate-in-progress --",
        description="Rewrite live `status: in_progress` tickets to `active`.",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Rewrite the tickets in place."
    )
    parser.add_argument(
        "--path", type=Path, help="Limit the run to this ticket file."
    )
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

    refs = {ref.ticket_path.resolve(): ref for ref in list_tasks(cfg)}
    candidates = list(refs)
    if args.path is not None:
        selected = invocation_path(args.path).resolve()
        if selected not in refs:
            print(f"{args.path} is not a task ticket in this repo.", file=sys.stderr)
            return 2
        candidates = [selected]
    targets = find_in_progress(candidates)
    if not targets:
        print("No `in_progress` tickets.")
        return 0

    failed = False
    for path in targets:
        ref = refs[path]
        if not args.apply:
            print(f"{ref.id_slug}: in_progress → active")
            continue
        with record_changes(cfg, lambda: (ref.ticket_path, ticket_log_path(ref.path))) as working:
            target = working.repo_root / path.relative_to(cfg.repo_root) if working is not cfg else path
            try:
                text = target.read_bytes().decode("utf-8")
                if Ticket.parse(text).status != "in_progress":
                    continue
                updated = rewrite_status(text)
                if updated is None or Ticket.parse(updated).status != "active":
                    raise TicketError("could not rewrite the status value; edit it by hand")
                atomic_write_bytes(target, updated.encode("utf-8"))
            except (OSError, UnicodeError, TicketError) as exc:
                print(f"{ref.id_slug}: {exc}", file=sys.stderr)
                failed = True
                continue
            append_log(
                working, ref.id_slug, "system",
                "migrated (in_progress → active): the in_progress status was removed",
            )
        print(f"{ref.id_slug}: active")
    if not args.apply:
        print("Rerun with --apply to rewrite these tickets.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
