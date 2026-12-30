"""Sequential console launcher for launchable, agent-owned Coga work.

The default sweep covers the operator's `active` tickets (`--owner <name>`
retargets it to that owner's tickets, `--all-owners` to every owner's; the
operator running megalaunch stays `current_user`): each runs its current step,
exactly like a manual `coga launch <slug>`, whether or not an earlier session
crashed or was torn down mid-step. After that pass, a fixed-point dependency drain
re-lists the same owner's blocked tickets: when an open blocker names a known
task that is now done (or was deleted after finishing), megalaunch resolves
that ask with an explicit automatic answer. The dependent relaunches only
when no open asks remain. Each drain launch restarts the walk. A sweep and its
drain are one pass; passes repeat until one launches nothing, so work that
becomes ready during the run is picked up. A failed ticket gets one `failed`
row and is left alone for the rest of the run. The queue moves on when the
checkout is safe to reuse and stops when it is not.

An **explicit selection** (the `--pick` picker) runs only the
named tasks — whatever their owner; the owner flags only shape the list the
picker offers, which defaults to the operator's own tickets — and reaches wider —
any non-terminal status — by staging the run in three phases so every
human-in-the-loop step lands before the first launch: **prepare** (when the
operator accepts the CLI's batch prompt, each picked stub — no workflow or an
empty `## Description` — runs the guided `coga ticket` authoring interview so
it becomes launchable), **check** (every pick is validated against the
prepared view launch would give it, and the ones that still can't launch are
reported), then **launch** (each remaining ticket is prepared and run, in that
order, as its own turn comes). A picked `blocked`
ticket resumes interactively with the resolve-or-re-block preamble, returning
to `blocked` if the session exits with the ask still open. A selected ticket
that still can't launch (terminal, or a stub the interview left without a
workflow or description) is reported loudly instead of silently skipped — the human named it, so its
outcome is owed back. An optional directory narrows either mode to a `tasks/`
sub-tree, exactly like `coga status <dir>`.

Megalaunch is a set of normal interactive launches, not a headless drain: each
eligible step spawns the agent REPL under the PTY watcher exactly like
`coga launch`, so output streams live to the console and the done-sentinel
(`coga bump` / `mark done` / `mark canceled` / `block`) tears the REPL down
and hands control back to the sweep. Recurring's liveness-interval / session-limit backstops are armed
so one wedged agent can't starve the rest of the queue. Because the spawned
REPLs are interactive, the whole run requires a TTY — fail loud otherwise.
The TTY is transport, not an approval gate: a package-backed megalaunch prompt
directive tells the agent to announce its plan and continue, or to use
`coga block` when a real human decision or capability is unavailable.

Tasks are serviced oldest-first (by the `created:` field — committed content,
so the order survives clones where file mtimes don't), except that a
sub-directory holding `1-`/`2-`/`3-` prefixed tasks runs as one contiguous
block in number order, anchored where its oldest task would have run. See
`coga.service_order` for the key. The `--pick` list *displays* like the
default `coga status` view instead (last updated, newest first), but the
confirmed set still launches in this drain order.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import typer
import os
import signal
import sys
import time
import tomllib
import traceback

if os.name == "posix":
    import select
    import termios
    import tty

from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal
from coga import notification, run_state
from coga.authoring import resolve_authoring_agent
from coga.blackboard import (
    Blocker,
    open_blockers,
    parse_blockers_text,
    resolve_blockers_text,
    update_blackboard,
)
from coga.launch import (
    AgentPreparationError,
    interactive_stdio_has_tty,
    prepare_agent_launch,
    spawn_agent_session,
)
from coga.launch_script import run_script_phase, script_entry_point
from coga.session_limits import resolve_liveness_interval, resolve_session_limit, resolve_task_budget, wrap_after
from coga.config import Config, ConfigError, find_checkout_root, load_config
from coga.paths import TICKET_LOG_NAME, logs_dir, resolve_script_library, tasks_dir
from coga.recurring_checkout import RecurringCheckoutError, _expected_base, base_remote
from coga.logfile import append_log
from coga.lifecycle import TERMINAL_STATUSES, VALID_STATUSES
from coga.readiness import (
    LAUNCH_PREP_ERRORS,
    DescriptionMissing,
    MainAgentUnavailable,
    RequiredExtensionMissing,
    TicketTerminal,
    WorkflowMissing,
    prepared_copy,
    unlaunchable_reason,
)
from coga.launch import preparation_log_message
from coga.step_scripts import (
    StepScriptError,
    exit_failure,
    exit_failure_from_blackboard,
    log_checkout_failure,
    run_enter_before_step,
)
from coga.process_relay import run_foreground_child
from coga.repl_supervisor import (
    build_supervised_step_env,
    unsignalled_advance_warning,
)
from coga.task_env import clear_launch_env
from coga.validate import TaskValidationError, assert_task_valid
from coga.workflow import WorkflowError
from coga.taskfile import TaskFileError, read_blackboard, replace_blackboard, split_body, with_blackboard
from coga.service_order import creation_times, service_order
from coga.tasks import (
    BootstrapOverrideError,
    TaskLayoutError,
    TaskNotFoundError,
    TaskRef,
    filter_tasks_under,
    is_under,
    list_tasks,
    read_ticket,
    resolve_bootstrap,
    UnknownDirectoryError,
)
from coga.ticket import Ticket, TicketError, TicketNotFoundError
from coga.text import last_line
from coga.views import last_updated_map
from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text


# Queue-owned idle backstop for spawned REPLs; recurring owns its own.
QUEUE_LIVENESS_INTERVAL_SECONDS = 900.0


@dataclass
class QueueLimits:
    """One invocation, including dependency relaunches and explicit picks."""

    interval: float | None
    session: float | None
    budget: float | None
    remaining: dict[str, float] = field(default_factory=dict)

    def caps(self, slug: str) -> tuple[float | None, float | None]:
        hard, wrap = self.session, wrap_after(self.session) if self.session else None
        if self.budget is not None:
            left = self.remaining.setdefault(slug, self.budget)
            task_wrap = wrap_after(self.budget) - (self.budget - left)
            hard = min(left, hard) if hard is not None else left
            wrap = min(task_wrap, wrap) if wrap is not None else task_wrap
        return hard, wrap if os.name != "nt" else None

    def debit(self, slug: str, elapsed: float) -> None:
        if self.budget is not None:
            self.remaining[slug] -= elapsed


class MegalaunchError(Exception):
    """Megalaunch cannot run at all — e.g. no TTY for the interactive REPLs."""


MegalaunchOutcome = Literal[
    "completed",
    "canceled",
    "blocked",
    "skipped-human-gate",
    "skipped-unresolved-blocker",
    "skipped-unlaunchable",
    "skipped-exit-failure",
    "failed",
]


@dataclass(frozen=True)
class MegalaunchResult:
    slug: str
    outcome: MegalaunchOutcome
    detail: str
    agent: str | None = None
    launched: bool = False
    drained: bool = False
    # The step may have left this checkout unfit for the next ticket. A
    # launched failure implies it.
    needs_recovery: bool = False
    # The checkout cannot be reused: the run ends after this row, for this reason.
    stops_run: bool = False
    stop_reason: str | None = None
    pass_number: int = 1

    @property
    def provisional(self) -> bool:
        """A skip that a later pass or the drain may still turn into work."""
        return not self.launched and self.outcome.startswith("skipped-")


@dataclass(frozen=True)
class MegalaunchRun:
    started_at: datetime
    agent_override: str | None = None
    directory: str | None = None
    selection: tuple[str, ...] | None = None
    results: list[MegalaunchResult] = field(default_factory=list)
    # Whose tickets a non-default sweep covered: an `--owner` name, or
    # "every owner" for `--all-owners`. `None` for the default (operator's
    # own) sweep and for explicit selections.
    owner_scope: str | None = None
    passes: int = 1
    stop_reason: str = ""

    @property
    def counts(self) -> dict[str, int]:
        counts = {
            "launched": sum(1 for result in self.results if result.launched),
            "drained": sum(1 for result in self.results if result.drained),
            "completed": 0,
            "canceled": 0,
            "blocked": 0,
            "skipped-human-gate": 0,
            "skipped-unresolved-blocker": 0,
            "skipped-unlaunchable": 0,
            "skipped-exit-failure": 0,
            "failed": 0,
        }
        for result in self.results:
            counts[result.outcome] += 1
        return counts


@dataclass
class QueueRun:
    """What one invocation remembers across its passes. Never written to disk."""

    cfg: Config
    limits: QueueLimits
    agent_override: str | None
    max_steps_per_task: int
    owner_filter: str | None = None
    directory: str | None = None
    results: list[MegalaunchResult] = field(default_factory=list)
    # Failed slugs: no further sweep, drain or selection work this run.
    failed: set[str] = field(default_factory=set)
    # Prerequisites seen with a failed handoff, whether or not they have a row.
    unfinished: set[str] = field(default_factory=set)
    # Slugs that used their one drain launch.
    drained: set[str] = field(default_factory=set)
    # Every ref ever listed; a finished ticket may be deleted before its
    # dependent is reached.
    known: dict[str, TaskRef] = field(default_factory=dict)
    pass_number: int = 1
    launches_in_pass: int = 0
    stop_reason: str | None = None

    def list_tasks(self) -> list[TaskRef]:
        refs = _tasks_in_service_order(self.cfg)
        self.known.update((ref.id_slug, ref) for ref in refs)
        return refs

    def in_directory(self, refs: list[TaskRef]) -> list[TaskRef]:
        """`filter_tasks_under` once the directory was validated: a later pass
        may find it gone because its tickets finished and were retired."""
        if self.directory is None:
            return refs
        target = self.directory.strip("/")
        return [ref for ref in refs if is_under(ref.directory, target)]

    def record(self, result: MegalaunchResult) -> None:
        """Keep every launch and failure; keep only a slug's latest skip.

        A launched or failed slug drops later skips, except an exit failure:
        its ticket needs recovery, which the earlier row does not say.
        """
        result = replace(result, pass_number=self.pass_number)
        earlier = [row for row in self.results if row.slug == result.slug]
        if result.provisional:
            skips = [row for row in earlier if row.provisional]
            if len(skips) < len(earlier) and result.outcome != "skipped-exit-failure":
                self.results = [row for row in self.results if row not in skips]
                return
            if skips:
                self.results[self.results.index(skips[0])] = result
                return
        else:
            self.results = [row for row in self.results
                            if row.slug != result.slug or not row.provisional]
        self.results.append(result)
        self.launches_in_pass += result.launched
        if result.outcome == "failed":
            self.failed.add(result.slug)
        if result.stops_run:
            self.stop_reason = result.stop_reason

    def launch(self, ref: TaskRef, ticket: Ticket, *, explicit: bool = False) -> MegalaunchResult:
        return _launch_until_stop(
            self.cfg,
            ref,
            ticket,
            owner_filter=self.owner_filter,
            agent_override=self.agent_override,
            max_steps_per_task=self.max_steps_per_task,
            limits=self.limits,
            explicit=explicit,
        )


# Errors about the queue or its scratch area, not about the ticket in hand.
_QUEUE_ERRORS = (run_state.RunStateError, TaskLayoutError)
_READ_ERRORS = (TicketError, OSError, UnicodeError)


def _guard(ref: TaskRef, work: Callable[..., Any], *args: Any) -> Any:
    """`work(*args)`, with an unexpected error turned into the ticket's row."""
    try:
        return work(*args)
    except _QUEUE_ERRORS:
        raise
    except Exception as exc:  # noqa: BLE001 - one ticket must not end the night
        return _unexpected(ref, exc)


def _unexpected(ref: TaskRef, exc: Exception, **fields: bool) -> MegalaunchResult:
    traceback.print_exception(exc, file=sys.stderr)
    return _result(ref, "failed", f"{type(exc).__name__}: {exc}", **fields)


