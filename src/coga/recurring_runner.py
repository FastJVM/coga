"""Run locally scheduled and on-demand recurring work."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import typer

from coga.aliases import DEFAULT_ALIASES, validate_aliases
from coga.blackboard import append_blocker_text, open_blockers
from coga.compose import LaunchContext
from coga.config import Config, ConfigError, ConfigParseError, load_config, step_script_env
from coga.launch import LaunchBail, interactive_stdio_has_tty
from coga.launch_script import SCRIPT_ENTRY_POINT, prepare_launch_hook
from coga.logfile import append_log, append_session_log
from coga.mark import PREPARE_ACTIVE_ERRORS, mark_active, mark_blocked, mark_done
from coga.notification import notify
from coga.workflow import WorkflowError
from coga.recurring import (
    _AGENT_NEEDS_TTY, _AGENT_NEEDS_TTY_LABEL, _last_firing,
    _period_key, DueScan, DueTask, LegacyLedger, RecurringError, SWEEP_ACTOR,
    assert_frozen_delegation, create_named, frozen_task_delegate,
    load_effective_template, resolve_agent_delegate,
    resolve_template_source, recurring_dir, run_status, scan_due, valid_template_name,
)
from coga.recurring_activity import RepoActivity, check_activity
from coga.recurring_autofix import (
    RunRecord, TaskOutcome, blackboard_for_ref, outcome_for_ref, run_autofix,
    scan_lines_for_record,
)
from coga.recurring_checkout import prepare_checkout, repo_identity
from coga.session import NESTED_ENV, SESSION_ROOT_ENV, SUPPRESS_FILE_ENV, suppress_session_exit
from coga.recurring_state import (
    RecurringStateError,
    restore_recurring_section,
    snapshot_recurring_section,
)
from coga.repl_supervisor import _TIMEOUT_EXIT_CODE
from coga.run_state import RunStateError, apply_tmp_env, launch_tmp_scope, preflight_work_dir
from coga.session_limits import resolve_idle_timeout, resolve_max_session
from coga.step_scripts import (
    StepScriptError,
    exit_failure,
    preflight_exit,
    run_enter_before_step,
    run_exit_after_transition,
)
from coga.task_env import host_repo_root
from coga.taskfile import TaskFileError, split_body, with_blackboard
from coga.tasks import TaskRef, read_ticket
from coga.ticket import Ticket, TicketError
from coga.validate import TaskValidationError, assert_task_valid
from coga.workspace_discovery import discover_coga_repos


RECURRING_STATE_PUBLISHER = "git/recurring-exit"
"""Skill whose `run.py publish-state` publishes the runner's template state."""

_RECURRING_IDLE_TIMEOUT_SECONDS = 900.0


def recurring_owner_refusal(cfg: Config) -> str | None:
    """Why this operator may not launch recurring here, or None if they may.

    Recurring sweeps create run tickets, record serviced periods in template
    state and then launch real work, so two *different* operators sweeping
    the same repo from their own clones would race each other. This gate is
    the only "one host" mechanism: there is no claim or lock beyond it. The committed `owner` in `coga.toml` picks one of
    them: every clone reads the same name, and only the operator whose
    machine-local `user` matches it may launch.

    A **policy gate, not a lock.** Same-machine overlap is already prevented by
    the sweep being sequential and foreground; the owner running two clones of
    their own can still race, and this does not try to stop them. `--force` is
    gated too — a deliberate takeover is a committed `owner` change, not a
    flag. A repo with no `owner` set behaves exactly as before.
    """
    return _recurring_owner_refusal(cfg, cfg.owner)



def _recurring_owner_refusal(cfg: Config, owner: str) -> str | None:
    """Apply the owner policy using an explicitly resolved committed value."""
    if not owner or cfg.current_user == owner:
        return None
    who = (
        f"this checkout runs as {cfg.current_user!r}"
        if cfg.current_user
        else "this checkout has no `user` set in coga.local.toml"
    )
    return (
        f"Recurring launches in this repo belong to {owner!r} "
        f"(`owner` in coga.toml); {who}. Recurring is gated to one operator so "
        "two clones cannot sweep the same repo at once — ask them to run it, "
        "or change the committed `owner` to take it over."
    )



def _repo_label(coga_os: Path, root: Path) -> str:
    host_repo = coga_os.parent
    try:
        relative = host_repo.relative_to(root)
    except ValueError:
        return str(host_repo)
    return host_repo.name if relative == Path(".") else str(relative)



