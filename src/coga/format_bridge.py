"""Temporary bridge for repos still holding pre-current-format state.

simplify/13 added it; simplify/9 deletes it, together with the packaged
`git/migration-publish` script, after **2027-03-09**. Until then an ordinary
outermost task launch, a named recurring launch and a recurring sweep call
`admit` once before doing any work:

- A live frozen workflow from before step scripts (`stale_workflow_reason`)
  refuses the whole invocation. Its migration can rewrite published branches,
  so the operator starts `coga launch bootstrap/migrate-step-scripts`.
- Live `status: in_progress` tickets and recurring templates whose serviced
  period is only in the legacy `coga/log.md` ledger are converted by the
  packaged `migrate-in-progress` and `migrate-recurring-state` workers.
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
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import typer

from coga.config import Config
from coga.paths import bootstrap_path, load_workflow, packaged_template_path, recurring_dir
from coga.recurring import LegacyLedger, unmigrated_templates
from coga.session import suppress_session_exit
from coga.tasks import TaskRef, list_tasks, read_ticket
from coga.ticket import TicketError
from coga.validate import stale_workflow_reason

REMOVE_AFTER = "2027-03-09"
STEP_SCRIPTS_COMMAND = "coga launch bootstrap/migrate-step-scripts"
STATUS_COMMAND = "coga launch bootstrap/migrate-in-progress -- --apply"
RECURRING_COMMAND = "coga launch bootstrap/migrate-recurring-state -- --apply"


@dataclass
class Detection:
    """What one task walk found; empty on current-format state."""

    stale: list[tuple[str, str]] = field(default_factory=list)
    in_progress: list[TaskRef] = field(default_factory=list)
    unmigrated: list[str] = field(default_factory=list)
    done_runs: list[TaskRef] = field(default_factory=list)

    @property
    def convertible(self) -> bool:
        return bool(self.in_progress or self.unmigrated)

    def commands(self) -> list[str]:
        return (
            ([STATUS_COMMAND] if self.in_progress else [])
            + ([RECURRING_COMMAND] if self.unmigrated else [])
        )

    def summary(self) -> list[str]:
        lines = []
        if self.in_progress:
            refs = ", ".join(ref.id_slug for ref in self.in_progress)
            lines.append(f"live tickets with the removed `in_progress` status: {refs}")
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
            except Exception as exc:  # noqa: BLE001 — replayed to the predicate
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
        elif status == "done" and ref.directory == "recurring":
            found.done_runs.append(ref)
    found.unmigrated = [name for name, _ in unmigrated_templates(cfg, legacy)]
    return found


def _linked(root: Path, path: Path) -> bool:
    """Whether any component of `path` below `root` is a symlink."""
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _linked_targets(cfg: Config, found: Detection) -> list[Path]:
    root = cfg.repo_root
    targets = [ref.ticket_path for ref in found.in_progress]
    if found.unmigrated:
        targets += [ref.path for ref in found.done_runs]
        targets += [recurring_dir(cfg) / name / "ticket.md" for name in found.unmigrated]
    return [path for path in targets if _linked(root, path)]


def _say(message: str, *, err: bool = True) -> None:
    typer.echo(f"coga: {message}", err=err)


def _commands(lines: list[str]) -> str:
    return "\n".join(f"  {line}" for line in lines)


def _git_script(cfg: Config, command: str, state: dict | None = None) -> subprocess.CompletedProcess[str]:
    script = packaged_template_path("bootstrap", "skills", "git", "migration-publish", "run.py")
    return subprocess.run(
        [sys.executable, str(script), command],
        cwd=cfg.repo_root, text=True, check=False,
        input=None if state is None else json.dumps(state),
        stdout=subprocess.PIPE if command == "check" else None,
    )


def _run_worker(cfg: Config, name: str) -> int:
    script = bootstrap_path(cfg, name) / "ticket.py"
    return subprocess.run(
        [sys.executable, str(script), "--apply"], cwd=cfg.repo_root, check=False,
    ).returncode


def _stop(code: int) -> int:
    suppress_session_exit()
    return code


def admit(
    cfg: Config, *, sweep: bool, inactive: bool = False,
    legacy: LegacyLedger | None = None,
) -> int | None:
    """None admits the invocation; an int ends it with that exit code.

    `sweep` selects the unattended policy (apply when active, skip when
    `inactive`); otherwise the caller is a launch, which asks first. Every
    non-None result has already suppressed the session exit.
    """
    try:
        return _admit(cfg, sweep=sweep, inactive=inactive, legacy=legacy or LegacyLedger(cfg))
    except KeyboardInterrupt:
        suppress_session_exit()
        raise


def _admit(cfg: Config, *, sweep: bool, inactive: bool, legacy: LegacyLedger) -> int | None:
    found = detect(cfg, legacy)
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
    if sweep and inactive:
        _say(
            f"{header}\nThe repo is inactive, so the sweep leaves it unchanged and "
            f"runs nothing. When it is active again, run\n{_commands(found.commands())}",
            err=False,
        )
        return _stop(0)
    linked = _linked_targets(cfg, found)
    if linked:
        _say(
            f"{header}\nThe migration would write through a symlink: "
            f"{', '.join(str(p) for p in linked)}. Migrate by hand with\n"
            f"{_commands(found.commands())}\nNothing was started."
        )
        return _stop(2)
    if not sweep:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            _say(f"{header}\nRun\n{_commands(found.commands())}\nthen retry. Nothing was started.")
            return _stop(2)
        _say(header)
        if not typer.confirm("migrate now?", default=False):
            _say(f"Not migrated. Run\n{_commands(found.commands())}\nthen retry.")
            return _stop(2)
    return _apply(cfg, found)


def _apply(cfg: Config, found: Detection) -> int | None:
    checked = _git_script(cfg, "check")
    if checked.returncode != 0:
        _say(f"cannot migrate automatically; nothing was changed. Or migrate by hand with\n"
             f"{_commands(found.commands())}")
        return _stop(2)
    state = json.loads(checked.stdout)
    workers = (
        (["migrate-in-progress"] if found.in_progress else [])
        + (["migrate-recurring-state"] if found.unmigrated else [])
    )
    for name in workers:
        code = _run_worker(cfg, name)
        if code != 0:
            restored = _git_script(cfg, "restore", state).returncode == 0
            if state["mode"] != "git":
                note = "this checkout is not in Git, so its changes stay in place; review them"
            elif restored:
                note = "the checkout was restored"
            else:
                note = "restoring the checkout failed; see above"
            _say(f"`{name}` failed (exit {code}); {note}. Nothing was published or started.")
            return _stop(1)
    published = _git_script(cfg, "publish", state)
    if published.returncode != 0:
        return _stop(1)
    if state["mode"] != "git":
        _say("not a Git checkout; migrated in place without a commit", err=False)
    after = detect(cfg, LegacyLedger(cfg))
    if after.convertible or after.stale:
        _say("the migration finished but old-format state remains:\n"
             + _commands(after.summary()))
        return _stop(1)
    return None


__all__ = ["REMOVE_AFTER", "Detection", "admit", "detect"]