def run_megalaunch(
    cfg: Config | None = None,
    *,
    agent_override: str | None = None,
    directory: str | None = None,
    selection: list[str] | None = None,
    author_stubs: bool = False,
    owner: str | None = None,
    all_owners: bool = False,
    max_steps_per_task: int = 8,
) -> MegalaunchRun:
    """Attempt launchable `active` tasks sequentially, pass after pass, until a
    pass launches nothing. An explicit selection runs once.

    `directory` narrows the sweep to that `tasks/` sub-tree (nested tasks
    included), same semantics as `coga status <dir>` — an unknown directory
    raises `UnknownDirectoryError` rather than sweeping nothing silently.

    `agent_override` runs picked-stub authoring interviews and launches swept
    agent-held tickets with that configured agent type instead of the default
    authoring agent / each ticket's derived operator. It is ephemeral and applies
    only to authoring plus the first launched step, so `other-agent` rotation on
    later steps still lands on the ticket's configured peer. Unlike an explicit
    `coga launch --agent`, megalaunch keeps its independent human gate: steps the
    workflow hands to the owner still skip, override or not.

    `owner` / `all_owners` choose whose tickets the sweep covers (see
    `resolve_owner_filter`): the operator's own by default, `owner`'s
    instead, or every owner's. One target owner gates the queue scan, the
    exact launch reread, and both dependency-drain checks, so the reread can
    never reject what the scan queued. They are refused with `selection`,
    whose picks already are explicit.

    `selection` (exact `id_slug`s) switches to explicit mode: only the named
    tasks run, whatever their owner, and the run is staged so every human-in-the-loop
    step happens before the first launch — **prepare** (when `author_stubs`,
    each picked stub — no workflow or an empty `## Description` — runs the
    guided `coga ticket` authoring interview so it becomes launchable; the
    human can end the interview at once if it is already fine), then **check**
    (validate the prepared view without writing it), then **launch** (re-read
    each pick, preflight its current prepared view, and write the preparation
    only as its own launch starts). A picked `blocked` ticket resumes
    interactively (re-blocked if the session exits with the ask still open); a
    named task that still can't launch — done, or a stub with no workflow or
    description — is reported as `skipped-unlaunchable` instead of dropped. A selection slug matching no
    task raises `MegalaunchError`.

    `author_stubs` gates the prepare phase: the CLI sets it from a one-shot
    batch prompt when the confirmed selection contains stubs, so authoring is
    an opt-in the operator agreed to, never forced on every pick.

    The dependency drain belongs only to the default sweep. Explicit
    selections never expand into unpicked work.
    """
    cfg = cfg or load_config()
    if agent_override is not None:
        cfg.agent_type(agent_override)
    if selection is not None and (owner is not None or all_owners):
        raise MegalaunchError(
            "--owner and --all-owners shape the picker list or the sweep; an "
            "explicit selection already names its tasks."
        )
    owner_filter = resolve_owner_filter(cfg, owner=owner, all_owners=all_owners)
    if not interactive_stdio_has_tty():
        raise MegalaunchError(
            "megalaunch spawns interactive agent REPLs and requires a TTY "
            "(stdin and stdout must both be terminals). Run it from a real "
            "shell."
        )
    run_state.preflight_work_dir(cfg)
    # Start from a base branch, synced, and come back to it after every
    # ticket: the next ticket's `enter` branches from whatever is checked out.
    try:
        start_branch = capture_start_branch(cfg)
        if start_branch is not None:
            return_to_start_branch(cfg, start_branch)
    except StartBranchError as exc:
        log_checkout_failure(cfg, "system", "megalaunch", "refused to start", str(exc))
        raise MegalaunchError(str(exc)) from exc
    # Fail on a mistyped directory before the recovery below covers the run.
    filter_tasks_under([], directory, cfg)
    token = _START_BRANCH.set(start_branch)
    try:
        return _run_megalaunch_from(
            cfg,
            agent_override=agent_override,
            directory=directory, selection=selection, author_stubs=author_stubs,
            owner=owner, all_owners=all_owners, owner_filter=owner_filter,
            max_steps_per_task=max_steps_per_task,
        )
    except BaseException:
        # An interrupted session skips its own return; try once on the way out,
        # and never let that attempt replace the original error.
        if start_branch is not None:
            try:
                if (problem := _recovery_problem(cfg)) is not None:
                    raise StartBranchError(f"{problem}. The checkout was left in place")
                return_to_start_branch(cfg, start_branch)
            except Exception as exc:  # noqa: BLE001
                print(f"megalaunch: could not return to `{start_branch}`: {exc}",
                      file=sys.stderr)
                log_checkout_failure(
                    cfg, "system", "megalaunch",
                    f"interrupted; could not return to `{start_branch}`", str(exc),
                )
        raise
    finally:
        _START_BRANCH.reset(token)


def _run_megalaunch_from(
    cfg: Config,
    *,
    agent_override: str | None,
    directory: str | None,
    selection: list[str] | None,
    author_stubs: bool,
    owner: str | None,
    all_owners: bool,
    owner_filter: str | None,
    max_steps_per_task: int,
) -> MegalaunchRun:
    started_at = datetime.now(timezone.utc)
    limits = QueueLimits(
        resolve_liveness_interval(cfg, default=QUEUE_LIVENESS_INTERVAL_SECONDS),
        resolve_session_limit(cfg),
        resolve_task_budget(cfg, default=None if os.name == "nt" else 3600.0),
    )

    run = QueueRun(
        cfg, limits, agent_override, max_steps_per_task,
        owner_filter=owner_filter, directory=directory,
    )
    # Narrow the queue before any ticket is read, so out-of-scope work is
    # never counted.
    queue = filter_tasks_under(run.list_tasks(), directory, cfg)
    if selection is not None:
        wanted = set(selection)
        queue = [ref for ref in queue if ref.id_slug in wanted]
        missing = wanted - {ref.id_slug for ref in queue}
        if missing:
            listed = ", ".join(sorted(missing))
            raise MegalaunchError(f"Selected tasks not found: {listed}")
        _run_selection(run, queue, author_stubs=author_stubs)
        stop_reason = run.stop_reason or "selection finished"
    else:
        while True:
            run.launches_in_pass = 0
            _run_sweep(run, queue)
            if run.stop_reason is None:
                _drain_satisfied_blockers(run)
            if run.stop_reason is not None or not run.launches_in_pass:
                break
            run.pass_number += 1
            queue = run.in_directory(run.list_tasks())
        stop_reason = run.stop_reason or "no launchable work left"

    return MegalaunchRun(
        started_at=started_at,
        agent_override=agent_override,
        directory=directory,
        selection=tuple(selection) if selection is not None else None,
        results=run.results,
        owner_scope=(
            "every owner" if all_owners else owner
        ),
        passes=run.pass_number,
        stop_reason=stop_reason,
    )


def resolve_owner_filter(
    cfg: Config, *, owner: str | None = None, all_owners: bool = False
) -> str | None:
    """The one owner every sweep gate compares against; `None` = every owner.

    The default is the operator (`cfg.current_user`). `owner` retargets the
    filter to another accountable human's tickets — a free string, since there
    is no user registry, so an unknown name simply matches nothing.
    `all_owners` drops the filter (owner-less tickets included). The two are
    mutually exclusive. The filter reads the ticket's `owner:` only, never the
    current step's assignee.
    """
    if owner is not None and all_owners:
        raise MegalaunchError("--owner and --all-owners cannot be combined.")
    if all_owners:
        return None
    return owner if owner is not None else cfg.current_user


def _owner_in_scope(ticket: Ticket, owner_filter: str | None) -> bool:
    return owner_filter is None or ticket.owner == owner_filter


def _run_sweep(run: QueueRun, queue: list[TaskRef]) -> None:
    """One unattended sweep of the target owner's ready `active` work (the
    operator's own by default). Terminal tasks and unlaunchable stubs are
    skipped silently; blocked work is reported and waits for the drain.
    """
    for ref in queue:
        if ref.id_slug in run.failed:
            continue
        found = _guard(ref, _sweep_candidate, run, ref)
        if found is None:
            continue
        run.record(run.launch(ref, found) if isinstance(found, Ticket) else found)
        if run.stop_reason is not None:
            return


def _sweep_candidate(run: QueueRun, ref: TaskRef) -> Ticket | MegalaunchResult | None:
    """The ticket to launch, the row that explains why not, or None to skip it."""
    try:
        ticket = read_ticket(ref)
    except TicketNotFoundError:
        # The queue is a snapshot; a session launched earlier in this
        # sweep may legitimately reap a finished task (retire deletes the
        # source directory). A vanished ref is not a failure — skip it
        # (the sweep never named it, so nothing is owed back).
        return None
    except _READ_ERRORS as exc:
        return _result(ref, "failed", f"unreadable ticket: {exc}")

    # On a shared repo a sweep must not launch other people's tickets, so a
    # ticket outside the owner filter is skipped silently and never inflates
    # the summary counts. `ticket.owner` is `None` when the field is absent,
    # so any named filter excludes owner-less tickets.
    if not _owner_in_scope(ticket, run.owner_filter):
        return None
    if ticket.status not in {"active", "blocked"}:
        return None
    # A stub is not ready yet; the sweep never named it, so it owes no
    # result row. Only an explicit pick reports `skipped-unlaunchable`.
    if ticket.status == "active" and unlaunchable_reason(ticket) is not None:
        return None
    return _candidate_result(run.cfg, ref, ticket, explicit=False) or ticket


def _drain_satisfied_blockers(run: QueueRun) -> None:
    """Relaunch blocked work whose named task dependency has finished.

    Only tickets inside the run's owner filter drain. The drain answers
    nothing on anyone's behalf — it resolves only blockers whose named
    dependency is already done — so it follows the sweep's owner.

    The task tree is re-listed after every drain launch so work created
    meanwhile is visible. Each task may launch from the drain at most once per
    run, preventing a new blocker from relaunching it forever.
    """
    while True:
        for ref in run.in_directory(run.list_tasks()):
            if ref.id_slug in run.failed or ref.id_slug in run.drained:
                continue
            found = _guard(ref, _drain_candidate, run, ref)
            if found is None:
                continue
            if isinstance(found, MegalaunchResult):
                run.record(found)
                continue
            ticket, dependency = found
            result = _as_drained(run.launch(ref, ticket), dependency)
            run.record(result)
            if run.stop_reason is not None:
                return
            if result.launched:
                run.drained.add(ref.id_slug)
                break
        else:
            return


def _drain_candidate(
    run: QueueRun, ref: TaskRef,
) -> tuple[Ticket, str] | MegalaunchResult | None:
    """Release one blocked ticket whose named dependencies all finished.

    Returns the released ticket and its dependency, the row to report instead,
    or None when the ticket is not the drain's business.

    A partial resolution rewrites only the blackboard and keeps the task
    blocked. Once every remaining ask is satisfied, prospective launch
    preparation validates first, then one ticket write records the release to
    `active`, the preparation and the resolution together. A ticket that cannot
    be prepared keeps its remaining asks.
    """
    cfg = run.cfg

    def unresolved(ticket: Ticket, blockers: list[Blocker]) -> MegalaunchResult:
        return _result(
            ref, "skipped-unresolved-blocker",
            "; ".join(blocker.reason for blocker in blockers) or "status is blocked",
            _operator_name(cfg, ref, ticket),
        )

    try:
        ticket = read_ticket(ref)
    except TicketNotFoundError:
        return None
    except _READ_ERRORS as exc:
        return _result(ref, "failed", f"unreadable ticket: {exc}")
    if not _owner_in_scope(ticket, run.owner_filter) or ticket.status != "blocked":
        return None
    # The ticket's own last handoff failed: its asks and status stay as they
    # are until someone recovers it.
    if (failure := exit_failure(cfg, ref)) is not None:
        return _result(ref, "skipped-exit-failure", failure, _operator_name(cfg, ref, ticket))
    blockers = open_blockers(ref.ticket_path)
    resolutions = _finished_blocker_dependencies(run, blockers)
    if not resolutions:
        return unresolved(ticket, blockers)
    dependency = ", ".join(dict.fromkeys(resolutions.values()))

    # Re-read the ticket and its blockers as one revision. The earlier
    # read established that this task is worth considering; this
    # snapshot is what the release plus resolution write starts from.
    try:
        captured = ref.ticket_path.read_bytes()
        ticket = Ticket.parse(captured.decode("utf-8"))
        blocker_text = read_blackboard(ref.ticket_path, expected_bytes=captured)
    except FileNotFoundError:
        return _as_drained(
            _result(ref, "failed", "ticket disappeared before dependency release"),
            dependency,
        )
    except (OSError, UnicodeDecodeError, TicketError, TaskFileError) as exc:
        return _as_drained(
            _result(ref, "failed", f"unreadable ticket before dependency release: {exc}"),
            dependency,
        )
    if not _owner_in_scope(ticket, run.owner_filter) or ticket.status != "blocked":
        return _result(
            ref, "failed", "ticket changed before dependency release; retry",
            _operator_name(cfg, ref, ticket),
        )
    # Check the same revision as the asks before answering any of them.
    if (failure := exit_failure_from_blackboard(ref, blocker_text)) is not None:
        return _result(ref, "skipped-exit-failure", failure, _operator_name(cfg, ref, ticket))
    blockers = [b for b in parse_blockers_text(blocker_text) if not b.resolved]
    resolutions = _finished_blocker_dependencies(run, blockers)
    if not resolutions:
        return unresolved(ticket, blockers)

    dependency = ", ".join(dict.fromkeys(resolutions.values()))
    answers = {
        blocker: (
            "Coga megalaunch automatically resolved this blocker after "
            f"dependency {finished} finished."
        )
        for blocker, finished in resolutions.items()
    }
    if remaining := [blocker for blocker in blockers if blocker not in answers]:
        # A later launch may finish another dependency. Partial
        # progress does not consume the task's one drain launch.
        failed = _resolve_partial_dependency_blockers(
            cfg, ref, ticket, answers=answers, region=blocker_text, captured=captured,
        )
        return failed or unresolved(ticket, remaining)

    # Validate the prospective launch before writing anything.
    # `_release_for_launch` then writes the release to `active`, the
    # preparation and these answers in one ticket write; a refusal
    # leaves the blocked ticket and its actionable ask untouched.
    prepared = _prepare_for_launch(cfg, ref, ticket)
    if isinstance(prepared, MegalaunchResult):
        return _as_drained(prepared, dependency)
    failed = _release_for_launch(
        cfg,
        ref,
        ticket,
        log_message=(
            "unblocked (blocked → active) — coga megalaunch "
            f"resolved finished dependency {dependency}"
        ),
        prepared=prepared[0],
        blocker_resolution=("system", answers), captured=captured,
    )
    if failed is not None:
        return _as_drained(failed, dependency)

    try:
        # The combined write changed both frontmatter and blackboard.
        # Re-read before launch so the launch starts from the ticket
        # just written.
        ticket = read_ticket(ref)
    except TicketNotFoundError:
        return _as_drained(_result(ref, "completed", "task was removed"), dependency)
    except _READ_ERRORS as exc:
        return _as_drained(_result(ref, "failed", f"unreadable ticket: {exc}"), dependency)
    candidate = _candidate_result(cfg, ref, ticket, explicit=False)
    if candidate is not None:
        return _as_drained(candidate, dependency)
    return ticket, dependency