def _task_outcome(
    cfg: Config,
    template: str,
    ref: TaskRef | None,
    *,
    kind: str | None = None,
    result: str = "",
    exit_code: int | None = None,
    template_damage: str | None = None,
    detail: str = "",
    blocked: str = "",
) -> TaskOutcome:
    """Classify one run for the record.

    The ticket's status after the run *is* the outcome. A finished run is
    deleted at completion, so a missing ticket after a clean launch means it
    completed. `blocked` is the reason `_block_if_unfinished` gave when the
    runner itself blocked a run the launch left open.

    `template_damage` is the one thing status cannot express: a run that closed
    its own step cleanly *and* overwrote the template it was composed from. It
    overrides an otherwise-clean result so the sweep counts it as a problem.
    """
    status = outcome_for_ref(cfg, ref)
    if not result:
        # Status first, `kind` only to explain it. `kind == "script"` says the
        # deterministic phase ended the launch — including the ordinary success
        # where it closed the step itself — so reading it as a failure would
        # report every healthy `ticket.py` template as unfinished.
        if blocked:
            result = "timed-out" if kind == "timeout" else "unfinished"
            detail = f"the runner blocked it: {blocked}"
        elif status == "done":
            result = "completed"
            if kind == "timeout":
                detail = (
                    "late teardown: done signal not observed before liveness stop; "
                    f"ticket is {status}"
                )
        elif status == "canceled":
            result, detail = "failed", "the run was canceled"
        elif kind == "timeout":
            result = "timed-out"
            detail = detail or (
                "liveness watchdog tore the session down before it signalled done"
            )
        elif status is None:
            result = "completed"
            detail = ""
        elif status == "blocked":
            result = "unfinished"
            detail = (
                "the deterministic `ticket.py` phase recorded a blocker"
                if kind == "script"
                else "the agent blocked on a human answer"
            )
        elif kind == "script":
            result = "unfinished"
            detail = (
                "the deterministic `ticket.py` phase stopped before the step closed"
            )
        elif kind == "agent-refused":
            result = "unfinished"
            detail = "the sweep refused the run's agent phase before spawn"
        else:
            result = "unfinished"
            detail = detail or f"the run exited without a terminal transition; it is {status}"
    if template_damage:
        # Overrides even a clean `completed`: the run finished its own work and
        # destroyed the instructions for the next one. That is the failure this
        # check exists for, so it must not be reportable as success.
        result = "damaged-template"
        detail = f"{detail}; {template_damage}" if detail else template_damage
    return TaskOutcome(
        template=template,
        slug=ref.id_slug if ref else template,
        result=result,
        exit_code=exit_code,
        final_status=status,
        detail=detail,
        blackboard=blackboard_for_ref(ref),
    )


def _record_outcome(
    cfg: Config, record: RunRecord, pub: _Publication, outcome: TaskOutcome,
    period: str | None, notes: list[str] | None = None,
) -> None:
    """Record one run: run record, damage warning, and its outcome line.

    `COGA_AUTOFIX=0` deliberately disables run-log rendering and analysis, but
    damage to the next firing's instructions cannot become silent with it.
    The structured outcome still feeds the analyst when enabled; stderr is the
    unconditional correction-loop signal.
    """
    record.add(outcome)
    reasons = list(notes or [])
    if outcome.result == "completed":
        _log_outcome(cfg, pub, outcome.template, period, "ok", "; ".join(reasons))
    else:
        fallback = (
            f"{outcome.result}, exit {outcome.exit_code}"
            if outcome.exit_code else outcome.result
        )
        reasons.insert(0, outcome.detail or fallback)
        _log_outcome(cfg, pub, outcome.template, period, "failed", "; ".join(reasons))
    if outcome.result != "damaged-template":
        return
    typer.secho(
        f"Recurring template {outcome.template!r} was damaged by "
        f"{outcome.slug}: {outcome.detail}\n"
        "Repair the template from git history before another firing.",
        fg=typer.colors.RED,
        err=True,
    )


@dataclass(frozen=True)
class DelegatedRunResult:
    """Exit status plus the delegated supervisor's termination class.

    `detail` carries a refusal's reason (an enter-script failure, a bad
    status) into the run record's note, as `LaunchBail.reason` does for an
    ordinary period.
    """

    exit_code: int
    kind: str | None
    detail: str = ""



def _template_description(cfg: Config, template: str) -> str | None:
    """A recurring template's body above its blackboard fence, or None.

    That region is the template's *instructions*: `create_template` copies it
    into every period task, so it is what the next firing composes as its own
    prompt. A firing legitimately rewrites its template's blackboard — that is
    where cross-run state lives — but never the region above the fence.

    None means "nothing to compare": the file is unreadable, or it carries no
    single fence, so the body and the blackboard cannot be told apart. Callers
    read None-before as "no baseline" and None-after as damage.
    """
    # Compare the *selected definition*. For a package-backed job the repo
    # parent is a state-only carrier: its above-fence region (the reserved
    # marker) is compared too, so a firing that writes prose above the
    # carrier's fence is still damage while ordinary state updates are not.
    src = resolve_template_source(cfg, template)
    definition = src.ticket_path or (recurring_dir(cfg) / template / "ticket.md")
    paths = [definition]
    state = src.state_dir / "ticket.md"
    if state != definition and (state.exists() or state.is_symlink()):
        paths.append(state)
    regions: list[str] = []
    for path in paths:
        try:
            above, _ = split_body(Ticket.read(path).body)
        except (OSError, UnicodeError, TicketError, TaskFileError):
            # `UnicodeError` alongside the rest, as the four sibling
            # `Ticket.read` call sites in this module do: `read_text` raises
            # `UnicodeDecodeError` on a non-UTF-8 file, and a corrupt template
            # must not abort the sweep with a traceback from a check that only
            # observes.
            return None
        regions.append(above)
    return "\n".join(regions)



def _template_damage(before: str | None, after: str | None) -> str | None:
    """Return how a firing damaged its own recurring template, or None.

    The failure this exists for: a run told to "replace the `## Run Summary`
    section" resolved that section by plain-text search, wrote from there to end
    of file, and pasted its own notes over the template's instructions and its
    blackboard fence. The run still reached `done`, so the sweep called it
    `completed` and reported `problems: 0` — nothing had ever looked at the
    template file. Compare the bytes instead of trusting the lifecycle status.
    """
    if before is None:
        # No baseline — a template that was already fence-less or unreadable
        # before this firing is `coga validate`'s finding, not this run's.
        return None
    if after is None:
        return (
            "the firing left its recurring template without exactly one "
            "readable blackboard fence — it now has none, or more than one — "
            "so its Description is no longer separable from the run's own "
            "notes; the next firing would compose this run's output as its "
            "instructions. Check which case it is before repairing: a run "
            "whose notes quote the fence on its own line duplicates it, which "
            "is a different repair from one that overwrote it"
        )
    if after != before:
        return (
            "the firing rewrote its recurring template's Description (the "
            "region above the blackboard fence); a firing may only write below "
            "the fence. Confirm against git history before restoring anything: "
            "both reads come from the live working tree, so a run that left the "
            "checkout on another branch, or that fast-forwarded repo state "
            "mid-run, can surface a legitimate edit here"
        )
    return None



