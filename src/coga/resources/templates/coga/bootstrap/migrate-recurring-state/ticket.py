"""One-time migration of recurring state from the `coga/log.md` ledger.

Recurring used to decide "already serviced" by reading `created|reused
recurring/<name> for <period>` lines back from `coga/log.md`. It now reads the
template's own `## Recurring` / `serviced_period:` field, and closed runs are
deleted at completion. Until a template is migrated the sweep, a named launch,
and `coga validate` refuse it rather than re-fire a serviced period.

Run from the repo, after upgrading coga::

    coga launch bootstrap/migrate-recurring-state                    # report only
    coga launch bootstrap/migrate-recurring-state -- --apply         # write the changes
    coga launch bootstrap/migrate-recurring-state -- --all ~/src [--apply]

For each `recurring/<name>` with ledger records it writes the greatest valid
period into the template's `## Recurring` section (the local definition, or a
package-backed job's carrier, created when missing). It never lowers a value
already there. Malformed ledger lines are reported; a template with only
malformed lines is left for a human to set `serviced_period:` by hand. Refs
whose template is gone or not enabled are reported and skipped.

It also lists run tickets under `coga/tasks/recurring/`. A `done` or `canceled` run is
deleted with `--apply`, unless it carries a pending exit handoff (`## Step exit
failure`): finish that with `coga sync <slug>` first. Any other run is an open
run the sweep now skips (with a notification) until a human finishes,
cancels or deletes it.

The changes stay in the working tree; commit and publish them like any other
edit. Running it again after `--apply` reports nothing to do.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from coga.config import Config, ConfigError, load_config
from coga.task_env import SCRIPT_READ_ONLY_ENV, invocation_path
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.logfile import iter_log_messages
from coga.migration_files import deletion_paths, record_changes
from coga.recurring import RecurringError, period_key_at_least, resolve_template_source, valid_template_name
from coga.recurring_state import (
    RecurringStateError,
    read_serviced_period,
    write_serviced_period,
)
from coga.step_scripts import exit_failure
from coga.tasks import list_tasks, read_ticket
from coga.ticket import TicketError
from coga.workspace_discovery import discover_coga_repos

PREFIX = "migrate-recurring-state"

# A private copy of the retired ledger format: the migration is its last reader.
_LEDGER_RE = re.compile(r"^(?:created|reused)\s+\S+\s+for(?:\s+(?P<period>.*))?$")


@dataclass
class Ledger:
    """Greatest valid period and malformed records, per `recurring/<name>`."""

    periods: dict[str, str] = field(default_factory=dict)
    malformed: dict[str, list[str]] = field(default_factory=dict)

    def add(self, ref: str, message: str) -> None:
        if not ref.startswith("recurring/") or ref.count("/") != 1:
            return
        match = _LEDGER_RE.match(message)
        if match is None:
            return
        period = (match.group("period") or "").strip()
        try:
            period_key_at_least(period, period)  # validates the shape
        except ValueError:
            self.malformed.setdefault(ref, []).append(period)
            return
        current = self.periods.get(ref)
        if current is None or not period_key_at_least(current, period):
            self.periods[ref] = period

    @property
    def refs(self) -> list[str]:
        return sorted(set(self.periods) | set(self.malformed))


def read_ledger(cfg: Config) -> Ledger:
    ledger = Ledger()
    for ref, message in iter_log_messages(cfg):
        ledger.add(ref, message)
    return ledger


def migrate_repo(cfg: Config, *, apply: bool) -> tuple[list[str], int]:
    """Report (and with `apply` make) one repo's changes: `(lines, problems)`."""
    lines: list[str] = []
    problems = 0
    ledger = read_ledger(cfg)
    for ref in ledger.refs:
        name = ref.split("/", 1)[1]
        for bad in ledger.malformed.get(ref, []):
            lines.append(f"{ref}: malformed ledger period {bad!r} ignored")
        if not valid_template_name(name):
            lines.append(f"{ref}: invalid template name; skipped")
            continue
        src = resolve_template_source(cfg, name)
        if src.error is not None or src.definition_dir is None:
            lines.append(f"{ref}: {src.refusal()}; skipped")
            continue
        if not src.enabled and not (src.state_dir / "ticket.md").is_file():
            lines.append(f"{ref}: template is {src.selection}; skipped")
            continue
        period = ledger.periods.get(ref)
        if period is None:
            problems += 1
            lines.append(
                f"{ref}: no valid ledger period; set `serviced_period:` under "
                "`## Recurring` in its template blackboard by hand"
            )
            continue
        try:
            state = read_serviced_period(cfg, name)
        except RecurringStateError as exc:
            problems += 1
            lines.append(f"{ref}: {exc}")
            continue
        if state.period is not None:
            try:
                if period_key_at_least(state.period, period):
                    lines.append(f"{ref}: already at {state.period}")
                    continue
            except ValueError:
                problems += 1
                lines.append(
                    f"{ref}: `serviced_period: {state.period}` in {state.path} is "
                    "malformed; fix it by hand"
                )
                continue
        verb = "wrote" if apply else "would write"
        lines.append(f"{ref}: {verb} serviced_period: {period} in {state.path}")
        if apply:
            try:
                with record_changes(cfg, lambda: (state.path,)) as working:
                    write_serviced_period(
                        working, name, period,
                        seed_ticket=src.ticket_path if src.origin == "package" else None,
                    )
            except RecurringStateError as exc:
                problems += 1
                lines.append(f"{ref}: {exc}")
    run_lines, run_problems = _migrate_runs(cfg, apply=apply)
    return lines + run_lines, problems + run_problems