def _finished_blocker_dependencies(
    run: QueueRun, blockers: list[Blocker],
) -> dict[Blocker, str]:
    """Map each satisfied open blocker record to its exact finished task refs."""
    slugs = sorted(run.known, key=lambda slug: (-len(slug), slug))
    resolutions: dict[Blocker, str] = {}
    for blocker in blockers:
        if blocker.resolved or blocker.reason.startswith("session limit: resume with "):
            continue
        named = [slug for slug in slugs if _reason_names_task(blocker.reason, slug)]
        if named and all([_prerequisite_finished(run, slug) for slug in named]):
            resolutions[blocker] = ", ".join(named)
    return resolutions


def _prerequisite_finished(run: QueueRun, slug: str) -> bool:
    """Whether a named ticket is done and handed off, or was retired.

    Coga writes `done` before the exit script runs, so a failed exit means the
    work may still be on a local branch. A failure seen once counts for the
    whole run: deleting the ticket afterwards must not look like a retirement.
    """
    if slug in run.failed or slug in run.unfinished:
        return False
    ref = run.known[slug]
    if exit_failure(run.cfg, ref) is not None:
        run.unfinished.add(slug)
        return False
    try:
        return read_ticket(ref).status == "done"
    except TicketNotFoundError:
        return True
    except _READ_ERRORS:
        run.unfinished.add(slug)
        return False


def _reason_names_task(reason: str, slug: str) -> bool:
    """True when `reason` contains the complete path-qualified task ref."""
    task_ref_char = r"A-Za-z0-9_./-"
    return re.search(
        rf"(?<![{task_ref_char}]){re.escape(slug)}(?![{task_ref_char}])",
        reason,
    ) is not None


def _as_drained(result: MegalaunchResult, dependency: str) -> MegalaunchResult:
    return replace(
        result,
        detail=f"dependency {dependency} finished; {result.detail}",
        drained=True,
    )


def _run_selection(run: QueueRun, queue: list[TaskRef], *, author_stubs: bool) -> None:
    """The explicit picker path, staged so all human-in-the-loop prep lands
    before the first launch: **prepare** (author picked stubs, when the
    operator opted in), then **check** (validate every pick against the
    prepared view launch would give it), then **launch** (prepare and run
    each). Picks run whatever their owner: the owner flags only shaped the
    list the picker offered, never the confirmed set.

    Batching the phases means the operator answers every authoring interview
    and sees every unlaunchable pick up front, then the working launches
    proceed without further gating them on a not-yet-ready ticket further down
    the list. Writing the preparation is *not* batched: each pick's frozen
    workflow and seeded step are written inside its own launch, after the
    preflights that can still refuse it.
    """
    # Phase 1 — Prepare. When the operator opted in (the CLI's one-shot batch
    # prompt, asked only when the pick contains stubs), run the guided
    # `coga ticket` authoring interview on each picked stub (no workflow or an
    # empty `## Description`), bringing it to a launchable shape. The human
    # ends the interview immediately if the stub is already fine, and an
    # unreadable/vanished ref is left for phase 2 to report.
    if author_stubs:
        for ref in queue:
            if (failed := _guard(ref, _author_if_stub, run, ref)) is not None:
                # The interview may have touched the checkout.
                run.record(_settle(run.cfg, replace(failed, needs_recovery=True)))
                if run.stop_reason is not None:
                    return

    # Phase 2 — Check. Validate every pick against the prepared view launch
    # would give it, and report the ones that still can't launch. Nothing is
    # written: the preparation is written in phase 3, inside each ticket's own
    # launch. Only refs survive into the launch plan: every
    # lifecycle-dependent decision is re-derived from the fresh phase-3 read,
    # after any earlier picked ticket has finished running.
    launch_plan: list[TaskRef] = []
    for ref in queue:
        if ref.id_slug in run.failed:
            continue
        refused = _guard(ref, _check_pick, run, ref)
        if refused is not None:
            run.record(refused)
        else:
            launch_plan.append(ref)

    # Phase 3 — Launch. Prepare and run the plan one entry at a time. Each
    # fresh ticket is reclassified instead of carrying phase-2 decisions across
    # earlier agent sessions: a newly blocked pick must retain the
    # resume/re-block contract.
    for ref in launch_plan:
        found = _guard(ref, _picked_candidate, run, ref)
        run.record(
            run.launch(ref, found, explicit=True) if isinstance(found, Ticket) else found
        )
        if run.stop_reason is not None:
            # Later picks stay untouched: none is reread or prepared.
            return


def _author_if_stub(run: QueueRun, ref: TaskRef) -> None:
    try:
        ticket = read_ticket(ref)
    except _READ_ERRORS:
        return
    if _is_stub(ticket) and exit_failure(run.cfg, ref) is None:
        _author_stub(run.cfg, ref, ticket, agent_override=run.agent_override)


def _picked_candidate(run: QueueRun, ref: TaskRef) -> Ticket | MegalaunchResult:
    """A fresh read of the pick, or the row that explains why it cannot launch."""
    try:
        ticket = read_ticket(ref)
    except TicketNotFoundError:
        return _result(ref, "skipped-unlaunchable", "task no longer exists")
    except _READ_ERRORS as exc:
        return _result(ref, "failed", f"unreadable ticket: {exc}")
    if ticket.status in TERMINAL_STATUSES:
        return _result(
            ref, "skipped-unlaunchable", f"status is {ticket.status}",
            _operator_name(run.cfg, ref, ticket),
        )
    return _candidate_result(run.cfg, ref, ticket, explicit=True) or ticket


def _check_pick(run: QueueRun, ref: TaskRef) -> MegalaunchResult | None:
    """Phase 2 for one pick: the row to report, or None when it can launch."""
    ticket = _picked_candidate(run, ref)
    if isinstance(ticket, MegalaunchResult):
        return ticket
    # Prepare only — a blocked pick keeps its status and open asks for the
    # launch-time preamble. A refusal is reported with nothing written.
    prepared = _prepare_for_launch(run.cfg, ref, ticket)
    if isinstance(prepared, MegalaunchResult):
        return prepared
    # Preparation freezes the snapshot, seeds step 1, and selects a main
    # agent — all routing inputs. Classify that prospective state before
    # admitting the pick to the plan, with the same open asks.
    return _candidate_result(run.cfg, ref, prepared[0], explicit=True)


def invoke_ticket_authoring(cfg: Config, ref: TaskRef, *, agent_name: str) -> int:
    """Run the command ticket with attached streams and an exact picked slug."""
    env = os.environ.copy()
    clear_launch_env(env)
    env["COGA_AUTHORING_EXISTING_TARGET"] = "1"
    return run_foreground_child(
        [sys.executable, "-m", "coga.cli", "launch", "bootstrap/ticket", "--",
         ref.id_slug, "--agent", agent_name],
        cwd=cfg.repo_root, env=env, defer_interrupt=True,
    )


def _author_stub(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    agent_override: str | None = None,
) -> None:
    """Run the guided `coga ticket` authoring interview on a picked stub.

    Best-effort prep, not a launch: it reuses the same authoring session
    `coga ticket <slug>` runs, so the stub can be edited into a launchable
    shape before phase 2 checks it. Interview failures leave the stub for
    checking.
    """
    try:
        bootstrap_ref = resolve_bootstrap(cfg, "ticket")
    except BootstrapOverrideError as exc:
        typer.secho(
            f"{ref.id_slug}: skipping guided authoring: {exc}",
            fg=typer.colors.YELLOW,
            err=True,
        )
        return
    except TaskNotFoundError:
        return
    bootstrap_ticket = read_ticket(bootstrap_ref)
    # Interviewer selection is the same chain `coga ticket` uses, minus its
    # picker: this batched pass never prompts. It picks who runs the interview
    # and never persists onto the edited ticket. A bad agent from any term is
    # reported, then the stub is left as it is and the run continues.
    try:
        launch_agent = resolve_authoring_agent(
            cfg,
            source_ticket=ticket,
            bootstrap_ticket=bootstrap_ticket,
            agent_override=agent_override,
        )
    except ConfigError as exc:
        typer.secho(
            f"{ref.id_slug}: skipping guided authoring: {exc}",
            fg=typer.colors.YELLOW,
            err=True,
        )
        return
    invoke_ticket_authoring(cfg, ref, agent_name=launch_agent)
    # Ordinary interview failures leave the stub for the check phase.


def launchable_candidates(
    cfg: Config,
    *,
    directory: str | None = None,
    owner: str | None = None,
    all_owners: bool = False,
) -> list[tuple[TaskRef, Ticket]]:
    """The tasks the interactive picker offers, ordered like `coga status`.

    Listed as the default status view reads (last updated, newest first, tasks
    with no recorded activity last; ties keep drain order), so the picker and
    the triage view are one list. Display order only: the engine re-derives
    the launch queue from `coga.service_order` and treats the confirmed set as
    a filter, so a numbered pipeline (`1-`, `2-`, `3-`) still runs in number
    order however its rows were displayed.

    Every non-terminal task whose `owner:` is in the owner filter — the
    operator's (`cfg.current_user`) by default, `owner`'s instead, or every
    owner's (owner-less tickets included) with `all_owners`; see
    `resolve_owner_filter`. Within that owner, `done` and `canceled` are the
    only exclusions. The picker deliberately does *not* pre-filter for
    launchability: a human-assigned ticket, a stepless one, or an ask-less
    `blocked` ticket all show up, because hiding them silently would let the
    operator pick "everything" and quietly miss real work. Checking a row that
    can't actually launch is not an error — the staged run reports it
    (`skipped-human-gate` / `skipped-unlaunchable`) instead of dropping it.
    Stubs are offered as-is; the prepare phase authors them into shape.
    Unreadable tickets are the only silent skip (the picker offers choices; the
    run reports failures).
    """
    owner_filter = resolve_owner_filter(cfg, owner=owner, all_owners=all_owners)
    candidates: list[tuple[TaskRef, Ticket]] = []
    for ref in filter_tasks_under(_tasks_in_service_order(cfg), directory, cfg):
        try:
            ticket = read_ticket(ref)
        except _READ_ERRORS:
            continue
        if ticket.status in TERMINAL_STATUSES:
            continue
        if not _owner_in_scope(ticket, owner_filter):
            continue
        candidates.append((ref, ticket))
    # The same two-pass sort as `render_status`'s default: newest first, then
    # the no-timestamp bucket last. Both passes are stable, so ties keep the
    # drain order the list was built in.
    updated = last_updated_map(cfg, [ref for ref, _ in candidates])
    candidates.sort(
        key=lambda pair: updated.get(pair[0].id_slug) or datetime.min,
        reverse=True,
    )
    candidates.sort(key=lambda pair: pair[0].id_slug not in updated)
    return candidates


