"""Sequential console launcher for launchable, agent-owned Coga work.

The default sweep covers the operator's `active` tickets (`--owner <name>`
retargets it to that owner's tickets, `--all-owners` to every owner's; the
operator running megalaunch stays `current_user`): each runs its current step,
exactly like a manual `coga launch <slug>`, whether or not an earlier session
crashed or was torn down mid-step. After that pass, a fixed-point dependency drain
re-lists the same owner's blocked tickets: when an open blocker names a known
task that is now done (or was deleted after finishing), megalaunch resolves
that ask with an explicit automatic answer. The dependent relaunches only
when no open asks remain. Each
drain launch restarts the walk; a full pass with no launch ends the run.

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

if os.name == "posix":
    import select
    import termios
    import tty

from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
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
from coga.paths import TICKET_LOG_NAME, logs_dir, tasks_dir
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
    log_checkout_failure,
    run_enter_before_step,
)
from coga.process_relay import run_foreground_child
from coga.repl_supervisor import (
    EXPECTED_AGENT_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_TASK_ENV,
    SENTINEL_ENV,
    build_supervised_step_env,
    unsignalled_advance_warning,
)
from coga.task_env import TASK_ENV_KEYS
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
    # The agent failed to start: every megalaunch loop stops after this row.
    stops_run: bool = False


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


def run_megalaunch(
    cfg: Config | None = None,
    *,
    max_tasks: int | None = None,
    agent_override: str | None = None,
    directory: str | None = None,
    selection: list[str] | None = None,
    author_stubs: bool = False,
    owner: str | None = None,
    all_owners: bool = False,
    max_steps_per_task: int = 8,
) -> MegalaunchRun:
    """Attempt launchable `active` tasks sequentially.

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
    token = _START_BRANCH.set(start_branch)
    try:
        return _run_megalaunch_from(
            cfg,
            max_tasks=max_tasks, agent_override=agent_override,
            directory=directory, selection=selection, author_stubs=author_stubs,
            owner=owner, all_owners=all_owners, owner_filter=owner_filter,
            max_steps_per_task=max_steps_per_task,
        )
    except BaseException:
        # An interrupted session skips its own return; try once on the way out.
        if start_branch is not None:
            try:
                return_to_start_branch(cfg, start_branch)
            except StartBranchError as exc:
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
    max_tasks: int | None,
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

    # Validates the directory up front (fail loud on a typo) and narrows the
    # queue before any ticket is read, so out-of-scope work is never counted.
    all_tasks = _tasks_in_service_order(cfg)
    queue = filter_tasks_under(all_tasks, directory, cfg)
    explicit = selection is not None
    if explicit:
        wanted = set(selection or [])
        queue = [ref for ref in queue if ref.id_slug in wanted]
        missing = wanted - {ref.id_slug for ref in queue}
        if missing:
            listed = ", ".join(sorted(missing))
            raise MegalaunchError(f"Selected tasks not found: {listed}")
        results = _run_selection(
            cfg,
            queue,
            agent_override=agent_override,
            author_stubs=author_stubs,
            max_tasks=max_tasks,
            max_steps_per_task=max_steps_per_task,
            limits=limits,
        )
    else:
        results = _run_sweep(
            cfg,
            queue,
            known_refs=all_tasks,
            directory=directory,
            owner_filter=owner_filter,
            agent_override=agent_override,
            max_tasks=max_tasks,
            max_steps_per_task=max_steps_per_task,
            limits=limits,
        )

    return MegalaunchRun(
        started_at=started_at,
        agent_override=agent_override,
        directory=directory,
        selection=tuple(selection) if selection is not None else None,
        results=results,
        owner_scope=(
            "every owner" if all_owners else owner
        ),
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


def _run_sweep(
    cfg: Config,
    queue: list[TaskRef],
    *,
    known_refs: list[TaskRef],
    directory: str | None,
    owner_filter: str | None,
    agent_override: str | None,
    max_tasks: int | None,
    max_steps_per_task: int,
    limits: QueueLimits,
) -> list[MegalaunchResult]:
    """The unattended sweep: the target owner's ready `active`
    work (the operator's own by default), one launchable step at a time.
    Terminal tasks and unlaunchable stubs (no workflow or an empty
    `## Description`) are skipped silently, and blocked work waits until the
    post-sweep dependency drain. A
    blocker that names a known task finished by this run is resolved and
    relaunched without a human; every other blocker remains reported and
    parked.
    """
    results: list[MegalaunchResult] = []
    attempted = 0
    for ref in queue:
        if max_tasks is not None and attempted >= max_tasks:
            break
        try:
            ticket = read_ticket(ref)
        except TicketNotFoundError:
            # The queue is a snapshot; a session launched earlier in this
            # sweep may legitimately reap a finished task (retire deletes the
            # source directory). A vanished ref is not a failure — skip it
            # (the sweep never named it, so nothing is owed back).
            continue
        except TicketError as exc:
            results.append(_result(ref, "failed", f"unreadable ticket: {exc}"))
            continue

        # Scope the sweep to the target owner's work — the running operator's
        # own unless `--owner`/`--all-owners` said otherwise. On a shared repo
        # a daily sweep must not launch other people's tickets, so a ticket
        # outside the filter is skipped silently — it never enters `results`,
        # so other owners' work doesn't inflate the summary counts.
        # `ticket.owner` is `None` when the field is absent, so owner-less
        # tickets are excluded by any named filter. Part 1 guarantees
        # `current_user` is a real configured name, never a guess, so the
        # default filter is trustworthy for unattended runs.
        if not _owner_in_scope(ticket, owner_filter):
            continue
        if ticket.status not in {"active", "blocked"}:
            continue
        # A stub is not ready yet; the sweep never named it, so it owes no
        # result row. Only an explicit pick reports `skipped-unlaunchable`.
        if ticket.status == "active" and unlaunchable_reason(ticket) is not None:
            continue
        candidate = _candidate_result(cfg, ref, ticket, explicit=False)
        if candidate is not None:
            results.append(candidate)
            continue

        result = _launch_until_stop(
            cfg,
            ref,
            ticket,
            owner_filter=owner_filter,
            agent_override=agent_override,
            max_steps_per_task=max_steps_per_task,
            limits=limits,
        )
        # A peer can move a queued candidate behind a sweep gate before the
        # exact reread. Such a reclassification was never a launch attempt and
        # must not consume the shared max-tasks budget. A task that launched
        # before later chaining into a gate still counts.
        if result.launched or not result.outcome.startswith("skipped-"):
            attempted += 1
        results.append(result)
        if result.stops_run:
            # Stop the queue and its dependency drain when the checkout
            # needs recovery or the agent transport cannot start.
            return results
    return _drain_satisfied_blockers(
        cfg,
        results,
        known_refs=known_refs,
        directory=directory,
        owner_filter=owner_filter,
        attempted=attempted,
        max_tasks=max_tasks,
        agent_override=agent_override,
        max_steps_per_task=max_steps_per_task,
        limits=limits,
    )


def _drain_satisfied_blockers(
    cfg: Config,
    results: list[MegalaunchResult],
    *,
    known_refs: list[TaskRef],
    directory: str | None,
    owner_filter: str | None,
    attempted: int,
    max_tasks: int | None,
    agent_override: str | None,
    max_steps_per_task: int,
    limits: QueueLimits,
) -> list[MegalaunchResult]:
    """Relaunch blocked work whose named task dependency has finished.

    Only tickets inside `owner_filter` (the sweep's target owner) drain. The
    drain answers nothing on anyone's behalf — it resolves only blockers whose
    named dependency is already done — so it follows the sweep's owner.

    The current task tree is re-listed on every pass so work created during
    the main sweep is visible. Refs seen earlier remain known after deletion:
    a finished task may legitimately be retired and removed before its
    dependent reaches this drain.

    A partial resolution rewrites only the blackboard and keeps the task
    blocked. Once every remaining ask is satisfied, prospective launch
    preparation validates first, then one ticket write records the release to
    `active`, the preparation and the resolution together. A ticket that cannot
    be prepared keeps its remaining asks. Each task
    may launch from the drain at most once, preventing a new blocker from
    relaunching it forever.
    """
    # `filter_tasks_under` accepts a human-friendly leading/trailing slash and
    # normalizes it for the main queue. Apply the same normalization to the
    # re-listed drain scope so the two phases cover exactly the same subtree.
    scope_directory = directory.strip("/") if directory is not None else None
    known = {ref.id_slug: ref for ref in known_refs}
    drained_slugs: set[str] = set()

    while max_tasks is None or attempted < max_tasks:
        launched_in_pass = False
        current_refs = _tasks_in_service_order(cfg)
        for current in current_refs:
            known[current.id_slug] = current

        for ref in current_refs:
            if scope_directory is not None and not is_under(
                ref.directory, scope_directory
            ):
                continue
            if ref.id_slug in drained_slugs:
                continue
            try:
                ticket = read_ticket(ref)
            except TicketNotFoundError:
                continue
            except TicketError as exc:
                if not _has_result(results, ref.id_slug):
                    _replace_result(
                        results,
                        _result(ref, "failed", f"unreadable ticket: {exc}"),
                    )
                continue
            if not _owner_in_scope(ticket, owner_filter) or ticket.status != "blocked":
                continue

            blockers = open_blockers(ref.ticket_path)
            if not _has_result(results, ref.id_slug):
                detail = (
                    "; ".join(blocker.reason for blocker in blockers)
                    or "status is blocked"
                )
                _replace_result(
                    results,
                    _result(
                        ref,
                        "skipped-unresolved-blocker",
                        detail,
                        _operator_name(cfg, ref, ticket),
                    ),
                )
            resolutions = _finished_blocker_dependencies(blockers, known)
            if not resolutions:
                continue
            dependency = ", ".join(dict.fromkeys(resolutions.values()))
            if max_tasks is not None and attempted >= max_tasks:
                return results
            # Checked before any ask is answered: the ticket stays blocked,
            # with its asks intact, until its old handoff is recovered.
            if (old_failure := exit_failure(cfg, ref)) is not None:
                drained_slugs.add(ref.id_slug)
                _replace_result(
                    results,
                    _result(ref, "skipped-exit-failure", old_failure,
                            _operator_name(cfg, ref, ticket)),
                )
                continue

            # Re-read the ticket and its blockers as one revision. The earlier
            # read established that this task is worth considering; this
            # snapshot is what the release plus resolution write starts from.
            try:
                captured = ref.ticket_path.read_bytes()
            except FileNotFoundError:
                captured = None
            if captured is None:
                drained_slugs.add(ref.id_slug)
                _replace_result(
                    results,
                    _as_drained(
                        _result(
                            ref,
                            "failed",
                            "ticket disappeared before dependency release",
                        ),
                        dependency,
                    ),
                )
                continue
            try:
                ticket = Ticket.parse(captured.decode("utf-8"))
                blocker_text = read_blackboard(
                    ref.ticket_path,
                    expected_bytes=captured,
                )
            except (
                OSError,
                UnicodeDecodeError,
                TicketError,
                TaskFileError,
            ) as exc:
                drained_slugs.add(ref.id_slug)
                _replace_result(
                    results,
                    _as_drained(
                        _result(
                            ref,
                            "failed",
                            f"unreadable ticket before dependency release: {exc}",
                        ),
                        dependency,
                    ),
                )
                continue
            if not _owner_in_scope(ticket, owner_filter) or ticket.status != "blocked":
                _replace_result(
                    results,
                    _result(
                        ref,
                        "failed",
                        "ticket changed before dependency release; retry",
                        _operator_name(cfg, ref, ticket),
                    ),
                )
                continue
            blockers = [
                blocker
                for blocker in parse_blockers_text(blocker_text)
                if not blocker.resolved
            ]
            resolutions = _finished_blocker_dependencies(blockers, known)
            if not resolutions:
                detail = (
                    "; ".join(blocker.reason for blocker in blockers)
                    or "status is blocked"
                )
                _replace_result(
                    results,
                    _result(
                        ref,
                        "skipped-unresolved-blocker",
                        detail,
                        _operator_name(cfg, ref, ticket),
                    ),
                )
                continue

            dependency = ", ".join(dict.fromkeys(resolutions.values()))
            answers = {
                blocker: (
                    "Coga megalaunch automatically resolved this blocker after "
                    f"dependency {finished} finished."
                )
                for blocker, finished in resolutions.items()
            }
            if any(blocker not in answers for blocker in blockers):
                failure = _resolve_partial_dependency_blockers(
                    cfg, ref, ticket, answers=answers
                )
                if failure is not None:
                    drained_slugs.add(ref.id_slug)
                    _replace_result(results, failure)
                else:
                    remaining = "; ".join(
                        blocker.reason for blocker in blockers if blocker not in answers
                    )
                    _replace_result(
                        results,
                        _result(
                            ref, "skipped-unresolved-blocker", remaining,
                            _operator_name(cfg, ref, ticket),
                        ),
                    )
                # A later launch may finish another dependency. Partial
                # progress does not consume the task's one drain launch.
                continue

            drained_slugs.add(ref.id_slug)

            # Validate the prospective launch before writing anything.
            # `_release_for_launch` then writes the release to `active`, the
            # preparation and these answers in one ticket write; a refusal
            # leaves the blocked ticket and its actionable ask untouched.
            prepared = _prepare_for_launch(cfg, ref, ticket)
            if isinstance(prepared, MegalaunchResult):
                _replace_result(results, _as_drained(prepared, dependency))
                continue
            failure = _release_for_launch(
                cfg,
                ref,
                ticket,
                log_message=(
                    "unblocked (blocked → active) — coga megalaunch "
                    f"resolved finished dependency {dependency}"
                ),
                prepared=prepared[0],
                    blocker_resolution=("system", answers),
            )
            if failure is not None:
                _replace_result(results, _as_drained(failure, dependency))
                continue

            try:
                # The combined write changed both frontmatter and blackboard.
                # Re-read before launch so the launch starts from the ticket
                # just written.
                ticket = read_ticket(ref)
            except TicketNotFoundError:
                _replace_result(
                    results,
                    _result(
                        ref,
                        "completed",
                        f"dependency {dependency} finished; task was removed",
                        drained=True,
                    ),
                )
                continue
            except TicketError as exc:
                _replace_result(
                    results,
                    _result(
                        ref,
                        "failed",
                        f"dependency {dependency} finished; unreadable ticket: {exc}",
                        drained=True,
                    ),
                )
                continue

            candidate = _candidate_result(cfg, ref, ticket, explicit=False)
            if candidate is not None:
                _replace_result(results, _as_drained(candidate, dependency))
                continue

            result = _launch_until_stop(
                cfg,
                ref,
                ticket,
                owner_filter=owner_filter,
                agent_override=agent_override,
                max_steps_per_task=max_steps_per_task,
                limits=limits,
            )
            # The exact launch reread can reclassify a dependency release
            # just like a main-sweep candidate. Only real attempts share the
            # budget; a late gate skip leaves room for the next dependency.
            if result.launched or not result.outcome.startswith("skipped-"):
                attempted += 1
            _replace_result(results, _as_drained(result, dependency))
            if result.stops_run:
                return results
            if result.launched:
                launched_in_pass = True
                break

        if not launched_in_pass:
            break
    return results


def _finished_blocker_dependencies(
    blockers: list[Blocker], known_refs: dict[str, TaskRef]
) -> dict[Blocker, str]:
    """Map each satisfied open blocker record to its exact finished task refs."""
    slugs = sorted(known_refs, key=lambda slug: (-len(slug), slug))
    finished: dict[str, bool] = {}
    resolutions: dict[Blocker, str] = {}
    for blocker in blockers:
        if blocker.resolved or blocker.reason.startswith("session limit: resume with "):
            continue
        named = [slug for slug in slugs if _reason_names_task(blocker.reason, slug)]
        for slug in named:
            if slug not in finished:
                try:
                    finished[slug] = read_ticket(known_refs[slug]).status == "done"
                except TicketNotFoundError:
                    finished[slug] = True
                except TicketError:
                    finished[slug] = False
        if named and all(finished[slug] for slug in named):
            resolutions[blocker] = ", ".join(named)
    return resolutions


def _reason_names_task(reason: str, slug: str) -> bool:
    """True when `reason` contains the complete path-qualified task ref."""
    task_ref_char = r"A-Za-z0-9_./-"
    return re.search(
        rf"(?<![{task_ref_char}]){re.escape(slug)}(?![{task_ref_char}])",
        reason,
    ) is not None


def _has_result(results: list[MegalaunchResult], slug: str) -> bool:
    return any(result.slug == slug for result in results)


def _replace_result(
    results: list[MegalaunchResult], replacement: MegalaunchResult
) -> None:
    """Keep one row per task, its first-seen order, and any prior launch."""
    for index, result in enumerate(results):
        if result.slug == replacement.slug:
            results[index] = replace(
                replacement,
                launched=result.launched or replacement.launched,
            )
            return
    results.append(replacement)


def _as_drained(result: MegalaunchResult, dependency: str) -> MegalaunchResult:
    return replace(
        result,
        detail=f"dependency {dependency} finished; {result.detail}",
        drained=True,
    )


def _run_selection(
    cfg: Config,
    queue: list[TaskRef],
    *,
    agent_override: str | None,
    author_stubs: bool,
    max_tasks: int | None,
    max_steps_per_task: int,
    limits: QueueLimits,
) -> list[MegalaunchResult]:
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
    results: list[MegalaunchResult] = []

    # Phase 1 — Prepare. When the operator opted in (the CLI's one-shot batch
    # prompt, asked only when the pick contains stubs), run the guided
    # `coga ticket` authoring interview on each picked stub (no workflow or an
    # empty `## Description`), bringing it to a launchable shape. The human
    # ends the interview immediately if the stub is already fine, and an
    # unreadable/vanished ref is left for phase 2 to report.
    if author_stubs:
        for ref in queue:
            try:
                ticket = read_ticket(ref)
            except TicketError:
                continue
            if _is_stub(ticket):
                _author_stub(
                    cfg,
                    ref,
                    ticket,
                    agent_override=agent_override,
                )

    # Phase 2 — Check. Validate every pick against the prepared view launch
    # would give it, and report the ones that still can't launch. Nothing is
    # written: the preparation is written in phase 3, inside each ticket's own
    # launch. Only refs survive into the launch plan: every
    # lifecycle-dependent decision is re-derived from the fresh phase-3 read,
    # after any earlier picked ticket has finished running.
    launch_plan: list[TaskRef] = []
    for ref in queue:
        try:
            ticket = read_ticket(ref)
        except TicketNotFoundError:
            results.append(
                _result(ref, "skipped-unlaunchable", "task no longer exists")
            )
            continue
        except TicketError as exc:
            results.append(_result(ref, "failed", f"unreadable ticket: {exc}"))
            continue
        if ticket.status in TERMINAL_STATUSES:
            results.append(
                _result(
                    ref,
                    "skipped-unlaunchable",
                    f"status is {ticket.status}",
                    _operator_name(cfg, ref, ticket),
                )
            )
            continue
        blockers = open_blockers(ref.ticket_path)
        candidate = _candidate_result(
            cfg, ref, ticket, explicit=True, blockers=blockers
        )
        if candidate is not None:
            results.append(candidate)
            continue
        # Prepare only — a blocked pick keeps its status and open asks for the
        # launch-time preamble. A refusal is reported with nothing written.
        prepared = _prepare_for_launch(cfg, ref, ticket)
        if isinstance(prepared, MegalaunchResult):
            results.append(prepared)
            continue
        # Preparation freezes the snapshot, seeds step 1, and selects a main
        # agent — all routing inputs. Classify that prospective state before
        # admitting the pick to the plan, with the same open asks.
        candidate = _candidate_result(
            cfg, ref, prepared[0], explicit=True, blockers=blockers
        )
        if candidate is not None:
            results.append(candidate)
            continue
        launch_plan.append(ref)

    # Phase 3 — Launch. Activate and run the plan one entry at a time,
    # honouring `--max-tasks` over the launches.
    attempted = 0
    for ref in launch_plan:
        if max_tasks is not None and attempted >= max_tasks:
            # `--max-tasks` stops the run here and preparation is deferred
            # into each launch, so a pick the run never reaches is left
            # untouched on disk. Re-pick it to run it.
            break
        try:
            ticket = read_ticket(ref)
        except TicketNotFoundError:
            results.append(
                _result(ref, "skipped-unlaunchable", "task no longer exists")
            )
            continue
        except TicketError as exc:
            results.append(_result(ref, "failed", f"unreadable ticket: {exc}"))
            continue
        # Deferring preparation widens the window between the check phase and
        # the launch. Reclassify the fresh ticket instead of carrying phase-2
        # decisions across earlier agent sessions: a newly blocked pick must
        # retain the resume/re-block contract.
        if ticket.status in TERMINAL_STATUSES:
            results.append(
                _result(
                    ref,
                    "skipped-unlaunchable",
                    f"status is {ticket.status}",
                    _operator_name(cfg, ref, ticket),
                )
            )
            continue
        candidate = _candidate_result(cfg, ref, ticket, explicit=True)
        if candidate is not None:
            results.append(candidate)
            continue
        result = _launch_until_stop(
            cfg,
            ref,
            ticket,
            agent_override=agent_override,
            max_steps_per_task=max_steps_per_task,
            limits=limits,
            explicit=True,
            owner_filter=None,
        )
        # A selected candidate can cross a current-step, routing, or terminal
        # gate at the exact reread just like a sweep candidate.  Only a real
        # attempt consumes the shared limit.
        if result.launched or not result.outcome.startswith("skipped-"):
            attempted += 1
        results.append(result)
        if result.stops_run:
            # Later picks stay untouched: none is reread or prepared.
            break
    return results


def invoke_ticket_authoring(cfg: Config, ref: TaskRef, *, agent_name: str) -> int:
    """Run the command ticket with attached streams and an exact picked slug."""
    env = os.environ.copy()
    for key in (*TASK_ENV_KEYS, "COGA_SUPERVISED", SENTINEL_ENV,
                EXPECTED_TASK_ENV, EXPECTED_STEP_ENV, EXPECTED_AGENT_ENV):
        env.pop(key, None)
    env["COGA_AUTHORING_EXISTING_TARGET"] = "1"
    code, _ = run_foreground_child(
        [sys.executable, "-m", "coga.cli", "launch", "bootstrap/ticket", "--",
         ref.id_slug, "--agent", agent_name],
        cwd=cfg.repo_root, env=env, defer_interrupt=True,
    )
    return code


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
        except TicketError:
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
    return service_order(refs, creation_times(cfg, refs))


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
    staged = [p for p in _git(top, "diff", "--cached", "--name-only", "-z", "HEAD")
              .stdout.split("\0") if p]
    if staged:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` with staged changes: "
            f"{', '.join(staged)}. Commit or unstage them, then run megalaunch again."
        )
    state_roots = [_rel(top, tasks_dir(cfg)), _rel(top, logs_dir(cfg))]

    def is_state(rel: str) -> bool:
        return any(rel.startswith(f"{root}/") for root in state_roots)

    tracked = [p for p in _git(top, "diff", "--name-only", "--no-renames", "-z", "HEAD")
               .stdout.split("\0") if p]
    untracked = [p for p in _git(top, "ls-files", "--others", "--exclude-standard",
                                 "--full-name", "-z").stdout.split("\0") if p]
    # Event logs are live state even when an adopter's `*.log` rule ignores them.
    untracked += [
        p for p in _git(top, "ls-files", "--others", "--ignored", "--exclude-standard",
                        "--full-name", "-z", "--", *state_roots).stdout.split("\0")
        if p and (p.startswith(f"{state_roots[1]}/") or p.endswith(f"/{TICKET_LOG_NAME}"))
    ]
    code = [p for p in (*tracked, *untracked) if not is_state(p)]
    if code:
        raise StartBranchError(
            f"The checkout is on the ticket branch `{branch}` with uncommitted "
            f"changes outside Coga state: {', '.join(code)}. Commit or stash them, "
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


def return_to_start_branch(cfg: Config, branch: str) -> str:
    """Switch back to `branch` and fast-forward it to its upstream.

    Returns a one-line note of what moved. Raises `StartBranchError` when the
    switch or the fast-forward fails; the live ticket state is restored first.
    """
    top = find_checkout_root(cfg.repo_root)
    if top is None:
        return ""
    top = top.resolve()
    tasks_rel = _rel(top, tasks_dir(cfg))
    logs_rel = _rel(top, logs_dir(cfg))
    specs = ["--", f":(top,literal){tasks_rel}", f":(top,literal){logs_rel}"]

    staged = _git(top, "diff", "--cached", "--name-only", *specs).stdout.strip()
    if staged:
        raise StartBranchError(
            "Unstage the ticket state before megalaunch returns to "
            f"`{branch}`: {', '.join(staged.splitlines())}"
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

    changed =[p for p in _git(top, "diff", "--name-only", "-z", "HEAD", *specs)
               .stdout.split("\0") if p]
    untracked = [p for p in _git(top, "ls-files", "--others", "--exclude-standard",
                                 "--full-name", "-z", *specs).stdout.split("\0") if p]
    # Event logs are live state even when an adopter's `*.log` rule ignores them.
    untracked += [
        p for p in _git(top, "ls-files", "--others", "--ignored", "--exclude-standard",
                        "--full-name", "-z", *specs).stdout.split("\0")
        if p and (p.startswith(f"{logs_rel}/") or p.endswith(f"/{TICKET_LOG_NAME}"))
    ]
    # A workflow may have committed ticket state on the ticket branch. Those
    # files are clean against HEAD but newer than the start branch's copies,
    # so carry every ticket file that differs from the start branch too.
    committed: list[str] = []
    if current != branch:
        committed = [p for p in _git(top, "diff", "--name-only", "-z",
                                     f"refs/heads/{branch}", *specs).stdout.split("\0") if p]

    notes = []
    with tempfile.TemporaryDirectory() as temporary:
        backup = Path(temporary)
        # A symlink attachment (dangling, or to a directory) is live state
        # too: back it up as a link, and never mistake it for a deletion.
        live = [rel for rel in dict.fromkeys((*changed, *untracked, *committed))
                if (top / rel).is_symlink() or (top / rel).is_file()]
        deleted = [rel for rel in changed if not os.path.lexists(top / rel)]
        for rel in live:
            target = backup / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(top / rel, target, follow_symlinks=False)
        try:
            tracked = [rel for rel in changed if rel not in untracked]
            if tracked:
                _git(top, "restore", "--source=HEAD", "--worktree", "--",
                     *(f":(top,literal){rel}" for rel in tracked))
            for rel in untracked:
                (top / rel).unlink(missing_ok=True)
            if current != branch:
                _git(top, "switch", "--no-overwrite-ignore", branch)
                notes.append(f"returned to `{branch}` from `{current or 'detached HEAD'}`")
            if upstream:
                before = _git(top, "rev-parse", "HEAD").stdout.strip()
                _git(top, "merge", "--ff-only", "--quiet", upstream)
                after = _git(top, "rev-parse", "HEAD").stdout.strip()
                if after != before:
                    notes.append(f"fast-forwarded `{branch}` to `{upstream}`")
        finally:
            _restore_live_state(top, backup, live, deleted)
    return "; ".join(notes)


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


def _launch_until_stop(cfg: Config, ref: TaskRef, ticket: Ticket, **kwargs) -> MegalaunchResult:
    """Run one child's step chain inside its own launch tmp scope, then
    return the checkout to the run's start branch so the next ticket never
    branches from this one's."""
    with run_state.launch_tmp_scope(cfg) as scope:
        result = _launch_chain(cfg, ref, ticket, tmp_scope=scope, **kwargs)
    start = _START_BRANCH.get()
    if result.stops_run:
        # A stopping row leaves the checkout as it is, for recovery.
        return result
    if start is not None:
        try:
            return_to_start_branch(cfg, start)
        except StartBranchError as exc:
            log_checkout_failure(
                cfg, ref.id_slug, "megalaunch", f"could not return to `{start}`", str(exc),
            )
            # The queue is abandoned, so the run must report a failure.
            return replace(
                result,
                outcome="failed",
                detail=f"{result.outcome}: {result.detail}; could not return to `{start}`: {exc}",
                stops_run=True,
            )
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
) -> MegalaunchResult:
    from coga.bump import OperatorResolutionError, resolve_operator

    launched = False
    for step_count in range(max_steps_per_task):
        try:
            ticket = read_ticket(ref)
        except TicketError as exc:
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
        if (failure := exit_failure(cfg, ref)) is not None:
            if launched:
                return _result(ref, "failed", failure, launched=True, stops_run=True)
            # An earlier run's failure: this run touched nothing for the
            # ticket, so it must not hold up the rest of the queue.
            return _result(
                ref, "skipped-exit-failure", failure, _operator_name(cfg, ref, ticket),
            )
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
                    return replace(prepared, launched=launched, stops_run=True)
                ticket, changed = prepared
        except (StepScriptError, TicketError, OSError, ConfigError,
                tomllib.TOMLDecodeError) as exc:
            return _result(ref, "failed", f"enter script: {exc}", launch_agent,
                           launched=launched, stops_run=True)
        if entered:
            # Recompute routing from the entered checkout's config and ticket.
            try:
                operator = resolve_operator(cfg, ref, ticket)
                entry = script_entry_point(ref, ticket, cfg=cfg)
            except (OperatorResolutionError, OSError, ConfigError, ValueError) as exc:
                return _result(ref, "failed", str(exc), launch_agent,
                               launched=launched, stops_run=True)
            if operator is None or operator.is_human:
                who = "no operator" if operator is None else operator.name
                return _result(ref, "completed", f"handed off to {who}",
                               launched=launched, stops_run=True)
            launch_agent = (agent_override or operator.name) if step_count == 0 else operator.name

        if entry is not None:
            before_step = ticket.step
            try:
                if changed:
                    _write_preparation(cfg, ref, ticket)
                    changed = False
                phase = run_script_phase(
                    cfg, ref, ticket, stateless=False, failure_important=True,
                    tmp_scope=tmp_scope,
                )
            except (OSError, ValueError, TaskValidationError, ConfigError) as exc:
                return _result(ref, "failed", str(exc), launch_agent,
                               launched=launched, stops_run=entered)
            launched = launched or phase.ran
            if phase.exit_code:
                # A script can propagate a failed bump even without an enter
                # hook. Its new exit failure takes precedence over the wrapper.
                if (failure := exit_failure(cfg, ref)) is not None:
                    return _result(ref, "failed", failure, launch_agent,
                                   launched=launched, stops_run=True)
                detail = f"script exited with code {phase.exit_code}"
                if phase.stderr_tail:
                    detail += f": {last_line(phase.stderr_tail)}"
                return _result(ref, "failed", detail,
                               launch_agent, launched=launched, stops_run=entered)
            if phase.ticket is None:
                return _result(ref, "completed", "task removed by script", launch_agent,
                               launched=launched, stops_run=entered)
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
            session = spawn_agent_session(
                cfg, ref, ticket, prepared_agent.agent,
                env=run_state.apply_tmp_env(prepared_agent.env, tmp_scope),
                actor="megalaunch",
                log_message=f"launched by megalaunch (agent: {launch_agent})",
                name=ticket.title, liveness_interval=limits.interval, session_limit=hard,
                wrap_delay=wrap,
                launch_context="megalaunch", composed_prompt=prepared_agent.prompt,
            )
        except (AgentPreparationError, OSError, TaskValidationError) as exc:
            return _result(ref, "failed", str(exc), launch_agent,
                           launched=launched, stops_run=entered)

        launched = True
        limits.debit(ref.id_slug, session.elapsed_seconds)
        if getattr(session, "exec_failed", False):
            return _result(
                ref, "failed",
                f"agent failed to start (exited with code {session.exit_code})",
                launch_agent, launched=True, stops_run=True,
            )
        if not ref.ticket_path.exists():
            return _result(ref, "completed", "task removed by agent", launch_agent,
                           launched=True, stops_run=entered)
        after = read_ticket(ref)
        warning = unsignalled_advance_warning(
            ref.id_slug,
            before,
            (after.status, after.step),
            done_signalled=session.done_signalled,
        )
        if warning:
            typer.secho(warning, fg=typer.colors.YELLOW, err=True)
        stop = _chain_stop_result(cfg, ref, after, entered=entered)
        if stop is not None and (
            (stop.outcome == "blocked" and (
                session.termination_kind != "timeout" or before[0] != "blocked"
                or open_blockers(ref.ticket_path) != prior_asks
            )) or (stop.outcome == "failed" and stop.stops_run)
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
                stops_run=entered,
            )
        if session.exit_code != 0:
            return _result(
                ref,
                "failed",
                f"agent exited with code {session.exit_code}",
                _operator_name(cfg, ref, after),
                launched=True,
                stops_run=entered,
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
                stops_run=entered,
            )
    return _result(
        ref, "failed", f"exceeded {max_steps_per_task} unattended steps",
        _operator_name(cfg, ref, ticket), launched=launched,
    )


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
) -> MegalaunchResult | None:
    try:
        region = read_blackboard(ref.ticket_path)
        replace_blackboard(ref.ticket_path, resolve_blockers_text(region, "system", answers))
        append_log(cfg, ref.id_slug, "megalaunch", "resolved finished dependency blockers (still blocked)")
    except (OSError, TaskFileError) as exc:
        return _result(ref, "failed", str(exc), _operator_name(cfg, ref, ticket))
    return None


def _chain_stop_result(
    cfg: Config, ref: TaskRef, after: Ticket, *, entered: bool = False,
) -> MegalaunchResult | None:
    """Terminal chain state after an agent step, or None to keep chaining."""
    failure = exit_failure(cfg, ref)
    if failure is not None:
        return _result(
            ref, "failed", failure, _operator_name(cfg, ref, after), launched=True,
            stops_run=True,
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
            stops_run=entered,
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
    drained: bool = False,
    stops_run: bool = False,
) -> MegalaunchResult:
    return MegalaunchResult(
        slug=ref.id_slug,
        outcome=outcome,
        detail=detail,
        agent=agent,
        launched=launched,
        drained=drained,
        stops_run=stops_run,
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
        lines.extend(["", f"Selection: {', '.join(run.selection)}"])
    if run.owner_scope is not None:
        lines.extend(["", f"Owner: {run.owner_scope}"])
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
        lines.append(f"- {result.slug}: {result.outcome} - {result.detail}")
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
    blocker_resolution: tuple[str, dict[Blocker, str]],
) -> MegalaunchResult | None:
    """Release a blocked ticket whose dependency finished: set `active`, write
    its launch preparation and the resolved asks in one ticket write."""
    actor, answers = blocker_resolution
    try:
        prepared.frontmatter["status"] = "active"
        _, region = split_body(prepared.body)
        prepared.body = with_blackboard(prepared.body, resolve_blockers_text(region or "", actor, answers))
        assert_task_valid(cfg, ref, action="release dependency", ticket_override=prepared)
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
    max_tasks: int | None = typer.Option(
        None,
        "--max-tasks",
        min=1,
        help=(
            "Stop after this many launch attempts; dependency-drain retries "
            "count against the same budget."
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
    """Drain launchable tasks sequentially.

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
        # The picker (or an empty candidate list) already said why.
        return

    # A picked selection that includes stubs gets one batch question: run the
    # guided authoring interview on them first, or launch what's ready and let
    # the stubs report themselves. Only asked when there's a stub to author,
    # so a pick of ready work is never interrupted.
    author_stubs = _confirm_author_stubs(cfg, selection) if selection else False

    try:
        run = run_megalaunch(
            cfg,
            max_tasks=max_tasks,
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
        except TicketError:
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
    """One live line: what was drained.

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