def _migrate_runs(cfg: Config, *, apply: bool) -> tuple[list[str], int]:
    lines: list[str] = []
    problems = 0
    for ref in list_tasks(cfg):
        slug = ref.id_slug
        if not slug.startswith("recurring/") or slug.count("/") != 1:
            continue
        try:
            status = read_ticket(ref).status
        except (TicketError, OSError, UnicodeError) as exc:
            problems += 1
            lines.append(f"{slug}: unreadable run ticket: {exc}")
            continue
        if status not in ("done", "canceled"):
            lines.append(
                f"{slug}: open run ({status}); the sweep skips recurring/"
                f"{slug.split('/', 1)[1]} until a human finishes, cancels or deletes it"
            )
            continue
        failure = exit_failure(cfg, ref)
        if failure is not None:
            lines.append(f"{slug}: {status} run with a pending exit handoff kept; {failure}")
            continue
        if not apply:
            lines.append(f"{slug}: would delete {status} run")
            continue
        try:
            with record_changes(cfg, lambda: deletion_paths(cfg, ref.path)) as working:
                directory = working.repo_root / ref.path.relative_to(cfg.repo_root)
                run_delete_task(working, replace(ref, path=directory))
        except DeleteTaskError as exc:
            problems += 1
            lines.append(f"{slug}: cannot delete {status} run: {exc}")
            continue
        lines.append(f"{slug}: deleted {status} run")
    return lines, problems


def _run_one(root: Path, *, apply: bool) -> int:
    try:
        cfg = load_config(root, require_user=False)
    except ConfigError as exc:
        print(f"{PREFIX}: {root}: {exc}", file=sys.stderr)
        return 1
    try:
        lines, problems = migrate_repo(cfg, apply=apply)
    except (RecurringError, OSError, UnicodeError) as exc:
        print(f"{PREFIX}: {root}: {exc}", file=sys.stderr)
        return 1
    for line in lines or ["nothing to migrate"]:
        print(f"{PREFIX}: {line}")
    if lines and not apply:
        print(f"{PREFIX}: report only; rerun with --apply to write these changes")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="coga launch bootstrap/migrate-recurring-state --",
        description="Move recurring serviced periods from coga/log.md into templates.",
    )
    parser.add_argument("--apply", action="store_true", help="write the changes")
    parser.add_argument("--all", type=Path, metavar="PATH",
                        help="migrate every Coga repo found under PATH")
    args = parser.parse_args(argv)
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        return 2
    if args.apply and os.environ.get(SCRIPT_READ_ONLY_ENV) == "1":
        print(f"{PREFIX}: --apply requires ordinary launch; omit --read-only", file=sys.stderr)
        return 2
    if args.all is None:
        try:
            cfg = load_config(require_user=False)
        except ConfigError as exc:
            print(f"{PREFIX}: {exc}", file=sys.stderr)
            return 1
        return _run_one(cfg.repo_root, apply=args.apply)
    root = invocation_path(args.all).resolve()
    repos = discover_coga_repos(root)
    if not repos:
        print(f"{PREFIX}: no Coga repos found under {root}", file=sys.stderr)
        return 1
    code = 0
    for repo in repos:
        print(f"{PREFIX}: == {repo}")
        code = max(code, _run_one(repo, apply=args.apply))
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