def _tasks_in_service_order(cfg: Config) -> list[TaskRef]:
    """All tasks in drain order — oldest first, numbered sub-trees in sequence.

    The key lives in `coga.service_order` so the sweep and `coga status
    --order-by created` read the same order. The picker displays status order
    instead, but a confirmed selection still launches in this drain order.
    """
    refs = list_tasks(cfg)
    created = {}
    for ref in refs:
        try:
            created.update(creation_times(cfg, [ref]))
        except (OSError, UnicodeError):
            # Sort unreadable tickets as undated. Only the in-scope reread
            # can decide whether to report a failure for this ticket.
            continue
    return service_order(refs, created)


def _candidate_result(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    explicit: bool = False,
    blockers: list[Blocker] | None = None,
) -> MegalaunchResult | None:
    # A frozen snapshot still declaring the removed `git:` launch mode would
    # run without the branch it expects; the migration rewrites it.
    from coga.workflow import REMOVED_GIT_FIELD_HINT

    # A failed exit can leave the next step pointing at the owner. Report
    # the unfinished handoff before classifying this as a normal gate. It
    # predates this launch, so it says nothing about the checkout.
    if (failure := exit_failure(cfg, ref)) is not None:
        return _result(
            ref, "skipped-exit-failure", failure, _operator_name(cfg, ref, ticket),
        )
    workflow = ticket.workflow
    if isinstance(workflow, dict) and workflow.get("git", "main") != "main":
        return _result(
            ref,
            "skipped-unlaunchable",
            f"workflow.git {workflow['git']!r}: {REMOVED_GIT_FIELD_HINT}",
            _operator_name(cfg, ref, ticket),
        )
    if ticket.status == "active" and (reason := unlaunchable_reason(ticket)):
        return _result(
            ref,
            "skipped-unlaunchable",
            f"{reason} — fill it in ticket.md or run `coga ticket {ref.id_slug}`",
            _operator_name(cfg, ref, ticket),
        )
    if blockers is None:
        blockers = open_blockers(ref.ticket_path)
    if ticket.status == "blocked":
        # The initial unattended pass does not resume a blocked ticket. Its
        # terminal dependency drain may later resolve and release one whose
        # blocker names a finished task. An explicit pick *is* a separate
        # human act: the launch resumes it and the composed prompt gains the
        # resolve-or-re-block preamble, so only an ask-less blocked ticket
        # (nothing to resolve) stays unlaunchable.
        if explicit:
            if not blockers:
                return _result(
                    ref,
                    "skipped-unlaunchable",
                    "blocked but has no open blocker asks to resolve",
                    _operator_name(cfg, ref, ticket),
                )
        else:
            detail = (
                "; ".join(blocker.reason for blocker in blockers)
                or "status is blocked"
            )
            return _result(
                ref,
                "skipped-unresolved-blocker",
                detail,
                _operator_name(cfg, ref, ticket),
            )
    elif blockers and ticket.status == "active" and not explicit:
        detail = "; ".join(blocker.reason for blocker in blockers)
        return _result(
            ref,
            "skipped-unresolved-blocker",
            detail,
            _operator_name(cfg, ref, ticket),
        )

    # A stepless ticket (or one whose workflow is still a bare ref) acquires
    # its first step during launch preparation. The check phase and the launch
    # chain apply these gates to that prepared view; an unprepared ticket has
    # no position to route from.
    if not ticket.step or isinstance(ticket.workflow, str):
        return None
    if ticket.current_step() is None:
        return _result(
            ref,
            "skipped-human-gate",
            "no current workflow step",
            _operator_name(cfg, ref, ticket),
        )

    # Megalaunch keeps its own human gate even under `--agent`: an ordinary
    # override selects the worker for agent-held steps, and never authorizes an
    # assist on a step the workflow hands to the owner.
    from coga.bump import OperatorResolutionError, resolve_operator

    try:
        operator = resolve_operator(
            cfg, ref, ticket, allow_prospective_default=True
        )
    except OperatorResolutionError as exc:
        return _result(ref, "failed", f"unresolvable operator: {exc}")
    if operator is None or operator.is_human:
        who = "no operator" if operator is None else operator.name
        return _result(
            ref,
            "skipped-human-gate",
            f"current step hands off to {who}",
            None if operator is None else operator.name,
        )
    return None


# --- the run's start branch -------------------------------------------------
#
# Branch workflows can leave the checkout on a ticket branch; the next ticket's
# `enter` would then base itself on it. The run records its start branch,
# refuses a ticket branch, and returns to it (synced) after every ticket.

_TICKET_BRANCH_PREFIX = "coga/"


class StartBranchError(Exception):
    """The checkout cannot start from, or return to, the start branch."""


def _git(top: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(top), *args], text=True, capture_output=True,
        encoding="utf-8",
    )
    if check and proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip()
        raise StartBranchError(f"`git {' '.join(args)}` failed: {message}")
    return proc


def _rel(top: Path, path: Path) -> str:
    return path.resolve().relative_to(top).as_posix()


def _paths_z(top: Path, *args: str) -> list[str]:
    return [path for path in _git(top, *args).stdout.split("\0") if path]


@dataclass(frozen=True)
class CheckoutChanges:
    """What the checkout holds that `HEAD` does not."""

    staged: list[str]
    tracked: list[str]
    untracked: list[str]
    code: list[str]  # tracked or untracked, outside Coga state


def _checkout_changes(cfg: Config, top: Path) -> CheckoutChanges:
    state_roots = [_rel(top, tasks_dir(cfg)), _rel(top, logs_dir(cfg))]
    tracked = _paths_z(top, "diff", "--name-only", "--no-renames", "-z", "HEAD")
    untracked = _paths_z(top, "ls-files", "--others", "--exclude-standard",
                         "--full-name", "-z")
    # Event logs are live state even when an adopter's `*.log` rule ignores them.
    untracked += [
        p for p in _paths_z(top, "ls-files", "--others", "--ignored", "--exclude-standard",
                            "--full-name", "-z", "--", *state_roots)
        if p.startswith(f"{state_roots[1]}/") or p.endswith(f"/{TICKET_LOG_NAME}")
    ]
    return CheckoutChanges(
        staged=_paths_z(top, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD"),
        tracked=tracked,
        untracked=untracked,
        code=[p for p in (*tracked, *untracked)
              if not any(p.startswith(f"{root}/") for root in state_roots)],
    )


def _recovery_problem(cfg: Config) -> str | None:
    """Why the checkout cannot be reused after a failure, or None when it can.

    Only looks; nothing is switched, restored or published. Commits stay on
    their ticket branch, so they are no obstacle. Conflicting Coga state is
    found by `return_to_start_branch`, before it changes anything.
    """
    top = find_checkout_root(cfg.repo_root)
    if top is None:
        return None
    top = top.resolve()
    try:
        if not _git(top, "branch", "--show-current").stdout.strip():
            return "HEAD is detached"
        changes = _checkout_changes(cfg, top)
    except StartBranchError as exc:
        return str(exc)
    if changes.staged:
        return f"staged changes: {', '.join(changes.staged)}"
    if changes.code:
        return f"uncommitted changes outside Coga state: {', '.join(changes.code)}"
    return None


def capture_start_branch(cfg: Config) -> str | None:
    """The branch this run returns to, or None outside a Git checkout.

    Refuses a detached HEAD. A run never starts on a `coga/*` ticket branch,
    which would base every new ticket on unrelated work: it switches to the
    base first (`_leave_ticket_branch`).
    """
    top = find_checkout_root(cfg.repo_root)
    if top is None:
        return None
    branch = _git(top, "branch", "--show-current").stdout.strip()
    if not branch:
        raise StartBranchError(
            "HEAD is detached. Switch to the base branch (usually `main`), "
            "then run megalaunch again."
        )
    if branch.startswith(_TICKET_BRANCH_PREFIX):
        return _leave_ticket_branch(cfg, top.resolve(), branch)
    return branch


def _leave_ticket_branch(cfg: Config, top: Path, branch: str) -> str:
    """Switch from a ticket branch to the base; return the base.

    A session on a ticket branch publishes its Coga state straight to the
    base, so the checkout still shows it as changed against the branch.
    Discard those changes only when the local base holds the same bytes.
    Refuse, naming the paths, anything else: code changes, staged changes,
    and Coga state the base lacks (`coga sync` publishes it).
    """
    try:
        base = _expected_base(base_remote(branch, top), top)
    except RecurringCheckoutError as exc:
        raise StartBranchError(str(exc)) from exc
    if _git(top, "rev-parse", "--verify", "--quiet", f"refs/heads/{base}",
            check=False).returncode != 0:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` and the base "
            f"`{base}` has no local branch. Switch to it, then run megalaunch again."
        )
    changes = _checkout_changes(cfg, top)
    tracked, untracked = changes.tracked, changes.untracked
    if changes.staged:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` with staged changes: "
            f"{', '.join(changes.staged)}. Commit or unstage them, then run megalaunch again."
        )
    if changes.code:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` with uncommitted "
            f"changes outside Coga state: {', '.join(changes.code)}. Commit or stash them, "
            f"switch to `{base}`, then run megalaunch again."
        )
    unpublished = [p for p in (*tracked, *untracked)
                   if _working_oid(top, p) != _tree_oid(top, base, p)]
    if unpublished:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` and `{base}` lacks "
            f"this Coga state: {', '.join(unpublished)}. Run `coga sync`, then "
            "run megalaunch again."
        )
    # The base holds every one of these files as they are, so dropping the
    # working copies before the switch loses nothing.
    if tracked:
        _git(top, "restore", "--source=HEAD", "--worktree", "--",
             *(f":(top,literal){rel}" for rel in tracked))
    for rel in untracked:
        (top / rel).unlink()
    _git(top, "switch", "--no-overwrite-ignore", base)
    print(f"megalaunch: switched from the ticket branch `{branch}` to `{base}`",
          file=sys.stderr)
    return base


def _working_oid(top: Path, rel: str) -> str | None:
    """The blob id of the working file, or None when it is absent."""
    if not os.path.lexists(top / rel):
        return None
    return _git(top, "hash-object", f"--path={rel}", "--", rel).stdout.strip()


def _tree_oid(top: Path, rev: str, rel: str) -> str | None:
    """The blob id of `rel` in `rev`, or None when it is absent."""
    listed = _git(top, "ls-tree", "-z", "--full-tree", rev, "--",
                  f":(top,literal){rel}").stdout.strip("\0")
    return listed.split()[2] if listed else None


def _session_publish(cfg: Config) -> Any:
    """The session publisher's module. Its candidate, snapshot and reconcile
    rules decide what may cross a branch switch, so a return never carries
    state that the publish would refuse."""
    directory = str(resolve_script_library(cfg.repo_root, "git/session-exit"))
    if directory not in sys.path:
        sys.path.append(directory)
    import session_publish

    return session_publish


def return_to_start_branch(cfg: Config, branch: str) -> str:
    """Switch back to `branch` and fast-forward it to its upstream.

    Returns a one-line note of what moved. Raises `StartBranchError` when the
    live Coga state conflicts with the destination, before anything changes,
    or when Git refuses the move, after the live state is restored.
    """
    top = find_checkout_root(cfg.repo_root)
    if top is None:
        return ""
    publisher = _session_publish(cfg)
    try:
        return _return_carrying_state(cfg, publisher, top.resolve(), branch)
    except (OSError, publisher.SessionPublishError,
            publisher.publish_base.PublishBaseError) as exc:
        raise StartBranchError(str(exc)) from exc