def _damage_since(cfg: Config, template: str, before: str | None) -> str | None:
    """`_template_damage` against the template's bytes as they are right now.

    Every call site is the same pair — the baseline captured before dispatch,
    re-read after the run — so it is spelled once here rather than five times.
    """
    return _template_damage(before, _template_description(cfg, template))



def _valid_agent_override(cfg: Config, agent_override: str | None) -> bool:
    """Fail loud on an unknown recurring agent, even when no task is due."""
    if agent_override is None:
        return True
    try:
        cfg.agent_type(agent_override)
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        return False
    return True



def _recurring_launch_context(interactive: bool) -> LaunchContext:
    """Map this recurring invocation onto its composed session-conduct layer.

    Every runner-owned spelling — the bare sweep, `--force`, `coga run
    recurring-scan`, a named `recurring launch <name>`, an ordinary period
    task's agent phase, and a delegated stateless bootstrap session — is a
    queue: nobody is necessarily watching, so an agent that asks and waits
    hangs the sweep until a liveness timeout fails the task. `--interactive`
    is the operator stepping through by hand, which is a genuinely attended
    session. The entry point already knows which it is, so no ticket field,
    config option, or user-facing session-mode knob is involved.
    """
    return "attended" if interactive else "recurring"



def _firing_label(last_fire: datetime, now: datetime) -> str:
    """Human label for a scheduled firing — 'ready' or 'overdue Nd'."""
    delta = now - last_fire
    stamp = last_fire.strftime("%a %H:%M")
    if delta.total_seconds() < 86400:
        return f"ready ({stamp})"
    return f"overdue {delta.days}d ({stamp})"



def _row_action(task: DueTask) -> tuple[str, str | None]:
    """The scan-row action text for one template and its console color."""
    if task.ref is None:
        return "skip (ran this period)", typer.colors.BRIGHT_BLACK
    if task.open_run:
        return f"open run ({task.status})", typer.colors.RED
    if task.launchable:
        return "→ launch", typer.colors.GREEN
    return f"skip ({task.status})", typer.colors.BRIGHT_BLACK


def scan_rows(scan: DueScan, now: datetime) -> list[tuple[str, str, str, str | None]]:
    """`(template, when, action, color)` for every row of the scan table.

    Shared by the console table and the plain-text run record so both say the
    same thing about each template.
    """
    rows: list[tuple[str, str, str, str | None]] = []
    for task in scan.tasks:
        action, color = _row_action(task)
        rows.append((task.template, _firing_label(task.last_fire, now), action, color))
    for name, last_fire in scan.inactivity_skips:
        when = "-" if last_fire is None else _firing_label(last_fire, now)
        rows.append((name, when, f"skip ({scan.inactivity_reason})", typer.colors.BRIGHT_BLACK))
    for name, last_fire, _reason in scan.agent_refusals:
        rows.append((
            name, _firing_label(last_fire, now),
            f"skip ({scan.agent_refusal_label})", typer.colors.YELLOW,
        ))
    for name, msg in scan.errors:
        rows.append((name, "", f"skip (error: {msg})", typer.colors.RED))
    return rows


def _print_table(scan: DueScan) -> None:
    """Print a one-line-per-template scan summary."""
    now = datetime.now()
    rows = scan_rows(scan, now)
    if not rows:
        return
    typer.echo(f"Recurring scan — {now:%Y-%m-%d %H:%M}\n")
    for name, when, action, color in rows:
        styled = typer.style(action, fg=color) if color else action
        typer.echo(f"  {name:<20} {when:<26} {styled}")


@dataclass
class _Publication:
    """What this sweep or named launch hands to the runner's state commit.

    Track outcome refs separately from template files and finished leftovers.
    Load errors can have an outcome without a readable state file.
    """

    templates: set[str] = field(default_factory=set)
    states: set[str] = field(default_factory=set)
    removed: list[TaskRef] = field(default_factory=list)
    log_failed: bool = False


