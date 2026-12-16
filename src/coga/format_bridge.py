"""Temporary bridge for repos still holding pre-current-format state.

simplify/13 added it; simplify/9 deletes it, together with the packaged
`git/migration-publish` script, after **2027-03-09**. Until then an ordinary
outermost task launch, a named recurring launch and a recurring sweep call
`admit` once before doing any work:

- A live frozen workflow from before step scripts (`stale_workflow_reason`)
  refuses the whole invocation. Its migration can rewrite published branches,
  so the operator starts `coga launch bootstrap/migrate-step-scripts`.
- Live tickets with a removed status (`in_progress`, `draft`, `paused`) and
  recurring templates whose serviced period is only in the legacy
  `coga/log.md` ledger are converted by the packaged `migrate-in-progress`,
  `migrate-removed-statuses` and `migrate-recurring-state` workers.
  A sweep applies them when the repo is active and skips an inactive repo
  without changing it. A launch asks first when attended and otherwise
  refuses with the commands. The result lands as one base commit through
  `git/migration-publish` before any other work.

A refusal or failure suppresses the session exit, so it never publishes
unrelated pending state. Current-format repos pay one task walk and no Git
call. `coga/git` ("Format migration bridge") owns the contract. This is a
deliberate, temporary exception to fail-loud detection.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import typer

from coga.config import Config, ConfigError
from coga.lifecycle import REMOVED_STATUS_MIGRATIONS
from coga.migration_files import JOURNAL_ENV, checked_path, deletion_paths, restore_files
from coga.paths import (
    bootstrap_path, load_workflow, packaged_template_path, recurring_dir,
    ticket_log_path,
)
from coga.recurring_activity import check_activity
from coga.recurring_checkout import in_recurring_worktree
from coga.run_state import preflight_work_dir, tmp_root
from coga.step_scripts import exit_failure
from coga.recurring import LegacyLedger, unmigrated_templates
from coga.session import SUPPRESS_FILE_ENV, suppress_session_exit
from coga.tasks import TaskRef, list_tasks, read_ticket
from coga.ticket import TicketError
from coga.validate import stale_workflow_reason
from coga.workflow import WorkflowError

REMOVE_AFTER = "2027-03-09"
STEP_SCRIPTS_COMMAND = "coga launch bootstrap/migrate-step-scripts"
STATUS_COMMAND = "coga launch bootstrap/migrate-in-progress -- --apply"
REMOVED_COMMAND = "coga launch bootstrap/migrate-removed-statuses -- --apply"
RECURRING_COMMAND = "coga launch bootstrap/migrate-recurring-state -- --apply"


@dataclass
class Detection:
    """What one task walk found; empty on current-format state."""

    stale: list[tuple[str, str]] = field(default_factory=list)
    in_progress: list[TaskRef] = field(default_factory=list)
    removed: list[TaskRef] = field(default_factory=list)
    unmigrated: list[str] = field(default_factory=list)
    done_runs: list[TaskRef] = field(default_factory=list)

    @property
    def convertible(self) -> bool:
        return bool(self.in_progress or self.removed or self.unmigrated)

    def commands(self) -> list[str]:
        return (
            ([STATUS_COMMAND] if self.in_progress else [])
            + ([REMOVED_COMMAND] if self.removed else [])
            + ([RECURRING_COMMAND] if self.unmigrated else [])
        )

    def summary(self) -> list[str]:
        lines = []
        if self.in_progress:
            refs = ", ".join(ref.id_slug for ref in self.in_progress)
            lines.append(f"live tickets with the removed `in_progress` status: {refs}")
        if self.removed:
            refs = ", ".join(ref.id_slug for ref in self.removed)
            lines.append(f"live tickets with the removed `draft` or `paused` status: {refs}")
        if self.unmigrated:
            names = ", ".join(f"recurring/{name}" for name in self.unmigrated)
            lines.append(f"recurring jobs whose serviced period is only in coga/log.md: {names}")
        return lines


def detect(cfg: Config, legacy: LegacyLedger) -> Detection:
    """Walk the tasks once; read each ticket and each workflow definition at most once."""
    found = Detection()
    definitions: dict[str, object] = {}

    def lookup(name: str) -> object:
        if name not in definitions:
            try:
                definitions[name] = load_workflow(cfg, name)
            except (ConfigError, OSError, ValueError, WorkflowError) as exc:
                definitions[name] = exc
        value = definitions[name]
        if isinstance(value, Exception):
            raise value
        return value

    for ref in list_tasks(cfg):
        try:
            ticket = read_ticket(ref)
        except (OSError, TicketError, UnicodeError):
            continue  # `coga validate` reports an unreadable ticket
        status = ticket.status
        reason = stale_workflow_reason(cfg, status, ticket.frontmatter.get("workflow"), lookup)
        if reason is not None:
            found.stale.append((ref.id_slug, reason))
        if status == "in_progress":
            found.in_progress.append(ref)
        elif isinstance(status, str) and status in REMOVED_STATUS_MIGRATIONS:
            found.removed.append(ref)
        elif status == "done" and ref.directory == "recurring":
            found.done_runs.append(ref)
    if not found.stale:
        found.unmigrated = [name for name, _ in unmigrated_templates(cfg, legacy)]
    return found


def _check_targets(cfg: Config, found: Detection) -> None:
    root = cfg.repo_root
    for ref in (*found.in_progress, *found.removed):
        checked_path(root, ref.ticket_path)
        checked_path(root, ticket_log_path(ref.path))
    if found.unmigrated:
        for name in found.unmigrated:
            checked_path(root, recurring_dir(cfg) / name / "ticket.md")
        for ref in found.done_runs:
            if not exit_failure(cfg, ref):
                deletion_paths(cfg, ref.path)


def _say(message: str, *, err: bool = True) -> None:
    typer.echo(f"coga: {message}", err=err)


def _commands(lines: list[str]) -> str:
    return "\n".join(f"  {line}" for line in lines)


def _git_script() -> Path:
    return packaged_template_path(
        "bootstrap", "workflows", "_scripts", "git", "migration-publish", "run.py",
    )


def _publish(cfg: Config, state: dict) -> tuple[int, bool]:
    # Defer cancellation until we know whether Git published the commit.
    with subprocess.Popen(
        [sys.executable, str(_git_script()), "publish"], cwd=cfg.repo_root,
        stdin=subprocess.PIPE, text=True, start_new_session=os.name == "posix",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    ) as child:
        interrupted = False
        try:
            child.communicate(json.dumps(state))
        except KeyboardInterrupt:
            interrupted = True
            child.communicate()
    return child.returncode, interrupted


def _run_worker(cfg: Config, name: str, journal: Path) -> int:
    script = bootstrap_path(cfg, name) / "ticket.py"
    return subprocess.run(
        [sys.executable, str(script), "--apply"], cwd=cfg.repo_root, check=False,
        env={**os.environ, JOURNAL_ENV: str(journal)},
    ).returncode


def _stop(code: int) -> int:
    suppress_session_exit()
    return code


def admit(
    cfg: Config, *, sweep: bool, inactive: bool | None = False,
    legacy: LegacyLedger | None = None,
) -> int | None:
    """None admits the invocation; an int ends it with that exit code.

    `sweep` selects the unattended policy (apply when active, skip when
    `inactive`); otherwise the caller is a launch, which asks first. Every
    non-None result has already suppressed the session exit.
    """
    location = os.environ.get(SUPPRESS_FILE_ENV)
    marker = Path(location) if location else None
    try:
        if marker:
            marker.touch()
        code = _admit(cfg, sweep=sweep, inactive=inactive, legacy=legacy or LegacyLedger(cfg))
        if marker and code is None:
            marker.unlink(missing_ok=True)
        return code
    except BaseException:
        suppress_session_exit()
        raise


def _admit(cfg: Config, *, sweep: bool, inactive: bool | None, legacy: LegacyLedger) -> int | None:
    journal = tmp_root(cfg) / "format-migration"
    if journal.exists():
        return _busy(journal)
    found = detect(cfg, legacy)
    if journal.exists():
        return _busy(journal)
    if found.stale:
        ref, reason = found.stale[0]
        more = f" (and {len(found.stale) - 1} more)" if len(found.stale) > 1 else ""
        _say(
            f"{ref}{more}: frozen workflow {reason}. Its migration can rewrite "
            "published branches, so it does not run automatically. Run\n"
            f"{_commands([STEP_SCRIPTS_COMMAND])}\nthen retry. Nothing was started."
        )
        return _stop(2)
    if not found.convertible:
        return None
    header = (
        f"this repo still has state from before Coga's current formats "
        f"(temporary bridge, removed after {REMOVE_AFTER}):\n"
        + _commands(found.summary())
    )
    if sweep and inactive is None:
        inactive = check_activity(cfg, date.today()).inactive
    if sweep and inactive:
        _say(
            f"{header}\nThe repo is inactive, so the sweep leaves it unchanged and "
            f"runs nothing. When it is active again, run\n{_commands(found.commands())}",
            err=False,
        )
        return _stop(0)
    try:
        _check_targets(cfg, found)
    except OSError as exc:
        _say(
            f"{header}\n{exc}. Migrate by hand with\n"
            f"{_commands(found.commands())}\nNothing was started."
        )
        return _stop(2)
    if not sweep:
        if not sys.stdin.isatty():
            _say(f"{header}\nRun\n{_commands(found.commands())}\nthen retry. Nothing was started.")
            return _stop(2)
        _say(header)
        try:
            accepted = typer.confirm("migrate now?", default=False, err=True)
        except typer.Abort:  # Click translates terminal EOF and Ctrl-C to Abort.
            accepted = False
        if not accepted:
            _say(f"Not migrated. Run\n{_commands(found.commands())}\nthen retry.")
            return _stop(2)
    return _apply(cfg, found, journal)


def _busy(journal: Path) -> int:
    _say(f"a migration already owns {journal}. Wait for it to finish. If its process "
         "ended, reconcile the recorded files and remove that scratch directory before retrying.")
    return _stop(2)


class _RecoveryNeeded(Exception):
    """The checkout needs human reconciliation with the retained receipts."""


def _apply(cfg: Config, found: Detection, journal: Path) -> int | None:
    preflight_work_dir(cfg)
    try:
        journal.mkdir(mode=0o700)
    except FileExistsError:
        return _busy(journal)
    keep = False
    try:
        return _migrate(cfg, found, journal)
    except _RecoveryNeeded as exc:
        keep = True
        _say(f"{exc}. Inspect the receipts in {journal} before retrying.")
        return _stop(1)
    finally:
        if not keep:
            shutil.rmtree(journal)


def _migrate(cfg: Config, found: Detection, journal: Path) -> int | None:
    if in_recurring_worktree():
        # The worktree's final push publishes the migrated files with the run.
        state: dict = {"mode": "worktree"}
    else:
        checked = subprocess.run(
            [sys.executable, str(_git_script()), "check"], cwd=cfg.repo_root,
            text=True, stdout=subprocess.PIPE, check=False,
        )
        if checked.returncode != 0:
            _say(f"cannot migrate automatically; nothing was changed. Or migrate by hand with\n"
                 f"{_commands(found.commands())}")
            return _stop(2)
        if detect(cfg, LegacyLedger(cfg)) != found:
            _say("migration targets changed during preflight; retry from the current checkout")
            return _stop(2)
        state = json.loads(checked.stdout)
    workers = (
        (["migrate-in-progress"] if found.in_progress else [])
        + (["migrate-removed-statuses"] if found.removed else [])
        + (["migrate-recurring-state"] if found.unmigrated else [])
    )
    state["journal"] = str(journal)
    rollback = True
    try:
        for name in workers:
            code = _run_worker(cfg, name, journal)
            if code:
                _say(f"`{name}` failed (exit {code}). Nothing was published or started.")
                return _stop(1)
        after = detect(cfg, LegacyLedger(cfg))
        if after.convertible or after.stale:
            _say("old-format state remains after applying migrations; run\n"
                 + _commands(found.commands()))
            return _stop(1)
        code, interrupted = _publish(cfg, state)
        rollback = code not in (0, 4)  # 4 reports a failure after publication.
        if code == 4:
            raise _RecoveryNeeded("local Git catch-up failed after creating the migration commit")
        if interrupted or code:
            return _stop(1)
        if state["mode"] == "none":
            _say("not a Git checkout; migrated in place without a commit", err=False)
        return None
    finally:
        if rollback:
            try:
                restore_files(cfg.repo_root, journal)
            except OSError as exc:
                raise _RecoveryNeeded(f"could not finish restoring the checkout: {exc}") from exc
            _say("the checkout was restored")


__all__ = ["REMOVE_AFTER", "Detection", "admit", "detect"]