def _return_carrying_state(cfg: Config, publisher: Any, top: Path, branch: str) -> str:
    paths = publisher.StatePaths.for_root(top, cfg.repo_root)
    staged = _paths_z(top, "diff", "--cached", "--name-only", "--no-renames", "-z", "--",
                      f":(top,literal){paths.tasks_rel}", f":(top,literal){paths.logs_rel}")
    if staged:
        raise StartBranchError(
            "Unstage the ticket state before megalaunch returns to "
            f"`{branch}`: {', '.join(staged)}"
        )
    current = _git(top, "branch", "--show-current").stdout.strip()
    upstream = _sync_upstream(top, branch)
    if upstream:
        # The session publish never pushes commits, so a local commit on the
        # start branch strands it: the next ticket's state publishes from the
        # remote tip and the branch diverges.
        unpushed = _git(top, "log", "--format=%h %s",
                        f"{upstream}..refs/heads/{branch}").stdout.splitlines()
        if unpushed:
            raise StartBranchError(
                f"local `{branch}` has {len(unpushed)} commit(s) not on `{upstream}`, "
                "and Coga never pushes commits: "
                f"{'; '.join(unpushed)}. Push them or rebase them onto "
                f"`{upstream}`, then run megalaunch again."
            )

    live = publisher.state_candidates(paths)
    carry, merged = _plan_carry(
        publisher, paths, live, branch=branch,
        destination=upstream or f"refs/heads/{branch}", upstream=upstream,
    )

    notes = []
    before = _git(top, "rev-parse", f"refs/heads/{branch}").stdout.strip()
    with tempfile.TemporaryDirectory() as temporary:
        backup = Path(temporary)
        # A symlink attachment (dangling, or to a directory) is live state
        # too: back it up as a link, and never mistake it for a deletion.
        present = [rel for rel in dict.fromkeys((*live, *carry))
                   if (top / rel).is_symlink() or (top / rel).is_file()]
        absent = [rel for rel in live if not os.path.lexists(top / rel)]
        for rel in present:
            target = backup / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(top / rel, target, follow_symlinks=False)
        moved = False
        try:
            in_head = set(_paths_z(top, "ls-tree", "-r", "-z", "--full-tree", "--name-only",
                                   "HEAD", "--", paths.tasks_rel, paths.logs_rel))
            tracked = [rel for rel in live if rel in in_head]
            if tracked:
                _git(top, "restore", "--source=HEAD", "--worktree", "--",
                     *(f":(top,literal){rel}" for rel in tracked))
            for rel in live:
                if rel not in in_head:
                    (top / rel).unlink(missing_ok=True)
            # One checkout update, straight to the synced tip.
            if current != branch:
                if upstream:
                    _git(top, "fetch", "--quiet", ".", f"{upstream}:refs/heads/{branch}")
                _git(top, "switch", "--no-overwrite-ignore", branch)
                notes.append(f"returned to `{branch}` from `{current or 'detached HEAD'}`")
            elif upstream:
                _git(top, "merge", "--ff-only", "--no-autostash",
                     "--no-overwrite-ignore", "--quiet", upstream)
            moved = True
        finally:
            if moved:
                kept = [rel for rel, entry in carry.items()
                        if entry is not None and rel not in merged]
                gone = [rel for rel, entry in carry.items() if entry is None]
                _restore_live_state(top, backup, kept, gone)
                for rel, data in merged.items():
                    target = top / rel
                    target.write_bytes(data)
                    # The merge can combine a local mode change with new
                    # destination bytes. Git checked out the destination mode.
                    mode = target.stat().st_mode
                    executable = carry[rel][0] == "100755"
                    if os.name != "nt" and executable != bool(mode & 0o100):
                        target.chmod(mode | 0o111 if executable else mode & ~0o111)
            else:
                _restore_live_state(top, backup, [r for r in present if r in live], absent)
        if _git(top, "rev-parse", "HEAD").stdout.strip() != before:
            notes.append(f"fast-forwarded `{branch}` to `{upstream}`")
    return "; ".join(notes)