def _one_line(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _log_outcome(
    cfg: Config, pub: _Publication, template: str, period: str | None,
    result: str, reason: str = "",
) -> None:
    """Append this template's one outcome line for this sweep or named launch.

    `run <period> ok|failed|skipped (<reason>)` under `recurring/<name>`,
    actor `system:recurring`, written to the session log
    (`append_session_log`) because an open run ticket has the same ref. History only: nothing reads it back to
    decide what to run.
    """
    message = f"run {period or '-'} {result}"
    if reason:
        message += f" ({_one_line(reason)})"
    try:
        append_session_log(cfg, _recurring_ref(template), SWEEP_ACTOR, message)
    except OSError as exc:
        pub.log_failed = True
        typer.secho(
            f"recurring/{template}: could not record its outcome: {exc}",
            fg=typer.colors.RED, err=True,
        )
    pub.templates.add(template)


def _recurring_ref(template_name: str) -> str:
    """The log tag for a template — `recurring/<name>`."""
    return f"recurring/{template_name}"


def _report_open_run(
    cfg: Config, pub: _Publication, record: RunRecord, task: DueTask,
) -> None:
    """Skip a template whose run ticket already exists: notify once, log once."""
    assert task.ref is not None
    reason = f"open run ({task.status})"
    detail = (
        f"{task.ref.id_slug} is {task.status}; the sweep creates no new run "
        "until a human finishes or deletes it"
    )
    if task.detail:
        detail += f". {task.detail}"
    record.scan_problems.append((task.ref.id_slug, detail))
    owner = None
    try:
        owner = read_ticket(task.ref).owner
    except (TicketError, OSError, UnicodeError):
        pass
    notify(
        cfg, f"⚠️ *recurring/{task.template}* skipped: {detail}",
        kind="recurring-error", important=True, fatal=False,
        owner=owner or cfg.current_user, task_path=task.ref.path,
    )
    _log_outcome(cfg, pub, task.template, task.period_key, "skipped", reason)


def _report_scan(
    cfg: Config, scan: DueScan, record: RunRecord, pub: _Publication,
) -> bool:
    """Print, notify and log everything the scan decided; True on any problem.

    Open runs, template errors and agent refusals each get their one outcome
    line here; created runs get theirs after they launch.
    """
    for ref in scan.removed_runs:
        typer.echo(f"Deleted finished run {ref.id_slug}")
    for task in scan.tasks:
        if task.created and task.ref is not None:
            typer.echo(f"Created {task.ref.id_slug}")
    _print_table(scan)
    record.scan_lines.extend(scan_lines_for_record(scan))
    record.scan_errors.extend(scan.errors)
    pub.states.update(task.template for task in scan.tasks if not task.open_run)
    pub.removed.extend(scan.removed_runs)
    pub.templates.update(ref.slug for ref in scan.removed_runs)
    for task in scan.open_runs:
        _report_open_run(cfg, pub, record, task)
    for name, msg in scan.errors:
        _log_outcome(cfg, pub, name, scan.error_periods.get(name), "failed", msg)
    for name, _, reason in scan.agent_refusals:
        _log_outcome(cfg, pub, name, scan.error_periods.get(name), "skipped", reason)
    skipped = scan.errors + [(name, reason) for name, _, reason in scan.agent_refusals]
    if skipped:
        bullets = "\n".join(f"• {name}: {reason}" for name, reason in skipped)
        notify(
            cfg, f"⚠️ recurring scan skipped {len(skipped)} template(s)\n{bullets}",
            kind="recurring-error", important=True, fatal=False,
        )
    return bool(scan.errors or scan.open_runs or scan.agent_refusals or scan.unknown_workflow)


def _publish_recurring_state(
    cfg: Config, pub: _Publication,
) -> bool:
    """Publish template state, removed leftovers and outcome lines; True if ok.

    The publisher records a failed push on a local ticket so the owner can
    retry the same paths with `coga sync` after the run has been deleted.
    """
    args: list[str] = []
    for name in sorted(pub.states):
        args += ["--state", name]
    for ref in pub.removed:
        # Also when a later firing reuses the path: the publisher replaces the
        # base's earlier run and publishes its retired history.
        args += ["--remove", ref.path.name]
    for name in sorted(pub.templates):
        args += ["--log-ref", _recurring_ref(name)]
    if not args:
        return True
    try:
        with launch_tmp_scope(cfg, sweep=False) as scope:
            script = prepare_launch_hook(cfg, RECURRING_STATE_PUBLISHER, scope)
            env = apply_tmp_env(step_script_env(None), scope)
            env["COGA_COGA_OS_ROOT"] = str(cfg.repo_root.resolve())
            code = subprocess.run(
                [sys.executable, str(script), "publish-state", *args],
                cwd=host_repo_root(cfg), env=env, check=False,
            ).returncode
    except (RunStateError, ConfigError, OSError) as exc:
        typer.secho(
            f"Recurring state was not published: {exc}", fg=typer.colors.RED, err=True,
        )
        return False
    if code:
        message = (
            f"Recurring state was not published (publisher exit {code}). See "
            "the publisher diagnostic for recovery in this checkout."
        )
        typer.secho(message, fg=typer.colors.RED, err=True)
        notify(
            cfg, f"⚠️ {cfg.repo_root.name}: {message}",
            kind="recurring-error", important=True, fatal=False,
        )
        return False
    return True


def admit_format(cfg: Config, **kwargs) -> int | None:
    """The temporary format bridge (`coga.format_bridge.admit`), imported late."""
    from coga.format_bridge import admit

    return admit(cfg, **kwargs)


def _refuse_non_owner(cfg: Config) -> bool:
    refusal = recurring_owner_refusal(cfg)
    if refusal is None:
        return False
    typer.secho(refusal, fg=typer.colors.RED, err=True)
    return True


def run_recurring_all_repos(
    scan_root: Path, *, force: bool = False, interactive: bool = False,
    agent_override: str | None = None,
) -> int:
    """Sweep each repository discovered under `scan_root` once.

    Checkouts are grouped by `repo_identity`. For each repository the parent
    loads its configuration, applies the owner gate and prepares the checkout
    (`prepare_checkout`); only a checkout whose preparation refuses falls
    through to the next checkout of the same repository. The first usable one
    runs the sweep in a child process that skips its own preparation.
    """
    root = scan_root.expanduser().resolve()
    if not root.is_dir():
        typer.secho(f"{root} is not a directory.", fg=typer.colors.RED, err=True)
        return 2
    repos = discover_coga_repos(root)
    if not repos:
        typer.echo(f"No Coga repos found under {root}.")
        return 1
    identities: dict[str, list[Path]] = {}
    for repo in repos:
        identities.setdefault(repo_identity(repo), []).append(repo)
    total = len(identities)
    extra = f" in {len(repos)} checkouts" if len(repos) != total else ""
    typer.echo(f"Found {total} Coga repo(s){extra} under {root}.")
    failed: list[str] = []
    unconfigured = 0
    not_owner = 0
    swept = 0
    for index, checkouts in enumerate(identities.values(), 1):
        outcome, label = _sweep_identity(
            checkouts, root, f"[{index}/{total}]", force=force,
            interactive=interactive, agent_override=agent_override,
        )
        if outcome == "swept":
            swept += 1
        elif outcome == "unconfigured":
            unconfigured += 1
        elif outcome == "not-owner":
            not_owner += 1
        else:
            failed.append(label)
    typer.echo(f"Swept {swept} of {total} Coga repo(s).")
    if unconfigured:
        typer.echo(f"Skipped {unconfigured} unconfigured repos.")
    if not_owner:
        typer.echo(f"Skipped {not_owner} repo(s) owned by another operator.")
    if failed:
        typer.echo(f"Recurring failed in {len(failed)} repo(s): {', '.join(failed)}.")
    return int(bool(failed))


def _gated_config(repo: Path, label: str) -> Config | str:
    """The checkout's configuration, or the outcome that ends its repository."""
    try:
        cfg = load_config(repo)
        validate_aliases({**DEFAULT_ALIASES, **cfg.aliases})
    except ConfigParseError as exc:
        typer.echo(f"{label}: {exc}", err=True)
        return "failed"
    except ConfigError:
        return "unconfigured"
    refusal = recurring_owner_refusal(cfg)
    if refusal is not None:
        typer.echo(f"{label} — {refusal}", err=True)
        return "not-owner"
    return cfg


def _sweep_identity(
    checkouts: list[Path], root: Path, position: str, *, force: bool,
    interactive: bool, agent_override: str | None,
) -> tuple[str, str]:
    """Sweep one repository from its first usable checkout.

    Returns the outcome (`swept`, `failed`, `unconfigured` or `not-owner`)
    and the label to report it under.
    """
    refused: list[tuple[str, str]] = []
    last_cfg: Config | None = None
    for repo in checkouts:
        label = _repo_label(repo, root)
        gated = _gated_config(repo, label)
        if isinstance(gated, str):
            return gated, label
        prepared = prepare_checkout(repo)
        if prepared.refusal is not None:
            # Stdout, so a sweep log that keeps only stdout shows the skip.
            typer.echo(f"{label} — skipped: {prepared.refusal}")
            refused.append((label, prepared.refusal))
            last_cfg = gated
            continue
        if prepared.moved:
            gated = _gated_config(repo, label)
            if isinstance(gated, str):
                return gated, label
        typer.echo(f"\n{position} {label}")
        try:
            status = _run_repo_recurring(
                repo, force=force, interactive=interactive,
                agent_override=agent_override,
            )
        except OSError as exc:
            typer.echo(f"{label}: {exc}", err=True)
            status = 1
        if status:
            # Stdout, beside the repo's own scan output: a sweep log that keeps
            # only stdout must still show which repos failed.
            typer.echo(f"{label} — recurring exited {status}")
            return "failed", label
        return "swept", label
    label = refused[0][0]
    typer.echo(f"{label} — no usable checkout of this repo; recurring did not run")
    if last_cfg is not None:
        bullets = "\n".join(f"• {where}: {reason}" for where, reason in refused)
        notify(
            last_cfg, f"⚠️ {label}: no usable checkout for the recurring sweep\n{bullets}",
            kind="recurring-error", important=True, fatal=False,
        )
    return "failed", label


def _run_repo_recurring(
    repo: Path, *, force: bool, interactive: bool,
    agent_override: str | None,
) -> int:
    """Sweep one repo in a child; a same-root child cannot skip this process's session exit
    by itself, so its format-bridge stop reaches here through a marker file."""
    argv = [sys.executable, "-m", "coga.cli", "run", "recurring-scan"]
    if force:
        argv.append("--force")
    if interactive:
        argv.append("--interactive")
    if agent_override:
        argv.extend(("--agent", agent_override))
    # The `--all` parent already prepared this checkout and re-read its config.
    argv.append("--checkout-prepared")
    with tempfile.TemporaryDirectory() as tmp:
        marker = Path(tmp) / "suppress"
        env = {**os.environ, SUPPRESS_FILE_ENV: str(marker)}
        try:
            return subprocess.run(argv, cwd=repo, env=env, check=False).returncode
        finally:
            parent_root = os.environ.get(SESSION_ROOT_ENV)
            if marker.exists() and parent_root and Path(parent_root).resolve() == repo.resolve():
                suppress_session_exit()


def run_recurring_scan_recipe(cfg: Config, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="coga run recurring-scan")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--agent")
    parser.add_argument("--checkout-prepared", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    return run_recurring_scan(
        cfg, force=args.force, interactive=args.interactive,
        agent_override=args.agent,
        checkout_prepared=args.checkout_prepared,
    )


def run_recurring_scan(
    cfg: Config, *, force: bool = False, interactive: bool = False,
    agent_override: str | None = None,
    checkout_prepared: bool = False,
) -> int:
    """Read due work and execute it sequentially in this checkout.

    `checkout_prepared` is set by the `--all` parent, which has already run
    `prepare_checkout` and re-read the configuration; the owner check above
    still runs as a defense.

    Exits 2 when any template was skipped for an open run, refused, or
    failed, after every remaining due job has run; otherwise 0.
    """
    if _refuse_non_owner(cfg) or not _valid_agent_override(cfg, agent_override):
        return 2
    if not checkout_prepared:
        prepared = _prepare_checkout(cfg, agent_override)
        if prepared is None:
            return 2
        cfg = prepared
    try:
        preflight_work_dir(cfg)
    except RunStateError as exc:
        typer.echo(str(exc), err=True)
        return 2
    today = datetime.now().date()
    activity = RepoActivity() if force else check_activity(cfg, today)
    if activity.error:
        typer.echo(f"Recurring activity unknown ({activity.error}); treating repo as active.", err=True)
    # Forced scheduling still needs the real activity decision if a migration is due.
    legacy = LegacyLedger(cfg)
    bridged = admit_format(cfg, sweep=True, inactive=None if force else activity.inactive, legacy=legacy)
    if bridged is not None:
        return bridged
    if activity.inactive:
        typer.echo(
            f"Local ticket activity last recorded {activity.inactive_since} "
            f"(window {cfg.recurring_idle_days} days)."
        )
    record = RunRecord(
        started=datetime.now(), repo=cfg.repo_root.name, force=force,
        interactive=interactive, agent_override=agent_override,
    )
    pub = _Publication()
    agent_refusal = None if interactive_stdio_has_tty() else _AGENT_NEEDS_TTY
    problem = False
    published = True
    try:
        scan = scan_due(
            cfg, force=force, allow_interactive=agent_refusal is None,
            inactive_since=activity.inactive_since,
            agent_unavailable_reason=agent_refusal,
            agent_unavailable_label=_AGENT_NEEDS_TTY_LABEL,
            legacy=legacy,
        )
        problem = _report_scan(cfg, scan, record, pub)
        due = scan.due
        if not due:
            if scan.open_runs:
                typer.echo("No new recurring runs; see the open runs above.")
            elif scan.agent_refusals:
                typer.echo("No due recurring tasks could be launched.")
            elif scan.errors:
                typer.echo("No recurring tasks launched; see template errors.")
            else:
                typer.echo("No recurring tasks due.")
        for task in due:
            assert task.ref is not None
            ok = _launch_period(
                cfg, task.ref, template=task.template, period=task.period_key,
                interactive=interactive, agent_override=agent_override,
                record=record, pub=pub, agent_spawn_refusal=agent_refusal,
            )
            problem = problem or not ok
    finally:
        published = _publish_recurring_state(cfg, pub)
        if not activity.inactive or record.outcomes:
            run_autofix(cfg, record, agent_override=agent_override)
    return 2 if problem or not published or pub.log_failed else 0


def _prepare_checkout(cfg: Config, agent_override: str | None) -> Config | None:
    """Bring the checkout to the remote base before anything is created.

    Runs once per sweep (and per named launch) ahead of `scan_due`, which
    creates run tickets and deletes finished leftovers. A refusal creates
    nothing. Returns the configuration to continue with: re-read when the
    fast-forward moved `HEAD`, with the owner gate applied again. None means
    refuse with exit 2.
    """
    prepared = prepare_checkout(cfg.repo_root)
    if prepared.refusal is not None:
        typer.echo(prepared.refusal, err=True)
        notify(
            cfg, f"⚠️ {cfg.repo_root.name}: {prepared.refusal}",
            kind="recurring-error", important=True, fatal=False,
        )
        return None
    if not prepared.moved:
        return cfg
    try:
        cfg = load_config(cfg.repo_root)
        validate_aliases({**DEFAULT_ALIASES, **cfg.aliases})
    except ConfigError as exc:
        typer.echo(f"Configuration after pulling the base: {exc}", err=True)
        return None
    if _refuse_non_owner(cfg) or not _valid_agent_override(cfg, agent_override):
        return None
    return cfg


def _block_if_unfinished(cfg: Config, ref: TaskRef, reason: str) -> bool:
    """Move a run the launch left `active` to `blocked`; True when it did.

    The same write as `coga block` (`append_blocker_text` + `mark_blocked`,
    then the workflow's `exit` script), so `coga unblock` accepts it and the
    blocked run is published as the failure record. A run that already left
    an open ask gets no second one. A run carrying a `## Step exit failure`
    record is left alone: blocking would rerun the exit script over it.
    """
    if not ref.ticket_path.is_file():
        return False
    try:
        ticket = read_ticket(ref)
    except (TicketError, OSError, UnicodeError):
        return False
    # Only a run still `active` is unfinished: an explicit pause (or any
    # other lifecycle transition made during the launch) is left as is.
    if ticket.status != "active" or exit_failure(cfg, ref) is not None:
        return False
    try:
        preflight_exit(cfg, ticket.workflow)
        if not open_blockers(ref.ticket_path):
            region = split_body(ticket.body)[1] or ""
            ticket.body = with_blackboard(
                ticket.body, append_blocker_text(region, SWEEP_ACTOR, reason)[0],
            )
        mark_blocked(
            cfg, ref, ticket, actor=SWEEP_ACTOR,
            log_message=f"blocked: {reason}",
            slack_text=f"🛑 recurring run *{ref.id_slug}* blocked: {reason}",
            echo=f"{ref.id_slug}: blocked — {reason}",
        )
    except (StepScriptError, TaskFileError, TaskValidationError, OSError) as exc:
        typer.secho(
            f"{ref.id_slug}: could not block the unfinished run: {exc}",
            fg=typer.colors.RED, err=True,
        )
        return False
    run_exit_after_transition(cfg, ref, ticket.workflow)
    return True


def _human_handoff(cfg: Config, ref: TaskRef) -> str | None:
    """The human an active run's current step hands off to, if any."""
    from coga.launch import human_handoff

    try:
        ticket = read_ticket(ref)
    except (TicketError, OSError, UnicodeError):
        return None
    if ticket.status != "active":
        return None
    return human_handoff(cfg, ref, ticket)


def _unfinished_reason(
    ref: TaskRef, *, kind: str | None, code: int, detail: str, elapsed: float,
    agent_spawn_refusal: str | None,
) -> str:
    """Why a launch returned with its run still open, for the blocker ask."""
    if kind == "timeout":
        return f"timed out after {int(elapsed)}s"
    if code and kind == "script-failed":
        reason = f"{SCRIPT_ENTRY_POINT} exited {code}"
        return f"{reason}: {_one_line(detail)}" if detail else reason
    if detail:
        return _one_line(detail)
    if code:
        return f"agent session exited {code} with the step open"
    if kind == "agent-refused" or (kind == "script" and agent_spawn_refusal):
        return _one_line(agent_spawn_refusal or "the agent phase was refused before spawn")
    if kind == "script":
        return f"{SCRIPT_ENTRY_POINT} ended with the step open"
    return "agent session ended with the step open"


def _run_delegated_task(
    cfg: Config, ref: TaskRef, *, agent_override: str | None = None,
    idle_timeout: float | None = None, max_session: float | None = None,
    launch_context: LaunchContext = "recurring", activate_if_needed: bool = False,
) -> DelegatedRunResult:
    from coga.launch import launch_with_before_spawn

    try:
        ticket = read_ticket(ref)
        delegate = frozen_task_delegate(ref, ticket)
        if delegate is None:
            raise RecurringError(f"{ref.id_slug} has no frozen delegate")
        resolve_agent_delegate(cfg, delegate)
        assert_frozen_delegation(ref, ticket, require_step=False)
        if ticket.status != "active" and not (
            activate_if_needed and ticket.status in {"draft", "paused"}
        ):
            raise RecurringError(f"{ref.id_slug} is {ticket.status}; cannot start its delegate")
        # The delegate launches a bootstrap target, not the run, so the run's
        # own step scripts run here: `enter` before the delegate starts,
        # `exit` after the runner completes the run below.
        failed_exit = exit_failure(cfg, ref)
        if failed_exit is not None:
            raise RecurringError(failed_exit)
        preflight_work_dir(cfg)
        try:
            if run_enter_before_step(cfg, ref, ticket.workflow, None):
                ticket = read_ticket(ref)
        except StepScriptError as exc:
            raise RecurringError(
                f"Cannot start {ref.id_slug} step {ticket.step}: {exc}; the "
                "delegate did not start."
            ) from exc

        def start_period() -> None:
            if ticket.status in {"draft", "paused"}:
                mark_active(cfg, ref, ticket, actor="system", log_message="activated delegated period")
            else:
                assert_task_valid(cfg, ref, action="launch delegate", ticket_override=ticket)
            assert_frozen_delegation(ref, ticket)
            append_log(cfg, ref.id_slug, "system", f"started delegate {delegate}")

        result = launch_with_before_spawn(
            delegate, agent_override=agent_override, idle_timeout=idle_timeout,
            max_session=max_session, return_timeout=True, launch_context=launch_context,
            before_spawn=start_period,
        )
        cfg = load_config(cfg.repo_root)
        if result.kind == "timeout":
            return DelegatedRunResult(result.exit_code or _TIMEOUT_EXIT_CODE, "timeout")
        if result.kind != "done" or result.exit_code:
            message = (
                f"{delegate} ended without its done signal ({result.kind or 'unknown'})"
            )
            typer.echo(f"{message}.", err=True)
            return DelegatedRunResult(result.exit_code or 2, result.kind or "unknown", message)
        if ref.ticket_path.is_file():
            try:
                current = read_ticket(ref)
            except (OSError, UnicodeError, TicketError) as exc:
                message = f"Cannot finalize delegated run {ref.id_slug}: {exc}"
                typer.echo(message, err=True)
                return DelegatedRunResult(2, "refused", message)
            if current.status == "active":
                assert_frozen_delegation(ref, current)
                mark_done(
                    cfg, ref, current, actor="system", log_message=f"task done (via {delegate})",
                    slack_text=f"🎉 {ref.id_slug} finished via {delegate}",
                )
                code = run_exit_after_transition(cfg, ref, current.workflow)
                if code:
                    return DelegatedRunResult(code, "refused", "the exit script failed")
        return DelegatedRunResult(0, "done")
    except LaunchBail as exc:
        typer.echo(exc.reason or str(exc), err=True)
        return DelegatedRunResult(exc.code, "refused", exc.reason or str(exc))
    except (ConfigError, RecurringError, TicketError, TaskValidationError, RunStateError, *PREPARE_ACTIVE_ERRORS) as exc:
        typer.echo(str(exc), err=True)
        return DelegatedRunResult(2, "refused", str(exc))


def _launch_period(
    cfg: Config, ref: TaskRef, *, template: str, period: str, interactive: bool,
    agent_override: str | None, record: RunRecord, pub: _Publication,
    agent_spawn_refusal: str | None = None,
) -> bool:
    """Launch one run this call created and settle it; True when it finished.

    After the launch returns: a run still `active` is blocked with a specific
    reason, the template's sweep-owned `## Recurring` section is restored if
    the run changed it, the template is checked for damage, and the outcome
    line is written.
    """
    try:
        ticket = read_ticket(ref)
    except (TicketError, OSError, UnicodeError) as exc:
        _record_outcome(
            cfg, record, pub,
            _task_outcome(cfg, template, ref, result="refused", detail=str(exc)),
            period,
        )
        return False
    if ticket.status != "active":
        _record_outcome(
            cfg, record, pub,
            _task_outcome(
                cfg, template, ref, result="refused",
                detail=f"run is {ticket.status}; not launched",
            ),
            period,
        )
        return False
    before = _template_description(cfg, template)
    try:
        state_path, recurring_before = snapshot_recurring_section(cfg, template)
    except RecurringStateError:
        state_path, recurring_before = None, None
    idle_timeout = resolve_idle_timeout(cfg, default=None if interactive else _RECURRING_IDLE_TIMEOUT_SECONDS)
    max_session = resolve_max_session(cfg)
    kind: str | None = None
    code = 0
    detail = ""
    started = time.monotonic()
    try:
        if frozen_task_delegate(ref, ticket):
            if agent_spawn_refusal:
                raise LaunchBail(2, agent_spawn_refusal)
            result = _run_delegated_task(
                cfg, ref, agent_override=agent_override, idle_timeout=idle_timeout,
                max_session=max_session, launch_context=_recurring_launch_context(interactive),
            )
            detail = result.detail
        else:
            from coga.launch import launch_recurring_period

            result = launch_recurring_period(
                ref.id_slug, agent_override=agent_override, idle_timeout=idle_timeout,
                max_session=max_session, launch_context=_recurring_launch_context(interactive),
                agent_spawn_refusal=agent_spawn_refusal,
            )
        kind, code = result.kind, result.exit_code
    except LaunchBail as exc:
        code, detail = exc.code, exc.reason or ""
        if exc.script_failed:
            kind = "script-failed"
        if detail:
            typer.echo(detail, err=True)
    except (RecurringError, TicketError, TaskValidationError, OSError, *PREPARE_ACTIVE_ERRORS) as exc:
        code, detail, kind = 2, str(exc), "refused"
        typer.echo(f"{ref.id_slug}: {exc}", err=True)
    handoff = None if code else _human_handoff(cfg, ref)
    reason = f"workflow step needs action from {handoff}" if handoff else _unfinished_reason(
        ref, kind=kind, code=code, detail=detail,
        elapsed=time.monotonic() - started, agent_spawn_refusal=agent_spawn_refusal,
    )
    blocked = reason if _block_if_unfinished(cfg, ref, reason) else ""
    notes: list[str] = []
    restored = False
    try:
        restored = state_path is not None and restore_recurring_section(state_path, recurring_before)
    except OSError as exc:
        code, detail = 2, f"could not restore recurring state: {exc}"
        notes.append(detail)
    if restored:
        notes.append("recurring state rewritten by run; restored")
        typer.secho(
            f"recurring/{template}: the run rewrote its `## Recurring` section; restored",
            fg=typer.colors.YELLOW, err=True,
        )
    if ref.ticket_path.is_file() and exit_failure(cfg, ref):
        code = code or 2
        kind = "refused"
        detail = detail or "the exit script failed to publish; the run is kept for `coga sync`"
    outcome = _task_outcome(
        cfg, template, ref, kind=kind,
        result="failed" if code and kind != "timeout" and not blocked else "",
        exit_code=code or None,
        template_damage=_damage_since(cfg, template, before),
        detail=detail if (code or handoff) and not blocked else "", blocked=blocked,
    )
    _record_outcome(cfg, record, pub, outcome, period, notes)
    return outcome.result == "completed"


def run_recurring_named(
    cfg: Config, name: str, *, interactive: bool = False,
    agent_override: str | None = None,
) -> int:
    """Run a named template now, with the current checkout's state.

    An explicit request: it runs the current period whatever
    `serviced_period` says, refused only by an open run. Exits 2 when the run
    was skipped, refused or failed.
    """
    if _refuse_non_owner(cfg) or not _valid_agent_override(cfg, agent_override):
        return 2
    prepared = _prepare_checkout(cfg, agent_override)
    if prepared is None:
        return 2
    cfg = prepared
    try:
        preflight_work_dir(cfg)
    except RunStateError as exc:
        typer.echo(str(exc), err=True)
        return 2
    # Temporary (simplify/13): removed by simplify/9 after 2027-03-09.
    if os.environ.get(NESTED_ENV) != "1":
        bridged = admit_format(cfg, sweep=False)
        if bridged is not None:
            return bridged
    record = RunRecord(
        started=datetime.now(), repo=cfg.repo_root.name, on_demand=name,
        interactive=interactive, agent_override=agent_override,
    )
    pub = _Publication()
    code = 2
    published = True
    try:
        code = _run_named(
            cfg, name, interactive=interactive, agent_override=agent_override,
            record=record, pub=pub,
        )
    finally:
        published = _publish_recurring_state(cfg, pub)
        if record.outcomes or record.scan_errors:
            run_autofix(cfg, record, agent_override=agent_override)
    return code or (0 if published and not pub.log_failed else 2)


def _current_period(cfg: Config, name: str) -> str | None:
    try:
        template = load_effective_template(cfg, name)
        return _period_key(template.schedule, _last_firing(template.schedule, datetime.now()))
    except (RecurringError, ValueError):
        return None


def _run_named(
    cfg: Config, name: str, *, interactive: bool, agent_override: str | None,
    record: RunRecord, pub: _Publication,
) -> int:
    if not valid_template_name(name):
        typer.echo(f"invalid recurring template name {name!r}", err=True)
        return 2
    source = resolve_template_source(cfg, name)
    if source.definition_dir is None and source.error is None and source.reason is None:
        reason = f"no recurring task `recurring/{name}/`"
        typer.echo(reason, err=True)
        record.scan_errors.append((name, reason))
        _log_outcome(cfg, pub, name, None, "failed", reason)
        return 2
    if source.error is None and not source.enabled:
        # Disabled, parked or unselected: refused with its remedy, no outcome line.
        typer.echo(source.refusal(), err=True)
        return 2
    try:
        outcome = create_named(cfg, name, removed_runs=pub.removed)
    except (RecurringError, WorkflowError) as exc:
        typer.echo(str(exc), err=True)
        record.scan_errors.append((name, str(exc)))
        _log_outcome(cfg, pub, name, _current_period(cfg, name), "failed", str(exc))
        return 2
    for removed in pub.removed:
        typer.echo(f"Deleted finished run {removed.id_slug}")
    if not outcome.created:
        status, detail = run_status(cfg, outcome.ref)
        typer.echo(
            f"{outcome.ref.id_slug} is an open run ({status}); finish or delete it "
            "before launching recurring/" + name,
            err=True,
        )
        _report_open_run(
            cfg, pub, record,
            DueTask(
                template=name, ref=outcome.ref, last_fire=datetime.now(),
                created=False, status=status, period_key=outcome.period_key,
                open_run=True, detail=detail,
            ),
        )
        return 2
    pub.states.add(name)
    typer.echo(f"Created {outcome.ref.id_slug}")
    ok = _launch_period(
        cfg, outcome.ref, template=name, period=outcome.period_key,
        interactive=interactive, agent_override=agent_override,
        record=record, pub=pub,
    )
    return 0 if ok else 2