def _plan_carry(
    publisher: Any, paths: Any, live: list[str], *,
    branch: str, destination: str, upstream: str | None,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Which Coga state to put on `destination`: this checkout's own edits.

    An edit is a file whose bytes differ from the version it was derived from:
    live against its publish base (`HEAD` unless a step script recorded
    another), or committed on this branch since it left the destination.
    Everything else comes from the destination, so an old copy on a ticket
    branch never replaces newer state. A path both sides changed is merged by
    the publisher's rules or refused by name.

    Returns the entries to write (None deletes) and the bytes of merged files.
    """
    top = paths.top
    head = publisher._tree_entries(top, "HEAD", paths)
    tip = publisher._tree_entries(top, destination, paths)
    split = publisher._tree_entries(
        top, _git(top, "merge-base", "HEAD", destination).stdout.strip(), paths)
    committed = [rel for rel in {**head, **split} if head.get(rel) != split.get(rel)]
    edits = sorted({*live, *committed})
    # The return saves and restores individual files. Restoring a tracked
    # file over a directory can silently remove even ignored children.
    for rel in edits:
        path = top / rel
        if path.is_dir() and not path.is_symlink():
            raise StartBranchError(f"cannot restore a file over directory {rel}")
        if any((top / parent).is_symlink() or (top / parent).is_file()
               for parent in Path(rel).parents):
            raise StartBranchError(f"cannot restore {rel} through a file or symlink")
    recorded = publisher.publish_base.bases(top, edits, head)
    # Publish bases describe the branch sessions publish to. On another start
    # branch, a destination that did not move is still behind the live file.
    publishes_here = True
    if upstream is not None:
        try:
            publishes_here = branch == _expected_base(base_remote(branch, top), top)
        except RecurringCheckoutError:
            pass  # no resolvable base: nothing was ever published or recorded
    bases = dict(head)
    for rel in edits:
        bases[rel] = recorded[rel] if recorded[rel] != head.get(rel) else split.get(rel)
        if not publishes_here and tip.get(rel) in (head.get(rel), split.get(rel)):
            bases[rel] = tip.get(rel)

    work = {
        rel: entry for rel, entry in publisher.snapshot(paths, edits, head, bases).items()
        if entry != bases[rel] and entry != tip.get(rel)
    }
    decided = publisher.reconcile(paths, work, bases, tip, split)
    problems = [str(refusal) for refusal in decided.refused]
    carry = {rel: entry for rel, entry in decided.changes.items() if entry != tip.get(rel)}
    staying = [rel for rel in tip if carry.get(rel, tip[rel]) is not None]
    problems += [
        f"{rel} (displaces {other} on `{branch}`)"
        for rel, entry in carry.items() if entry is not None
        for other in staying
        if other.startswith(f"{rel}/") or rel.startswith(f"{other}/")
    ]
    if problems:
        raise StartBranchError(
            f"this checkout and `{branch}` both changed Coga state: {'; '.join(problems)}"
        )
    merged = {rel: publisher._blob(top, entry[1])
              for rel, entry in decided.merged.items() if rel in carry}
    return carry, merged


def _sync_upstream(top: Path, branch: str) -> str | None:
    """Fetch the branch's upstream (or `origin/<branch>`); return its ref."""
    remote = _git(top, "config", f"branch.{branch}.remote", check=False).stdout.strip()
    merge = _git(top, "config", f"branch.{branch}.merge", check=False).stdout.strip()
    if not remote or not merge:
        if "origin" not in _git(top, "remote").stdout.split():
            return None
        remote, merge = "origin", f"refs/heads/{branch}"
    if remote == ".":
        return merge
    name = merge.removeprefix("refs/heads/")
    _git(top, "fetch", "--quiet", remote, f"+{merge}:refs/remotes/{remote}/{name}")
    return f"refs/remotes/{remote}/{name}"


def _restore_live_state(
    top: Path, backup: Path, live: list[str], deleted: list[str],
) -> None:
    for rel in deleted:
        (top / rel).unlink(missing_ok=True)
    for rel in live:
        target = top / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        shutil.copy2(backup / rel, target, follow_symlinks=False)


# The branch this run started on; set by `run_megalaunch` in a Git checkout.
_START_BRANCH: ContextVar[str | None] = ContextVar("megalaunch_start_branch", default=None)


@dataclass
class ChainProgress:
    """What a chain did so far, for the row of an unexpected error."""

    launched: bool = False


def _launch_until_stop(cfg: Config, ref: TaskRef, ticket: Ticket, **kwargs) -> MegalaunchResult:
    """Run one child's step chain inside its own launch tmp scope, then
    return the checkout to the run's start branch so the next ticket never
    branches from this one's."""
    progress = ChainProgress()
    with run_state.launch_tmp_scope(cfg) as scope:
        try:
            result = _launch_chain(
                cfg, ref, ticket, tmp_scope=scope, progress=progress, **kwargs)
        except _QUEUE_ERRORS:
            raise
        except Exception as exc:  # noqa: BLE001 - one ticket must not end the night
            result = _unexpected(ref, exc, launched=progress.launched, needs_recovery=True)
    return _settle(cfg, result)


def _settle(cfg: Config, result: MegalaunchResult) -> MegalaunchResult:
    """Leave the checkout ready for the next ticket, or stop the run.

    After a failure the checkout is inspected first: uncommitted code, staged
    changes or a detached `HEAD` stop the run with everything left in place.
    """
    start = _START_BRANCH.get()
    if start is not None:
        recovering = result.needs_recovery or (result.launched and result.outcome == "failed")
        original = (result.detail if result.outcome == "failed"
                    else f"{result.outcome}: {result.detail}")
        if recovering and (problem := _recovery_problem(cfg)) is not None:
            reason = f"checkout needs recovery: {result.slug}"
            return replace(
                result, outcome="failed", detail=f"{original}; checkout needs recovery: {problem}",
                stops_run=True, stop_reason=reason,
            )
        try:
            note = return_to_start_branch(cfg, start)
        except StartBranchError as exc:
            log_checkout_failure(
                cfg, result.slug, "megalaunch", f"could not return to `{start}`", str(exc),
            )
            # The queue is abandoned, so the run must report a failure.
            reason = f"could not return to `{start}`"
            return replace(
                result, outcome="failed", detail=f"{original}; {reason}: {exc}",
                stops_run=True, stop_reason=reason,
            )
        if recovering and note.startswith("returned to "):
            result = replace(result, detail=f"{result.detail}; returned to `{start}`")
    return _publish_session(cfg, result)


def _publish_session(cfg: Config, result: MegalaunchResult) -> MegalaunchResult:
    """Publish the session's state after one queue item; a failure is noted
    on the item's row and never stops the queue (`coga sync` retries)."""
    from coga.session import NESTED_ENV, run_session_exit

    if os.environ.get(NESTED_ENV) == "1":
        return result
    code = run_session_exit(cfg)
    if code == 0:
        return result
    note = f"session publish failed (exit {code}), run `coga sync`"
    return replace(result, detail=f"{result.detail}; {note}" if result.detail else note)


def _launch_chain(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    agent_override: str | None,
    max_steps_per_task: int,
    limits: QueueLimits,
    explicit: bool = False,
    owner_filter: str | None,
    tmp_scope: run_state.TmpScope,
    progress: ChainProgress,
) -> MegalaunchResult:
    from coga.bump import OperatorResolutionError, resolve_operator

    launched = False
    for step_count in range(max_steps_per_task):
        try:
            ticket = read_ticket(ref)
        except _READ_ERRORS as exc:
            return _result(ref, "failed", f"unreadable ticket: {exc}", launched=launched)
        if ticket.status not in VALID_STATUSES:
            return _result(ref, "failed", f"invalid status {ticket.status!r}", launched=launched)
        if not explicit and not _owner_in_scope(ticket, owner_filter):
            return _result(
                ref, "skipped-human-gate", "ticket is outside the owner filter",
                launched=launched,
            )
        if ticket.status in TERMINAL_STATUSES or (
            not explicit and ticket.status not in {"active", "blocked"}
        ):
            return _result(
                ref, "skipped-unlaunchable", f"status is {ticket.status}",
                launched=launched,
            )
        if launched and (failure := exit_failure(cfg, ref)) is not None:
            return _result(ref, "failed", failure, launched=True, needs_recovery=True)
        candidate = _candidate_result(cfg, ref, ticket, explicit=explicit)
        if candidate is not None:
            return replace(candidate, launched=launched)

        # Route from the same prepared view used to admit the ticket. A
        # blocked pick keeps its status and open asks through preparation.
        prepared = _prepare_for_launch(cfg, ref, ticket)
        if isinstance(prepared, MegalaunchResult):
            return replace(prepared, launched=launched)
        ticket, changed = prepared
        try:
            operator = resolve_operator(cfg, ref, ticket)
            entry = script_entry_point(ref, ticket, cfg=cfg)
        except (OperatorResolutionError, OSError, ConfigError, ValueError) as exc:
            return _result(ref, "failed", str(exc), launched=launched)
        if operator is None or operator.is_human:
            who = "no operator" if operator is None else operator.name
            return _result(
                ref, "skipped-human-gate", f"current step hands off to {who}",
                None if operator is None else operator.name, launched=launched,
            )
        launch_agent = (agent_override or operator.name) if step_count == 0 else operator.name

        if entry is not None and ticket.status == "blocked":
            return _result(
                ref, "blocked", "answer with `coga unblock --answer` before running the script",
                launch_agent, launched=launched,
            )

        hard, wrap = limits.caps(ref.id_slug)
        if hard is not None and hard <= 0:
            return _result(
                ref, "failed", f"session limit exhausted, resume with coga launch {ref.id_slug}",
                launch_agent, launched=launched,
            )

        # Until the step hands off successfully, enter may have left this
        # checkout prepared for this ticket alone.
        try:
            entered = run_enter_before_step(cfg, ref, ticket.workflow, tmp_scope)
            if entered:
                # Enter may have switched to a ticket branch whose coga.toml
                # differs from the base: compose with that checkout's config.
                cfg = load_config(cfg.repo_root)
                ticket = read_ticket(ref)
                prepared = _prepare_for_launch(cfg, ref, ticket)
                if isinstance(prepared, MegalaunchResult):
                    return replace(prepared, launched=launched, needs_recovery=True)
                ticket, changed = prepared
        except (StepScriptError, TicketError, OSError, ConfigError,
                tomllib.TOMLDecodeError) as exc:
            return _result(ref, "failed", f"enter script: {exc}", launch_agent,
                           launched=launched, needs_recovery=True)
        if entered:
            # Recompute routing from the entered checkout's config and ticket.
            try:
                operator = resolve_operator(cfg, ref, ticket)
                entry = script_entry_point(ref, ticket, cfg=cfg)
            except (OperatorResolutionError, OSError, ConfigError, ValueError) as exc:
                return _result(ref, "failed", str(exc), launch_agent,
                               launched=launched, needs_recovery=True)
            if operator is None or operator.is_human:
                who = "no operator" if operator is None else operator.name
                return _result(ref, "completed", f"handed off to {who}",
                               launched=launched, needs_recovery=True)
            launch_agent = (agent_override or operator.name) if step_count == 0 else operator.name

        if entry is not None:
            before_step = ticket.step
            log_size = _log_size(ref)
            try:
                if changed:
                    _write_preparation(cfg, ref, ticket)
                    changed = False
                phase = run_script_phase(
                    cfg, ref, ticket, stateless=False, failure_important=True,
                    tmp_scope=tmp_scope,
                )
            except (OSError, ValueError, TicketError, TaskValidationError, ConfigError) as exc:
                # The phase rereads the ticket and config after the script, so
                # an error can mean a refusal before it or damage done by it.
                ran = isinstance(exc, TicketError) or _script_exited(ref, log_size)
                unreadable = ran and isinstance(exc, (TicketError, UnicodeDecodeError))
                detail = f"unreadable ticket: {exc}" if unreadable else str(exc)
                return _result(ref, "failed", detail, launch_agent,
                               launched=launched or ran, needs_recovery=entered or ran)
            launched = progress.launched = launched or phase.ran
            if phase.exit_code:
                # A script can propagate a failed bump even without an enter
                # hook. Its new exit failure takes precedence over the wrapper.
                if (failure := exit_failure(cfg, ref)) is not None:
                    return _result(ref, "failed", failure, launch_agent,
                                   launched=launched, needs_recovery=True)
                detail = f"script exited with code {phase.exit_code}"
                if phase.stderr_tail:
                    detail += f": {last_line(phase.stderr_tail)}"
                return _result(ref, "failed", detail,
                               launch_agent, launched=launched, needs_recovery=entered)
            if phase.ticket is None:
                return _result(ref, "completed", "task removed by script", launch_agent,
                               launched=launched, needs_recovery=entered)
            cfg = phase.cfg or cfg
            ticket = phase.ticket
            stop = _chain_stop_result(cfg, ref, ticket, entered=entered)
            if stop is not None:
                return stop
            if ticket.step != before_step:
                continue

        try:
            prepared_agent = prepare_agent_launch(
                cfg, ref, ticket, launch_agent, launch_context="megalaunch",
                env_transform=lambda env: build_supervised_step_env(
                    env, task_path=ref.path, step=ticket.step, agent=launch_agent,
                ),
            )
            if changed:
                _write_preparation(cfg, ref, ticket)
            elif ticket.status == "active":
                assert_task_valid(cfg, ref, action="launch", ticket_override=ticket)
            before = (ticket.status, ticket.step)
            prior_asks = open_blockers(ref.ticket_path) if ticket.status == "blocked" else []
        except (AgentPreparationError, OSError, TaskValidationError) as exc:
            return _result(ref, "failed", str(exc), launch_agent,
                           launched=launched, needs_recovery=entered)

        # Once control passes to the session even an OS error can follow
        # work in the checkout. Let the chain guard require recovery.
        session = spawn_agent_session(
            cfg, ref, ticket, prepared_agent.agent,
            env=run_state.apply_tmp_env(prepared_agent.env, tmp_scope),
            actor="megalaunch",
            log_message=f"launched by megalaunch (agent: {launch_agent})",
            name=ticket.title, liveness_interval=limits.interval, session_limit=hard,
            wrap_delay=wrap,
            launch_context="megalaunch", composed_prompt=prepared_agent.prompt,
        )
        launched = progress.launched = True
        limits.debit(ref.id_slug, session.elapsed_seconds)
        if getattr(session, "exec_failed", False):
            return _result(
                ref, "failed",
                f"agent could not start (exited with code {session.exit_code})",
                launch_agent, launched=True,
            )
        if not ref.ticket_path.exists():
            return _result(ref, "completed", "task removed by agent", launch_agent,
                           launched=True, needs_recovery=entered)
        try:
            after = read_ticket(ref)
        except _READ_ERRORS as exc:
            return _result(ref, "failed", f"unreadable ticket: {exc}", launch_agent,
                           launched=True)
        warning = unsignalled_advance_warning(
            ref.id_slug,
            before,
            (after.status, after.step),
            done_signalled=session.done_signalled,
        )
        if warning:
            typer.secho(warning, fg=typer.colors.YELLOW, err=True)
        # A failed handoff explains the row better than how the agent ended.
        if (failure := exit_failure(cfg, ref)) is not None:
            return _result(ref, "failed", failure, _operator_name(cfg, ref, after),
                           launched=True)
        stop = _chain_stop_result(cfg, ref, after, entered=entered)
        if stop is not None and stop.outcome == "blocked" and (
            before[0] != "blocked"
            or open_blockers(ref.ticket_path) != prior_asks
        ):
            return stop
        if session.termination_kind == "timeout":
            timeout_reason = getattr(session, "termination_reason", None)
            detail = (
                timeout_reason
                if timeout_reason
                else "agent hit a liveness limit without signalling done"
            )
            return _result(
                ref,
                "failed",
                detail,
                _operator_name(cfg, ref, after),
                launched=True,
            )
        if session.exit_code != 0:
            return _result(
                ref,
                "failed",
                f"agent exited with code {session.exit_code}",
                _operator_name(cfg, ref, after),
                launched=True,
            )
        if stop is not None:
            return stop
        if (after.status, after.step) == before:
            return _result(
                ref,
                "failed",
                "agent exited without changing task state",
                _operator_name(cfg, ref, after),
                launched=True,
            )
    return _result(
        ref, "failed", f"exceeded {max_steps_per_task} unattended steps",
        _operator_name(cfg, ref, ticket), launched=launched,
    )


def _log_size(ref: TaskRef) -> int:
    path = ref.path / TICKET_LOG_NAME
    return path.stat().st_size if path.is_file() else 0


def _script_exited(ref: TaskRef, since: int) -> bool:
    """Whether the ticket's log gained a script exit line after byte `since`."""
    path = ref.path / TICKET_LOG_NAME
    return path.is_file() and b"script exited with code" in path.read_bytes()[since:]


def _preparation_refusal(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    exc: Exception,
) -> MegalaunchResult:
    """Map a refused launch preparation to the loud result the run reports."""
    if isinstance(exc, (WorkflowMissing, DescriptionMissing)):
        reason = (
            "it has no workflow" if isinstance(exc, WorkflowMissing)
            else "its `## Description` is empty"
        )
        return _result(
            ref,
            "skipped-unlaunchable",
            f"{reason} — fill it in ticket.md or run `coga ticket {ref.id_slug}`",
            _operator_name(cfg, ref, ticket),
        )
    if isinstance(exc, WorkflowError):
        return _result(
            ref,
            "skipped-unlaunchable",
            f"`workflow:` could not be prepared — {exc}",
            _operator_name(cfg, ref, ticket),
        )
    if isinstance(exc, RequiredExtensionMissing):
        names = ", ".join(repr(f) for f in exc.fields)
        return _result(
            ref,
            "skipped-unlaunchable",
            f"required extension field(s) empty: {names}",
            _operator_name(cfg, ref, ticket),
        )
    if isinstance(exc, MainAgentUnavailable):
        return _result(
            ref,
            "skipped-unlaunchable",
            f"main agent unavailable: {exc}",
            _operator_name(cfg, ref, ticket),
        )
    if isinstance(exc, TicketTerminal):
        return _result(
            ref,
            "skipped-unlaunchable",
            f"status is {ticket.status}",
            _operator_name(cfg, ref, ticket),
        )
    return _result(ref, "failed", str(exc), _operator_name(cfg, ref, ticket))


def _prepare_for_launch(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
) -> tuple[Ticket, bool] | MegalaunchResult:
    """The prepared view a pick *would* get, without writing it.

    `coga.readiness.prepare_launch` on a throwaway copy, so every refusal it
    can raise — and every preflight run against the view it returns — happens
    before anything durable exists. Returns the prospective ticket and whether
    preparation changed it, or the refusal result to report instead. Status is
    never changed: a blocked pick stays blocked.

    Callers must re-run this after any re-read of the ticket rather than
    carrying the prepared view across one: it is an uncommitted mutation, and a
    fresh `read_ticket` discards it.
    """
    try:
        return prepared_copy(cfg, ref, ticket)
    except LAUNCH_PREP_ERRORS as exc:
        return _preparation_refusal(cfg, ref, ticket, exc)


def _write_preparation(cfg: Config, ref: TaskRef, ticket: Ticket) -> None:
    """Persist a launch preparation (frozen workflow, step, agent) and log it."""
    assert_task_valid(cfg, ref, action="launch", ticket_override=ticket)
    ticket.write(ref.ticket_path)
    append_log(
        cfg, ref.id_slug, "megalaunch",
        f"{preparation_log_message(ticket)} via coga megalaunch",
    )


def _resolve_partial_dependency_blockers(
    cfg: Config, ref: TaskRef, ticket: Ticket, *, answers: dict[Blocker, str],
    region: str, captured: bytes,
) -> MegalaunchResult | None:
    try:
        replace_blackboard(
            ref.ticket_path, resolve_blockers_text(region, "system", answers),
            expected_bytes=captured,
        )
        append_log(cfg, ref.id_slug, "megalaunch", "resolved finished dependency blockers (still blocked)")
    except (OSError, TaskFileError) as exc:
        return _result(ref, "failed", exit_failure(cfg, ref) or str(exc), _operator_name(cfg, ref, ticket))
    return None


def _chain_stop_result(
    cfg: Config, ref: TaskRef, after: Ticket, *, entered: bool = False,
) -> MegalaunchResult | None:
    """Terminal chain state after an agent step, or None to keep chaining."""
    failure = exit_failure(cfg, ref)
    if failure is not None:
        return _result(
            ref, "failed", failure, _operator_name(cfg, ref, after), launched=True,
        )
    if after.status == "blocked":
        blockers = open_blockers(ref.ticket_path)
        detail = "; ".join(blocker.reason for blocker in blockers) or "blocked"
        return _result(
            ref, "blocked", detail, _operator_name(cfg, ref, after), launched=True,
        )
    if after.status == "canceled":
        return _result(
            ref,
            "canceled",
            "task canceled",
            _operator_name(cfg, ref, after),
            launched=True,
        )
    if after.status in TERMINAL_STATUSES:
        return _result(
            ref,
            "completed",
            f"task {after.status}",
            _operator_name(cfg, ref, after),
            launched=True,
        )
    if after.status != "active":
        return _result(
            ref,
            "completed",
            f"status is {after.status}",
            _operator_name(cfg, ref, after),
            launched=True,
            needs_recovery=entered,
        )
    from coga.bump import OperatorResolutionError, resolve_operator

    try:
        operator = resolve_operator(cfg, ref, after)
    except OperatorResolutionError as exc:
        return _result(ref, "failed", str(exc), launched=True)
    if operator is None or operator.is_human:
        who = "no operator" if operator is None else operator.name
        return _result(
            ref,
            "completed",
            f"handed off to {who}",
            None if operator is None else operator.name,
            launched=True,
        )
    return None


def _operator_name(cfg: Config, ref: TaskRef, ticket: Ticket) -> str | None:
    """The derived operator's nickname for a report row, or None if unknown.

    Report rows are a record of what the sweep decided, so a ticket whose
    routing cannot resolve must still produce a row. Eligibility decisions call
    `resolve_operator` directly and refuse loudly instead.
    """
    from coga.bump import OperatorResolutionError, resolve_operator

    try:
        operator = resolve_operator(
            cfg, ref, ticket, allow_prospective_default=True
        )
    except OperatorResolutionError:
        return None
    return operator.name if operator is not None else None


def _result(
    ref: TaskRef,
    outcome: MegalaunchOutcome,
    detail: str,
    agent: str | None = None,
    *,
    launched: bool = False,
    needs_recovery: bool = False,
) -> MegalaunchResult:
    return MegalaunchResult(
        slug=ref.id_slug,
        outcome=outcome,
        detail=detail,
        agent=agent,
        launched=launched,
        needs_recovery=needs_recovery,
    )


def render_run_summary(run: MegalaunchRun) -> str:
    """Render a compact markdown summary for CLI output or blackboards."""
    counts = run.counts
    lines = [
        f"Run: {run.started_at.isoformat()}",
    ]
    if run.agent_override is not None:
        lines.extend(["", f"Agent override: {run.agent_override}"])
    if run.directory is not None:
        lines.extend(["", f"Directory: {run.directory}"])
    if run.selection is not None:
        lines.extend(["", f"Selection: {', '.join(run.selection) or 'none'}"])
    if run.owner_scope is not None:
        lines.extend(["", f"Owner: {run.owner_scope}"])
    lines.extend(["", f"Passes: {run.passes}", f"Stopped: {run.stop_reason}"])
    lines.extend(["", "Counts:"])
    for key in (
        "launched",
        "drained",
        "completed",
        "canceled",
        "blocked",
        "skipped-human-gate",
        "skipped-unresolved-blocker",
        "skipped-unlaunchable",
        "skipped-exit-failure",
        "failed",
    ):
        lines.append(f"- {key}: {counts[key]}")
    lines.extend(["", "Outcomes:"])
    if not run.results:
        lines.append("- none")
    for result in run.results:
        suffix = f" (pass {result.pass_number})" if run.passes > 1 else ""
        lines.append(f"- {result.slug}: {result.outcome} - {result.detail}{suffix}")
    return "\n".join(lines) + "\n"


def trim_megalaunch_blackboard_text(text: str, summary: str) -> str:
    """Replace all old megalaunch run sections with the latest summary."""
    heading = "## Megalaunch Run Summary"
    lines = text.splitlines()
    kept: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i].strip() == heading:
            i += 1
            while i < len(lines) and not lines[i].startswith("## "):
                i += 1
            continue
        kept.append(lines[i])
        i += 1
    base = "\n".join(kept).rstrip()
    return f"{base}\n\n{heading}\n\n{summary.rstrip()}\n"


def write_run_summary(
    cfg: Config,
    blackboard_path: Path,
    run: MegalaunchRun,
) -> None:
    """Write the latest run summary while trimming old megalaunch noise."""
    update_blackboard(
        blackboard_path,
        lambda region: trim_megalaunch_blackboard_text(
            region,
            render_run_summary(run),
        ),
    )


__all__ = [
    "MegalaunchError",
    "MegalaunchResult",
    "MegalaunchRun",
    "launchable_candidates",
    "render_run_summary",
    "run_megalaunch",
    "trim_megalaunch_blackboard_text",
    "write_run_summary",
]


def _release_for_launch(
    cfg: Config, ref: TaskRef, ticket: Ticket, *,
    log_message: str, prepared: Ticket,
    blocker_resolution: tuple[str, dict[Blocker, str]], captured: bytes,
) -> MegalaunchResult | None:
    """Release a blocked ticket whose dependency finished: set `active`, write
    its launch preparation and the resolved asks in one ticket write."""
    actor, answers = blocker_resolution
    try:
        prepared.frontmatter["status"] = "active"
        _, region = split_body(prepared.body)
        prepared.body = with_blackboard(prepared.body, resolve_blockers_text(region or "", actor, answers))
        assert_task_valid(cfg, ref, action="release dependency", ticket_override=prepared)
        if ref.ticket_path.read_bytes() != captured:
            reason = exit_failure(cfg, ref) or "ticket changed before dependency release; retry"
            return _result(ref, "failed", reason, _operator_name(cfg, ref, ticket))
        prepared.write(ref.ticket_path)
        append_log(cfg, ref.id_slug, actor, log_message)
    except (OSError, TaskFileError, TaskValidationError) as exc:
        return _preparation_refusal(cfg, ref, ticket, exc)
    return None


def megalaunch(
    directory: str | None = typer.Argument(
        None,
        metavar="[DIR]",
        help=(
            "Only sweep (or pick from) tasks under `tasks/<DIR>/` (a "
            "directory path, nested ones included, e.g. `marketing` or "
            "`marketing/social`), same as `coga status <DIR>`. Omit to "
            "cover every task."
        ),
    ),
    pick: bool = typer.Option(
        False,
        "--pick",
        help=(
            "Choose interactively: an arrow-key list of your non-terminal "
            "tasks (any status except done/canceled; see --owner and "
            "--all-owners), "
            "nothing pre-checked; the confirmed set is prepared (a batch "
            "prompt offers to run the authoring interview on picked stubs "
            "with no workflow or description), checked, then launched — each "
            "pick's workflow is frozen as its own launch starts. The selection is not saved; for a repeatable batch, "
            "put the tasks in one directory and run `coga megalaunch <DIR>`."
            " Selection filters the service-ordered queue; the order tasks "
            "are picked does not set their run order."
        ),
    ),
    owner: str | None = typer.Option(
        None,
        "--owner",
        metavar="NAME",
        help=(
            "Cover NAME's tickets (their `owner:` field) instead of yours, on "
            "both --pick and the sweep. The sweep applies the same "
            "launchability gates and dependency drain it applies to yours."
        ),
    ),
    all_owners: bool = typer.Option(
        False,
        "--all-owners",
        help=(
            "Cover every owner's tickets, owner-less ones included, on both "
            "--pick and the sweep. Cannot be combined with --owner."
        ),
    ),
    agent: str | None = typer.Option(
        None,
        "--agent",
        help=(
            "Use this configured agent type for picked-stub authoring and "
            "the first launched step (ephemeral; human-assigned working "
            "steps still skip, unlike an explicit `coga launch --agent` "
            "assist)."
        ),
    ),
) -> None:
    """Drain launchable tasks sequentially until none is left.

    A bare or directory run repeats its sweep and dependency drain until a
    pass launches nothing, then prints one summary. A failed ticket is
    reported once and not retried in the same run. --pick runs its selection
    once.

    Tasks drain oldest-first by `created:`. Naming tasks
    in a sub-directory with numeric prefixes such as `1-`, `2-`, `3-`
    sequences that directory as one contiguous block in number order; this is
    a naming convention, not a flag.
    """
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)
    try:
        cfg = load_config()
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        sys.exit(2)
    if agent is not None:
        try:
            cfg.agent_type(agent)
        except ConfigError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            sys.exit(2)

    try:
        selection = _resolve_selection(
            cfg,
            directory,
            pick=pick,
            owner=owner,
            all_owners=all_owners,
        )
    except (MegalaunchError, UnknownDirectoryError, ConfigError, run_state.RunStateError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        sys.exit(2)
    if selection is not None and not selection:
        # Keep an empty selection a no-op, including in a Git checkout.
        typer.echo(render_run_summary(MegalaunchRun(
            started_at=datetime.now(timezone.utc), directory=directory,
            selection=(), agent_override=agent, stop_reason="selection finished",
        )))
        return

    # A picked selection that includes stubs gets one batch question: run the
    # guided authoring interview on them first, or launch what's ready and let
    # the stubs report themselves. Only asked when there's a stub to author,
    # so a pick of ready work is never interrupted.
    author_stubs = _confirm_author_stubs(cfg, selection) if selection else False

    try:
        run = run_megalaunch(
            cfg,
            agent_override=agent,
            directory=directory,
            selection=selection,
            author_stubs=author_stubs,
            # A pick already applied the owner filter to the list it offered;
            # the confirmed selection runs as the human checked it.
            owner=owner if selection is None else None,
            all_owners=all_owners if selection is None else False,
        )
    except (MegalaunchError, UnknownDirectoryError, ConfigError, run_state.RunStateError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        sys.exit(2)
    # Local outcome to stdout before the notification post, so a Slack crash
    # still leaves the run summary visible (coga/sync convention).
    if owner is not None and selection is None and not run.results:
        # Owners are free strings with no registry to validate against, so an
        # unmatched name is an empty sweep, said plainly rather than an error.
        typer.echo(f"No launchable tasks owned by {owner}.")
    typer.echo(render_run_summary(run))
    message = _drain_post_text(run)
    if message is not None:
        notification.post(cfg, message)
    if run.counts["failed"]:
        sys.exit(1)


def _confirm_author_stubs(cfg: Config, selection: list[str]) -> bool:
    """Ask once whether to author the picked stubs, or `False` if none.

    A picked stub — a live ticket with no workflow or an empty
    `## Description` — cannot launch yet: authoring it (the guided
    `coga ticket` interview) is what makes it launchable. Forcing an
    interview on every pick is heavy, so this is a single opt-in prompt raised
    only when the confirmed selection actually contains a stub — a pick of
    ready work is never interrupted.
    """
    wanted = set(selection)
    stubs: list[str] = []
    for ref in list_tasks(cfg):
        if ref.id_slug not in wanted:
            continue
        try:
            if _is_stub(read_ticket(ref)):
                stubs.append(ref.id_slug)
        except _READ_ERRORS:
            continue
    if not stubs:
        return False
    noun = "ticket" if len(stubs) == 1 else "tickets"
    return typer.confirm(
        f"{len(stubs)} picked {noun} not ready to launch "
        f"({', '.join(sorted(stubs))}: no workflow or no description) — run "
        "the guided authoring interview on them before launching?",
        default=True,
    )


def _is_stub(ticket: Ticket) -> bool:
    """A live ticket launch would refuse for a missing workflow or description."""
    return (
        ticket.status not in TERMINAL_STATUSES
        and unlaunchable_reason(ticket) is not None
    )


def _resolve_selection(
    cfg: Config,
    directory: str | None,
    *,
    pick: bool,
    owner: str | None = None,
    all_owners: bool = False,
) -> list[str] | None:
    """Turn the flags into the engine's `selection`.

    `None` means the non-explicit sweep; an empty list means the human
    confirmed nothing (caller reports and exits cleanly).
    """
    if owner is not None and all_owners:
        raise MegalaunchError("--owner and --all-owners cannot be combined.")
    if not pick:
        # Default: the non-interactive sweep of launchable active tasks.
        return None

    # --pick: the interactive arrow-key picker over an explicit list.
    if not interactive_stdio_has_tty():
        raise MegalaunchError(
            "The megalaunch picker is interactive and requires a TTY. "
            "Drop --pick for the non-interactive sweep."
        )
    candidates = launchable_candidates(
        cfg, directory=directory, owner=owner, all_owners=all_owners
    )
    if not candidates:
        if all_owners:
            typer.echo("No tasks to pick (only done/canceled tasks exist).")
        else:
            typer.echo(
                f"No tasks to pick: no non-terminal tasks owned by "
                f"{owner if owner is not None else cfg.current_user}"
                " (--all-owners lists every owner's)."
            )
        return []
    selection = _pick_selection(candidates)
    if selection:
        run_state.preflight_work_dir(cfg)
        typer.echo(f"Picked: {', '.join(selection)}")
    else:
        typer.echo("Nothing selected — nothing launched.")
    return selection


def _decode_key(data: bytes) -> str:
    """Map a raw keypress byte sequence to a picker action ('' = ignore)."""
    if data in (b"\x1b[A", b"\x1bOA", b"k"):
        return "up"
    if data in (b"\x1b[B", b"\x1bOB", b"j"):
        return "down"
    if data == b" ":
        return "space"
    if data in (b"\r", b"\n"):
        return "enter"
    if data in (b"q", b"\x1b", b"\x03"):  # q, bare Esc, Ctrl-C
        return "quit"
    if data == b"a":
        return "all"
    if data == b"n":
        return "none"
    return ""


def _read_key(resize_fd: int) -> str:
    """Read one keypress from the terminal in raw mode, decoded to an action.

    `resize_fd` is the read end of the picker's SIGWINCH self-pipe (see
    `_pick_selection`); a byte there wins over a keypress and comes back as
    the synthetic "resize" action. Returning — rather than redrawing here —
    matters: the `finally` restores cooked mode first, so the caller never
    renders while raw mode (no OPOST) would staircase the output.
    """
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        # TCSADRAIN, not setraw's default TCSAFLUSH: a keypress that lands
        # between reads (e.g. racing a resize redraw) must survive re-entry,
        # not be flushed with the queue.
        tty.setraw(fd, termios.TCSADRAIN)
        ready = select.select([fd, resize_fd], [], [])[0]
        if resize_fd in ready:
            # Drain so a flurry of resizes coalesces into one redraw.
            os.read(resize_fd, 1024)
            return "resize"
        data = os.read(fd, 1)
        if data == b"\x1b":
            # Arrow keys arrive as ESC [ A / ESC O A; a bare Esc sends nothing
            # more, so a short poll distinguishes the two.
            while len(data) < 3 and select.select([fd], [], [], 0.02)[0]:
                data += os.read(fd, 1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return _decode_key(data)


# Windows console extended keys arrive from `getwch` as a "\xe0" (or
# "\x00") prefix and a scan character; map them to the POSIX byte forms so
# `_decode_key` stays the one decoder.
_WINDOWS_EXTENDED_KEYS = {"H": b"\x1b[A", "P": b"\x1b[B"}
_WINDOWS_KEY_POLL = 0.05


def _windows_console() -> bool:
    return os.name == "nt"


class _PosixKeys:
    """Raw-mode key reads plus the SIGWINCH self-pipe (see `_read_key`)."""

    def __enter__(self) -> _PosixKeys:
        # SIGWINCH self-pipe: `_read_key` blocks in os.read/select, and PEP
        # 475 retries reads around signals, so a flag set by a handler would
        # never be seen while the read stays blocked. The wakeup fd turns the
        # signal into a readable byte `_read_key` can select on. The no-op
        # handler is required — SIGWINCH is ignored by default, and only
        # signals with a Python-level handler reach the wakeup fd. Installed
        # for the whole picker so a resize landing between keypresses (cooked
        # mode) is buffered, not lost.
        self._resize_read, self._resize_write = os.pipe()
        os.set_blocking(self._resize_write, False)
        self._previous_wakeup = signal.set_wakeup_fd(self._resize_write)
        self._previous_handler = signal.signal(
            signal.SIGWINCH, lambda signum, frame: None
        )
        return self

    def __exit__(self, *exc: object) -> None:
        signal.signal(signal.SIGWINCH, self._previous_handler)
        signal.set_wakeup_fd(self._previous_wakeup)
        os.close(self._resize_read)
        os.close(self._resize_write)

    def read(self) -> str:
        return _read_key(self._resize_read)

    def cancelled(self) -> bool:
        # Raw mode turns Ctrl+C into the "\x03" key on POSIX.
        return False


class _WindowsKeys:
    """`msvcrt` polling for the Windows console, with a whole-picker quit flag.

    With processed console input, Ctrl+C can arrive as a SIGINT between reads
    (during the poll sleep or a redraw) rather than as the "\x03" key. The
    handler only sets a flag; the picker treats it exactly like `q`, and it
    wins over a queued Enter. There is no SIGWINCH, so a changed terminal size
    is polled and returned as "resize".
    """

    def __enter__(self) -> _WindowsKeys:
        from coga.repl_supervisor_nt import ConsoleModes

        self._quit = False
        self._modes = ConsoleModes.save()
        self._size = shutil.get_terminal_size()
        self._previous_handler = signal.signal(signal.SIGINT, self._on_interrupt)
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            signal.signal(signal.SIGINT, self._previous_handler)
        finally:
            self._modes.restore()

    def _on_interrupt(self, signum, frame) -> None:  # type: ignore[no-untyped-def]
        self._quit = True

    def cancelled(self) -> bool:
        return self._quit

    def read(self) -> str:
        import msvcrt

        while True:
            if self._quit:
                return "quit"
            if msvcrt.kbhit():
                char = msvcrt.getwch()
                if char in ("\x00", "\xe0"):
                    data = _WINDOWS_EXTENDED_KEYS.get(msvcrt.getwch(), b"")
                else:
                    data = char.encode("utf-8", "replace")
                action = _decode_key(data)
                return "quit" if self._quit else action
            size = shutil.get_terminal_size()
            if size != self._size:
                self._size = size
                return "resize"
            time.sleep(_WINDOWS_KEY_POLL)


def _pick_selection(candidates: list[tuple[TaskRef, Ticket]]) -> list[str]:
    """Arrow-key picker: ↑/↓ (or j/k) move, Space toggles, Enter launches.

    Nothing starts checked — the list reaches wide (stubs, blocked tickets,
    and other owners' tickets under --owner/--all-owners), so every launch is an explicit opt-in. Returns
    the confirmed slugs, or an empty list when the human backed out (`q`/Esc,
    Ctrl+C, or confirming with nothing checked).
    """
    console = Console()
    cursor = 0
    selected: set[int] = set()
    keys = _WindowsKeys() if _windows_console() else _PosixKeys()
    with keys:
        with Live(
            _picker_view(candidates, selected, cursor, console),
            console=console,
            auto_refresh=False,
            transient=True,
        ) as live:
            while True:
                key = keys.read()
                if key == "quit" or keys.cancelled():
                    return []
                if key == "enter":
                    return [candidates[i][0].id_slug for i in sorted(selected)]
                if key == "up":
                    cursor = (cursor - 1) % len(candidates)
                elif key == "down":
                    cursor = (cursor + 1) % len(candidates)
                elif key == "space":
                    selected ^= {cursor}
                elif key == "all":
                    selected = set(range(len(candidates)))
                elif key == "none":
                    selected = set()
                # "resize" needs no branch: falling through re-renders, and
                # _picker_view reads console.size fresh on every render.
                live.update(
                    _picker_view(candidates, selected, cursor, console), refresh=True
                )
                if keys.cancelled():
                    return []


def _picker_window(total: int, cursor: int, rows: int) -> tuple[int, int]:
    """Half-open [start, end) of candidate indices to show for this cursor.

    Rich's Live defaults to vertical_overflow="ellipsis", which keeps the
    *first* screenful of a taller-than-terminal render (LiveRender renders
    `lines[: height - 1]` plus an ellipsis line). So without windowing the
    bottom of a long list is never drawn and the cursor vanishes on the way
    down. We scroll the viewport to keep the cursor inside it, leaving a
    one-row margin at each edge when there is more list to reveal.

    This only holds if each candidate costs exactly one terminal line —
    `_picker_view` is responsible for that, by truncating rather than wrapping.
    """
    if rows <= 0 or total <= rows:
        return 0, total
    # Anchor the window on the "page" the cursor falls in, then nudge so the
    # cursor is never pinned to the very top/bottom edge while more rows exist.
    start = max(0, min(cursor - rows // 2, total - rows))
    return start, start + rows


def _picker_view(
    candidates: list[tuple[TaskRef, Ticket]],
    selected: set[int],
    cursor: int,
    console: Console,
) -> Group:
    # Chrome is an unconditional 5 lines: 2 for the table (header row + header
    # rule), 1 for the hint, and 2 for the scroll indicators — which are always
    # rendered, blank when there is nothing above/below, so the reserve holds at
    # the list ends too and the frame doesn't jitter by a row as you scroll past
    # them.
    rows = max(1, console.size.height - 5)
    start, end = _picker_window(len(candidates), cursor, rows)

    # `_picker_window` budgets in candidates, so every row must cost exactly one
    # terminal line. `no_wrap`/`ellipsis` on every column is what buys that —
    # a wrapped row costs more than its one budgeted line and overflows.
    #
    # The ratios matter as much as the truncation. Left to itself, an
    # all-no_wrap table measures wider than the terminal (slugs and titles run
    # long), Rich falls through to its last-resort even reduction, and *every*
    # column shrinks — the marker and checkbox collapse to nothing. Declaring
    # the elastic columns flexible (`ratio` + `expand`) hands Rich the
    # slack it needs from them alone, so the fixed narrow columns survive down
    # to ~50 cells.
    table = Table(show_lines=False, show_edge=False, pad_edge=False, expand=True)
    table.add_column("", width=1, no_wrap=True, overflow="ellipsis")
    table.add_column("sel", width=3, no_wrap=True, overflow="ellipsis")
    table.add_column("slug", ratio=2, no_wrap=True, overflow="ellipsis")
    table.add_column("status", no_wrap=True, overflow="ellipsis")
    table.add_column("owner", ratio=1, no_wrap=True, overflow="ellipsis")
    table.add_column("step", ratio=1, no_wrap=True, overflow="ellipsis")
    table.add_column("title", ratio=3, no_wrap=True, overflow="ellipsis")
    for index in range(start, end):
        ref, ticket = candidates[index]
        table.add_row(
            Text("❯" if index == cursor else " "),
            # Text, not str: a bare "[x]" would be eaten as Rich markup.
            Text("[x]" if index in selected else "[ ]"),
            ref.id_slug,
            ticket.status,
            ticket.owner or "-",
            ticket.step or "-",
            ticket.title,
            style="reverse" if index == cursor else None,
        )
    # These sit outside the table and wrap on their own, so they need the same
    # truncation the columns got — the hint line alone is 64 cells wide.
    def _line(text: str) -> Text:
        return Text(text, style="dim", no_wrap=True, overflow="ellipsis")

    return Group(
        _line(f"  ↑ {start} more above" if start > 0 else ""),
        table,
        _line(
            f"  ↓ {len(candidates) - end} more below"
            if end < len(candidates)
            else ""
        ),
        _line("↑/↓ move · Space toggle · a all · n none · Enter launch · q quit"),
    )


def _drain_post_text(run: MegalaunchRun) -> str | None:
    """One live line: what was drained and why the run stopped.

    Silent when the run had no results at all — an empty repo is lifecycle
    noise, not an outcome a teammate needs within minutes.
    """
    if not run.results:
        return None
    counts = run.counts
    launched = [result.slug for result in run.results if result.launched]
    parts = [
        "launched " + ", ".join(f"*{slug}*" for slug in launched)
        if launched
        else "nothing launched"
    ]
    not_launchable = (
        counts["skipped-unresolved-blocker"]
        + counts["skipped-human-gate"]
        + counts["skipped-unlaunchable"]
        + counts["skipped-exit-failure"]
    )
    if not_launchable:
        parts.append(f"{not_launchable} not launchable")
    if counts["drained"]:
        parts.append(f"{counts['drained']} dependency-drained")
    if counts["failed"]:
        parts.append(f"{counts['failed']} failed")
    scope = [run.directory] if run.directory is not None else []
    if run.owner_scope is not None:
        scope.append(f"owner {run.owner_scope}")
    if run.agent_override is not None:
        scope.append(f"as {run.agent_override}")
    if run.selection is not None:
        scope.append("selected")
    label = f"Megalaunch drain ({', '.join(scope)})" if scope else "Megalaunch drain"
    parts.append(f"{run.passes} pass{'' if run.passes == 1 else 'es'}")
    parts.append(f"stopped: {run.stop_reason}")
    return label + ": " + "; ".join(parts)


def main(argv: list[str]) -> int:
    app = typer.Typer(add_completion=False)
    app.command()(megalaunch)
    try:
        app(args=argv, prog_name="coga megalaunch")
    except SystemExit as exc:
        return int(exc.code or 0)
    except TaskLayoutError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
