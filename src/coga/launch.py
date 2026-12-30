"""`coga launch` — run a ticket's deterministic and/or agent phases.

Launching an `active` task runs its current step without a status write.
Launch first checks readiness (`coga.readiness`): a ticket with no workflow,
an empty `## Description`, an unresolvable operator or an empty required
extension field is refused before any write, enter script or agent spawn, with
the fix. A ticket whose `workflow:` is still a bare ref, or that has no
`step:` or `agent:` yet, is prepared in place (workflow frozen, step 1 seeded,
main agent chosen) and that preparation is written once, after the selected executor’s
preflight passes. Terminal `done` / `canceled` tickets are refused and left
untouched.

Human-owned steps remain unlaunchable by default. An explicit `--agent`
override starts one visible assist session without rewriting `assignee:`.

Bootstrap tickets are stateless re-entry points (no status, no log of state
changes). A reserved ``ticket.py`` sibling runs directly; otherwise launch
composes and starts the agent.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import tomllib
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, Mapping, NamedTuple, NoReturn

from uuid import UUID, uuid4

from typer import Exit as NotificationExit

from coga import usage as usage_tracking
from coga.aliases import ONBOARDING_TASK
from coga.bump import (
    Operator,
    OperatorResolutionError,
    resolve_main_agent,
    resolve_operator,
)
from coga.blackboard import (
    blackboard_size_warning,
    format_bytes,
    open_blockers,
)
from coga.compose import (
    ComposeError,
    LaunchContext,
    PromptComposition,
    compose_prompt,
    compose_prompt_report,
    write_prompt_file,
)
from coga import oscompat
from coga.config import (
    build_launch_env,
    Config,
    AgentType,
    ConfigError,
    parse_inline_secrets,
    SecretError,
    load_config,
)
from coga.dependencies import agent_cli_missing_message
from coga.lifecycle import TERMINAL_STATUSES, VALID_STATUSES
from coga.launch_script import (
    run_script_phase,
    script_entry_point,
)
from coga.logfile import append_log
from coga.paths import load_workflow
from coga.readiness import (
    LAUNCH_PREP_ERRORS,
    prepared_copy,
    refusal_message,
)
from coga.session_limits import wrap_after
from coga.text import last_line
from coga.repl_supervisor import (
    ASSIST_AGENT_ENV,
    AgentCliNotFound,
    OutputTail,
    ReplOutcome,
    build_supervised_step_env,
    run_with_done_marker,
    unsignalled_advance_warning,
)
from coga import run_state
from coga.task_env import apply_task_env
from coga.taskfile import TaskFileError, uncomposed_sections_warning
from coga.tasks import (
    BootstrapRef,
    TaskNotFoundError,
    TaskRef,
    TargetRef,
    list_tasks,
    read_ticket,
    resolve_target,
)
from coga.ticket import (
    Ticket,
    TicketError,
)
from coga.step_scripts import (
    StepScriptError, exit_failure, run_enter_before_step, run_exit_script,
)
from coga.validate import TaskValidationError, assert_task_valid
from coga.workflow import REMOVED_GIT_FIELD_HINT, WorkflowError


class LaunchLimits(NamedTuple):
    liveness_interval: float | None = None
    session_limit: float | None = None
    budget: float | None = None
    remaining: float | None = None

    def caps(self, elapsed: float = 0) -> tuple[float | None, float | None]:
        """Keep the original wrap-up window across sessions and relaunches."""
        hard = self.session_limit
        wrap = wrap_after(hard) if hard and hard > 0 else None
        if self.budget is not None:
            left = (self.remaining if self.remaining is not None else self.budget) - elapsed
            task_wrap = wrap_after(self.budget) - (self.budget - left)
            hard = min(left, hard) if hard is not None else left
            wrap = min(task_wrap, wrap) if wrap is not None else task_wrap
        return hard, wrap if os.name != "nt" else None


class LaunchOptions(NamedTuple):
    args: tuple[str, ...] = ()
    agent_override: str | None = None
    allow_assist: bool = False
    launch_context: LaunchContext = "attended"
    actor: str = "system"
    max_steps: int | None = None
    limits: LaunchLimits = LaunchLimits()
    agent_refusal: str | None = None
    failure_important: bool = False
    handle_signals: bool = False
    # Run the workflow's `exit` when a session ends without a step change.
    # Recurring sweeps and megalaunch handle unfinished sessions themselves.
    exit_unfinished: bool = False
    # The recurring run's owner (`""` when it has none), which a delegate's own
    # ticket does not carry; None unless this launch is a delegated run.
    delegated_run_owner: str | None = None


class LaunchResult(NamedTuple):
    reason: str | None = None
    exit_code: int = 0
    detail: str = ""
    session_kind: str | None = None
    launched: bool = False
    entered: bool = False
    agent_seconds: float = 0
    cause: BaseException | None = None
    # Deletion has different queue semantics for a script and an agent,
    # even when an earlier step of the same launch ran an agent.
    executor: str | None = None
    # A session raised instead of returning: it may have changed the checkout.
    interrupted: bool = False


def _on_signal(signum: int, frame: object) -> None:
    raise SystemExit(128 + signum)


def _agent_session(
    cfg: Config, ref: TargetRef, ticket: Ticket, prepared: PreparedAgentLaunch,
    operator: Operator, worker: str, options: LaunchOptions, scope: run_state.TmpScope,
    hard: float | None, wrap: float | None,
) -> AgentSessionResult:
    assist = worker if operator.is_human else None
    if assist or worker != operator.name:
        action = "assisting on owner-held step" if assist else "overriding this session only"
        _report(f"Launch: agent {worker} {action} (operator={operator.name}; ticket routing unchanged)")
    _report(f"Launch: agent {worker} -> {prepared.agent.name} (cli={prepared.agent.cli})")
    _report(f"Launch: found agent CLI at {prepared.cli_path}")
    _echo_launch_iteration(cfg, ref, ticket)
    before = None

    def freeze_state() -> None:
        nonlocal before
        before = _diagnostic_ticket_state(ref)

    try:
        session = spawn_agent_session(
            cfg, ref, ticket, prepared.agent,
            env=run_state.apply_tmp_env(prepared.env, scope),
            actor=options.actor,
            log_message=_launch_log_message(operator.name, worker, prepared.agent.name),
            name=ticket.title or "", discussion=_is_discussion_bootstrap(ref),
            prompt_suffix=_agent_args_prompt_suffix(list(options.args)),
            launch_context=options.launch_context, composed_prompt=prepared.prompt,
            liveness_interval=options.limits.liveness_interval, session_limit=hard,
            wrap_delay=wrap, warn_blackboard=True, assist_agent=assist,
            before_spawn=freeze_state, delegated_run_owner=options.delegated_run_owner,
        )
    except (KeyboardInterrupt, SystemExit):
        if options.exit_unfinished:
            _exit_unfinished_step(cfg, ref, ticket, before)
        raise
    except AgentCliNotFound:
        raise
    except FileNotFoundError as exc:
        raise LaunchBail(2, missing_launch_file_message(exc)) from exc
    _report(f"Launch: agent exited with code {session.exit_code}")
    if isinstance(ref, TaskRef):
        _warn_unsignalled_advance(ref, before, done_signalled=session.done_signalled)
    if options.exit_unfinished and not session.exec_failed:
        _exit_unfinished_step(cfg, ref, ticket, before)
    return session


def _exit_unfinished_step(
    cfg: Config, ref: TargetRef, ticket: Ticket, before: tuple[str | None, str | None] | None,
) -> None:
    """Run the workflow's `exit` when a session ended without a step change.

    A step change already ran it. An agent CLI that quits on Ctrl-C exits
    like any other, so every such ending counts. `run_exit_script` records
    a failure on the ticket.
    """
    if (not isinstance(ref, TaskRef) or before is None or not ref.ticket_path.exists()
            or _diagnostic_ticket_state(ref) != before):
        return
    try:
        run_exit_script(cfg, ref, ticket.workflow, after_transition=False)
    except KeyboardInterrupt as exc:
        raise SystemExit(128 + signal.SIGINT) from exc


def run_ticket(
    cfg: Config, ref: TargetRef, options: LaunchOptions, tmp_scope: run_state.TmpScope,
) -> LaunchResult:
    """Run a step, then follow only successful advances to another step."""
    bootstrap = isinstance(ref, BootstrapRef)
    slug = ref.id_slug
    steps = 0
    entered = after_script = False
    scripts: set[str | None] = set()
    override = options.agent_override
    elapsed = 0.0
    executor = session_kind = None
    in_session = False
    handlers = ExitStack()
    code = 0

    def finish(reason: str, status: int, detail: str = "", cause: BaseException | None = None) -> LaunchResult:
        if after_script and reason in {"refused", "agent-refused"}:
            detail = (f"Cannot continue {slug}: ticket.py left {ticket.step} open, but {detail} "
                      "The deterministic work was kept; no agent was started.")
        return LaunchResult(reason, status, " ".join(detail.splitlines()), session_kind,
                            executor is not None, entered, elapsed, cause, executor, in_session)

    try:
        while True:
            # Recheck from disk after enter and before a same-step agent handoff.
            if failure := exit_failure(cfg, ref):
                return finish("exit-failed", 1, f"Cannot launch {slug}: {failure}")
            ticket = read_ticket(ref)
            changed = False
            if isinstance(ref, TaskRef):
                if not isinstance(ticket.status, str) or ticket.status not in VALID_STATUSES:
                    assert_task_valid(cfg, ref, action="launch", ticket_override=ticket)
                workflow = ticket.workflow
                # A removed workflow must be named even for an undescribed stub.
                if isinstance(workflow, str) and ticket.status not in TERMINAL_STATUSES:
                    load_workflow(cfg, workflow)
                if isinstance(workflow, dict) and workflow.get("git", "main") != "main":
                    _bail(f"Cannot launch {slug}: workflow.git {workflow['git']!r}: {REMOVED_GIT_FIELD_HINT}")
                if "delegate" in ticket.frontmatter:
                    _bail(f"Cannot run {slug} directly: it requires its frozen delegate.")
                ticket, changed = prepared_copy(cfg, ref, ticket)
            role = _explicit_step_role(ticket.current_step())
            if steps and role != "agent":
                override = None
            command_script = bootstrap and script_entry_point(ref) is not None
            operator = None if command_script else _target_operator(cfg, ref, ticket)
            if operator and operator.is_human and not (options.allow_assist and override and not steps):
                if steps:
                    return finish("handoff", 0, f"{slug}: next step hands off to {operator.name}; returning to caller")
                hint = " Pass `--agent <type>` to run one explicit assisting session on this human step." if options.allow_assist else ""
                return finish("handoff", 2, f"Cannot launch {slug}: its current step hands off to the owner "
                              f"({operator.name}), not to an agent.{hint}")
            if operator is None and not command_script:
                _bail(f"Cannot launch {slug}: it has no current step, so there is no operator to route to.")
            script = command_script or (
                not bootstrap and ticket.step not in scripts and script_entry_point(ref, ticket, cfg=cfg) is not None
            )
            if not steps and not entered and not after_script:
                _report(f"Launch: task {slug} (status={ticket.status if not bootstrap else 'n/a'}, "
                        f"operator={_operator_display(cfg, ref, ticket)})", err=command_script)
            if script and not bootstrap:
                if ticket.status == "blocked":
                    return finish("blocked", 2, f"Cannot launch {slug}: its script is blocked. "
                                  f"Answer with `coga unblock {slug} --answer ...`.")
                if options.args and not steps:
                    _bail(f"Cannot pass trailing arguments to {slug}: its ticket.py has lifecycle state, "
                          "and a stateful script takes no launch arguments. Record the input in the ticket instead.")
            if options.max_steps is not None and steps >= options.max_steps:
                return finish("step-limit", 1, f"exceeded {options.max_steps} unattended steps")
            hard, wrap = options.limits.caps(elapsed)
            if options.limits.budget is not None and hard is not None and hard <= 0:
                return finish("budget-spent", 1, f"session limit exhausted, resume with coga launch {slug}")
            if not script:
                if options.agent_refusal:
                    return finish("agent-refused", 0, options.agent_refusal)
                if not interactive_stdio_has_tty():
                    if after_script:
                        _bail("its agent phase requires a TTY (stdin and stdout must both be terminals).")
                    if ticket.status == "blocked":
                        _bail(f"Cannot launch {slug}: it is blocked, and only an interactive launch from a TTY "
                              f"can resume it. Run `coga status --blocked`, then `coga unblock {slug} --answer \"...\"`.")
                    _refuse_tty_launch(ref)
                if ticket.status == "blocked" and not open_blockers(ref.ticket_path):
                    _bail(f"Cannot launch {slug}: it is blocked but has no open blocker asks to resolve.")
                assert operator is not None
                worker = operator.name if override is None else override
                agent = cfg.agent_type(worker)
                if shutil.which(agent.cli) is None:
                    _bail(agent_cli_missing_message(agent.name, agent.cli, agent.cli_source))

            if isinstance(ref, TaskRef) and not entered and not after_script:
                if run_enter_before_step(cfg, ref, ticket.workflow, tmp_scope):
                    entered = True
                    cfg = load_config(cfg.repo_root)
                    continue

            if script:
                env = build_launch_env(cfg, ticket.secrets)
            else:
                prepared = prepare_agent_launch(
                    cfg, ref, ticket, worker, launch_context=options.launch_context,
                    discussion=_is_discussion_bootstrap(ref),
                )
            if isinstance(ref, TaskRef):
                commit_launch_preparation(cfg, ref, ticket, changed, options.actor)

            before_step = ticket.step
            session = None
            code = 0
            if script:
                scripts.add(ticket.step)
                phase = run_script_phase(
                    cfg, ref, ticket, stateless=bootstrap, args=options.args if bootstrap else (),
                    failure_important=options.failure_important, tmp_scope=tmp_scope, env=env,
                )
                if phase.ran:
                    executor = "script"
                code = phase.exit_code
            else:
                if options.handle_signals and session_kind is None:
                    for sig in (signal.SIGINT, signal.SIGTERM):
                        handlers.callback(signal.signal, sig, signal.getsignal(sig))
                        signal.signal(sig, _on_signal)
                prior = open_blockers(ref.ticket_path) if not bootstrap else []
                if ticket.status == "blocked":
                    _report(f"Launch: {slug} is blocked — resuming interactively to resolve the open asks.")
                in_session = True
                session = _agent_session(cfg, ref, ticket, prepared, operator, worker, options, tmp_scope, hard, wrap)
                in_session = False
                executor = "agent"
                after_script = False
                elapsed += session.elapsed_seconds
                session_kind, code = session.termination_kind, session.exit_code
                if session.exec_failed:
                    return finish("exec-failed", code, f"agent could not start (exited with code {code})")

            # One precedence order for both executors. A stronger reason
            # never replaces a failing child's exit code with success.
            if failure := exit_failure(cfg, ref):
                return finish("exit-failed", code or 1, f"{failure} Stopping before the next step.")
            if not bootstrap:
                if not ref.ticket_path.exists():
                    return finish("gone", code, f"task removed by {executor}")
                # A failed script already read this exact path for its notification.
                try:
                    after = phase.ticket if script and code else read_ticket(ref)
                except (TicketError, OSError, UnicodeError) as exc:
                    return finish("refused", code or 2, f"unreadable ticket: {exc}", exc)
                if after is not None and after.status == "blocked":
                    asks = open_blockers(ref.ticket_path)
                    failed_session = session and (code or session_kind == "timeout")
                    if not failed_session or any(ask not in prior for ask in asks):
                        return finish("blocked", code, "; ".join(ask.reason for ask in asks) or "blocked")
            if session and session_kind == "timeout":
                return finish("timeout", code, session.termination_reason or "liveness limit reached without a done signal")
            if code:
                if script:
                    return finish("script-failed", code, last_line(phase.stderr_tail or ""))
                return finish("crashed", code, f"agent exited with code {code}")
            if bootstrap:
                if session and session_kind != "done":
                    return finish("ended", 0, f"{slug} ended without its done signal ({session_kind})")
                return finish("done", 0)
            if not isinstance(after.status, str) or after.status not in VALID_STATUSES:
                _bail(f"{slug}: invalid status {after.status!r}")
            if after.status != "active":
                return finish(after.status, 0, f"{slug}: task is {after.status}")
            if after.step != before_step:
                steps += 1
                entered = after_script = False
                if role != "agent":
                    override = None
            elif script:
                after_script = True
            else:
                return finish("unchanged", 0, f"{slug}: still on {after.step}; stopping")
            if script:
                # Reload only for a handoff. A broken config cannot mask an exit failure.
                cfg = load_config(cfg.repo_root)
    except AgentCliNotFound as exc:
        in_session = False
        missing = agent_cli_missing_message(agent.name, agent.cli, agent.cli_source)
        return finish("exec-failed", 2, f"Failed to spawn agent: {missing}", exc)
    except StepScriptError as exc:
        return finish("enter-failed", exc.code or 1, f"Cannot start {slug} step {ticket.step}: {exc}; the step did not run.", exc)
    except LAUNCH_PREP_ERRORS as exc:
        return finish("refused", code or 2, refusal_message(slug, exc), exc)
    except LaunchBail as exc:
        return finish("refused", code or exc.code, exc.reason, exc)
    except (AgentPreparationError, ComposeError, ConfigError, SecretError, OperatorResolutionError,
            TaskValidationError, TaskFileError, TicketError, TaskNotFoundError, ValueError, OSError) as exc:
        return finish("refused", code or 2, str(exc), exc)
    finally:
        handlers.close()


def commit_launch_preparation(
    cfg: Config, ref: TaskRef, ticket: Ticket, changed: bool, actor: str,
) -> None:
    """Validate the prospective ticket and persist only a real preparation."""
    assert_task_valid(cfg, ref, action="launch", ticket_override=ticket)
    if changed:
        ticket.write(ref.ticket_path)
        append_log(cfg, ref.id_slug, actor, preparation_log_message(ticket))


def launch_exit_status(exc: SystemExit | NotificationExit) -> int:
    """The process status an exit-shaped exception stands for."""
    code = exc.code if isinstance(exc, SystemExit) else exc.exit_code
    return code if isinstance(code, int) else (0 if code is None else 1)


@contextmanager
def _launch_error_boundary() -> Iterator[None]:
    """Translate signals and exit-shaped failures after internal cleanup."""
    try:
        yield
    except (TaskValidationError, run_state.RunStateError) as exc:
        raise LaunchBail(2, str(exc)) from exc
    except (SystemExit, NotificationExit) as exc:
        code = getattr(exc, "code", None)
        raise LaunchBail(launch_exit_status(exc), code if isinstance(code, str) else "") from exc


def _plain_report(message: str, *, fg: str | None = None, err: bool = False,
                  bold: bool = False) -> None:
    print(message, file=sys.stderr if err else sys.stdout)


_REPORTER: ContextVar[Callable[..., None]] = ContextVar("launch_reporter", default=_plain_report)


@contextmanager
def launch_reporting(reporter: Callable[..., None]) -> Iterator[None]:
    """Select presentation for this call without making results depend on it."""
    token = _REPORTER.set(reporter)
    try:
        yield
    finally:
        _REPORTER.reset(token)


def _report(message: str, *, fg: str | None = None, err: bool = False,
            bold: bool = False) -> None:
    _REPORTER.get()(message, fg=fg, err=err, bold=bold)


DISCUSSION_BOOTSTRAP_TICKETS = frozenset({"bootstrap/orient"})
DEFAULT_DISCUSSION_TEMPLATES = {
    "claude": "--append-system-prompt {prompt}",
    "codex": "-c developer_instructions={prompt}",
}


def _onboarding_missing_message() -> str:
    """Explain a missing onboarding ticket without claiming why the ticket is gone."""
    return (
        f"The {ONBOARDING_TASK!r} onboarding ticket is not in this repo, so "
        f"`coga launch {ONBOARDING_TASK}` has nothing to launch. "
        "`coga init` seeds it only on an "
        "empty repo (no project content beyond a stock README, LICENSE, "
        "or .gitattributes), so it was either skipped at init or removed "
        'since. Author tasks with `coga ticket "<title>"` instead.'
    )


def _target(task: str) -> tuple[Config, TargetRef]:
    try:
        cfg = load_config()
        return cfg, resolve_target(cfg, task)
    except TaskNotFoundError as exc:
        if task == ONBOARDING_TASK and not any(t.id_slug.startswith(task) for t in list_tasks(cfg)):
            _bail(f"{exc}\n{_onboarding_missing_message()}")
        _bail(str(exc))
    except ConfigError as exc:
        _bail(str(exc))


@_launch_error_boundary()
def read_only_launch(task: str, args: list[str] | None = None) -> LaunchResult:
    """Dispatch a stateless reader without session setup or a scratch sweep."""
    try:
        cfg = load_config(require_user=False)
        ref = resolve_target(cfg, task)
        if not isinstance(ref, BootstrapRef) or script_entry_point(ref) is None:
            _bail("--read-only requires a bootstrap target with an exact ticket.py entry.")
        ticket = read_ticket(ref)
        with run_state.launch_tmp_scope(cfg, sweep=False) as scope:
            result = run_script_phase(
                cfg, ref, ticket, stateless=True, read_only=True, args=args or (), tmp_scope=scope,
            )
    except (ConfigError, tomllib.TOMLDecodeError, TaskNotFoundError, TicketError, SecretError, OSError) as exc:
        _bail(str(exc))
    return LaunchResult("script-failed" if result.exit_code else "done", result.exit_code,
                        launched=True, executor="script")


def _reject_delegate_args(ref: TaskRef) -> None:
    _bail(f"Cannot pass trailing arguments to delegated period {ref.id_slug}; "
          "its frozen target owns a fixed command.")


@_launch_error_boundary()
def prompt_report(task: str, args: list[str] | None = None, agent_override: str | None = None) -> LaunchResult:
    """Compose only. Even a delegated report runs no hook or ticket code."""
    from coga.recurring import RecurringError, assert_frozen_delegation, frozen_task_delegate, resolve_agent_delegate

    cfg, ref = _target(task)
    try:
        ticket = read_ticket(ref)
        if isinstance(ref, TaskRef):
            if "delegate" in ticket.frontmatter:
                if args:
                    _reject_delegate_args(ref)
                delegate = frozen_task_delegate(ref, ticket)
                assert delegate is not None
                assert_frozen_delegation(ref, ticket, require_step=False)
                ref = resolve_agent_delegate(cfg, delegate)
                ticket = read_ticket(ref)
            elif isinstance(ticket.workflow, str) and ticket.status not in TERMINAL_STATUSES:
                load_workflow(cfg, ticket.workflow)
        if script_entry_point(ref, ticket, cfg=cfg) is not None:
            _bail(f"Cannot report an agent prompt for {ref.id_slug}: ticket.py runs before "
                  "composition and may complete the step. --prompt-report does not execute ticket code.")
        if agent_override is not None:
            cfg.agent_type(agent_override)
        composition = compose_prompt_report(cfg, ref, ticket, launch_context="attended")
    except (RecurringError, ComposeError, TaskFileError, TicketError, ConfigError, WorkflowError, OSError, ValueError) as exc:
        _bail(str(exc))
    _report(_format_prompt_report(ref.id_slug, composition))
    _report_warnings(ref)
    return LaunchResult()


def _report_warnings(ref: TargetRef) -> None:
    for check in (blackboard_size_warning, uncomposed_sections_warning):
        if warning := check(ref.ticket_path):
            _report(f"Warning: {warning}", fg="yellow", err=True)


@_launch_error_boundary()
def launch(
    task: str, args: list[str] | None = None, agent_override: str | None = None,
    liveness_interval: float | None = None, session_limit: float | None = None,
    script_failure_important: bool = False,
) -> LaunchResult:
    """Admit an attended launch and translate its stop into the CLI contract."""
    from coga.argv import help_requested
    from coga.launch_script import run_bootstrap_script_help

    if task.startswith("bootstrap/") and help_requested(args or ()):
        code = run_bootstrap_script_help(task, args or ())
        if code is not None:
            return LaunchResult(exit_code=code)
    cfg, ref = _target(task)
    options = LaunchOptions(
        args=tuple(args or ()), agent_override=agent_override, allow_assist=True,
        actor=f"human:{cfg.current_user}", limits=LaunchLimits(liveness_interval, session_limit),
        failure_important=script_failure_important, handle_signals=True,
        exit_unfinished=True,
    )
    delegated = False
    if isinstance(ref, TaskRef):
        from coga.session import owns_session

        if ref.directory == "recurring":
            from coga.recurring_runner import recurring_owner_refusal

            if refusal := recurring_owner_refusal(cfg):
                _bail(refusal)
        # Temporary format migration for outermost ordinary launches only.
        if owns_session():
            from coga.format_bridge import admit

            code = admit(cfg, sweep=False)
            if code is not None:
                raise LaunchBail(code)
        try:
            delegated = "delegate" in read_ticket(ref).frontmatter
        except (TicketError, OSError) as exc:
            _bail(str(exc))
        if delegated and args:
            _reject_delegate_args(ref)

    with run_state.launch_tmp_scope(cfg) as scope:
        if delegated:
            from coga.recurring_runner import run_delegated_task

            result = run_delegated_task(cfg, ref, options, scope)
        else:
            result = run_ticket(cfg, ref, options, scope)
    if result.exit_code:
        if result.reason == "script-failed" or (result.reason == "gone" and result.executor == "script"):
            _report(f"Script exited with {result.exit_code}.", fg="yellow", err=True)
        if result.reason == "timeout":
            _report(f"Agent timed out: {result.detail} — exit {result.exit_code}.", fg="yellow", err=True)
            raise LaunchBail(result.exit_code)
        raise LaunchBail(result.exit_code, result.detail, script_failed=result.reason == "script-failed")
    if result.reason == "blocked":
        _report(f"{ref.id_slug}: task status is 'blocked'")
    elif result.detail:
        _report(result.detail)
    return result


@_launch_error_boundary()
def launch_recurring_period(
    task: str, *, agent_override: str | None, liveness_interval: float | None,
    session_limit: float | None, launch_context: LaunchContext,
    agent_spawn_refusal: str | None = None,
) -> LaunchResult:
    """Run a period already admitted by recurring, without owner assists."""
    cfg, ref = _target(task)
    options = LaunchOptions(
        agent_override=agent_override, launch_context=launch_context, actor=f"human:{cfg.current_user}",
        limits=LaunchLimits(liveness_interval, session_limit), agent_refusal=agent_spawn_refusal,
        failure_important=True, handle_signals=True,
    )
    with run_state.launch_tmp_scope(cfg) as scope:
        result = run_ticket(cfg, ref, options, scope)
    if result.detail:
        _report(result.detail, err=True)
    return result


def _target_operator(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket,
) -> Operator | None:
    """The operator a launch should route to, for any launch target.

    A `BootstrapRef` is stateless: it has no workflow and no lifecycle, so its
    operator is simply its own explicit main-agent choice, or the configured
    default. Ordinary tasks derive theirs from the frozen workflow step.

    Raises `OperatorResolutionError`; callers turn that into a refusal *before*
    dispatch rather than guessing an agent.
    """
    if isinstance(ref, BootstrapRef):
        return Operator(
            "agent",
            resolve_main_agent(
                cfg,
                ticket.agent,
                task_label=ref.id_slug,
                allow_prospective_default=True,
            ),
        )
    return resolve_operator(cfg, ref, ticket, allow_prospective_default=True)


def _operator_display(cfg: Config, ref: TargetRef, ticket: Ticket) -> str:
    """A never-raising operator label for a launch banner."""
    try:
        operator = _target_operator(cfg, ref, ticket)
    except OperatorResolutionError:
        return "unresolved"
    return operator.name if operator is not None else "none"


def _explicit_step_role(step: dict | None) -> str | None:
    """The role a step *declares*, or None when it omits one.

    An omitted role still routes — it inherits the nearest preceding
    declaration — but an inherited `agent` role deliberately does not extend a
    `--agent` override's propagation, which is scoped to explicitly declared
    agent steps.
    """
    return step.get("assignee") if isinstance(step, dict) else None


def preparation_log_message(ticket: Ticket) -> str:
    """The audit line for a launch preparation write."""
    wf = ticket.workflow
    name = wf.get("name") if isinstance(wf, dict) else None
    workflow = f"workflow {name} frozen" if name else "workflow frozen"
    return f"prepared for launch ({workflow}, step {ticket.step}, agent {ticket.agent})"


def _diagnostic_ticket_state(
    ref: TargetRef,
) -> tuple[str | None, str | None] | None:
    """Best-effort `(status, step)` for the unsignalled-advance diagnostic.

    None when the ticket is missing or unreadable: the diagnostic is advisory
    and must never change a launch's result, so expected read, parse, and
    validation failures mean "no observation" rather than an error.
    """
    try:
        ticket = read_ticket(ref)
    except (OSError, UnicodeError, TaskFileError, TicketError):
        return None
    return ticket.status, ticket.step


def _warn_unsignalled_advance(
    ref: TargetRef,
    before: tuple[str | None, str | None] | None,
    *,
    done_signalled: bool,
) -> None:
    """Print the yellow advisory when the ticket moved without a done signal."""
    if before is None:
        return
    warning = unsignalled_advance_warning(
        ref.id_slug,
        before,
        _diagnostic_ticket_state(ref),
        done_signalled=done_signalled,
    )
    if warning:
        _report(warning, fg='yellow', err=True)


def _agent_args_prompt_suffix(args: list[str]) -> str:
    """Render one launch invocation's positional args as prompt input.

    JSON preserves argument boundaries (including whitespace and newlines),
    and an indented code block cannot be closed by an argument containing a
    Markdown fence. This remains an ephemeral suffix rather than a durable
    compose layer because launch arguments are invocation state, not ticket
    state.
    """
    if not args:
        return ""
    encoded = json.dumps(args, ensure_ascii=False)
    return (
        "\n\n## Launch arguments\n\n"
        "The operator supplied these positional arguments to this launch, in "
        "order. Treat the JSON array as inputs to the launch target and "
        "preserve each value's boundary:\n\n"
        f"    {encoded}\n"
    )


# Linux caps a single execve() argument at MAX_ARG_STRLEN (32 pages =
# 131072 bytes). A composed prompt at or over it makes the PTY child's
# execvp fail with E2BIG before the agent ever starts. Stay under with
# headroom for a discussion template's text wrapped around `{prompt}`.
_MAX_PROMPT_ARG_BYTES = 120_000


def _argv_prompt(
    prompt: str, prompt_file: Path, marker_line: str = ""
) -> str:
    """The prompt as it rides argv: verbatim, or a file pointer when oversized.

    The prompt file is already on disk (written before the argv is built) and
    is only removed after the session ends, so the pointer stays valid for the
    agent's whole run. Same content, one indirection — the alternative is a
    guaranteed E2BIG exec failure. The pointer repeats the launch marker line
    so usage capture can still find it in the transcript's own message.
    """
    if len(prompt.encode()) <= _MAX_PROMPT_ARG_BYTES:
        return prompt
    return _prompt_pointer(prompt_file, marker_line)


def _prompt_pointer(
    prompt_file: Path, marker_line: str = "", *, separator: str = "\n"
) -> str:
    """The file-pointer message, repeating the launch marker on its own line.

    A Windows .cmd/.bat agent cannot receive raw CR/LF intact, so its pointer
    uses U+2028 LINE SEPARATOR instead. ``str.splitlines`` (usage capture's
    exact-line marker match) treats both as line boundaries.
    """
    pointer = (
        f"Read the file {prompt_file} in full before doing anything else — "
        "its contents are your complete composed Coga prompt, too large to "
        "pass as a command-line argument. Follow it exactly as if it had "
        "been given to you as this message."
    )
    if not marker_line:
        return pointer
    return f"{pointer}{separator}{separator}{marker_line}{separator}"


_BATCH_POINTER_SEPARATOR = "\u2028"


class AgentCommandRefused(ComposeError):
    """The final agent command cannot be represented on native Windows."""


def _plan_windows_agent_command(
    agent,
    *,
    env: Mapping[str, str],
    prompt: str | None,
    prompt_file: Path,
    marker_line: str,
    name: str = "",
    discussion: bool = False,
    session_id: str | None = None,
    kickoff: str | None = None,
):
    """Plan the Windows argv (full prompt or pointer) from serialized size."""
    from coga import repl_supervisor_nt

    def parts_for(prompt_arg: str) -> list[tuple[str, str]]:
        return _agent_command_parts(
            agent, prompt_arg, name=name, discussion=discussion,
            session_id=session_id, kickoff=kickoff,
        )

    try:
        return repl_supervisor_nt.plan_agent_command(
            parts_for,
            prompt=prompt,
            pointer_for=lambda batch: _prompt_pointer(
                prompt_file,
                marker_line,
                separator=_BATCH_POINTER_SEPARATOR if batch else "\n",
            ),
            env=env,
        )
    except repl_supervisor_nt.CommandRefused as exc:
        raise AgentCommandRefused(
            f"Cannot start agent {agent.name}: {exc}"
        ) from exc


def agent_command_refusal(
    agent,
    *,
    env: Mapping[str, str],
    ref: TargetRef,
    name: str = "",
    discussion: bool = False,
    kickoff: str | None = None,
) -> str | None:
    """Windows preflight: why this agent's command cannot be built, else None.

    Plans the pointer form, the smallest command a launch can use, before
    launch preparation, ticket creation or queue admission. The placeholder prompt
    path and marker have the real ones' width. A missing CLI is left to the
    caller's own CLI check. POSIX always returns None.
    """
    if os.name != "nt":
        return None
    placeholder = Path(oscompat.system_tmpdir()) / (
        f"coga-{ref.id_slug.replace('/', '-')}-XXXXXXXX.md"
    )
    try:
        _plan_windows_agent_command(
            agent,
            env=env,
            prompt=None,
            prompt_file=placeholder,
            marker_line=usage_tracking.launch_marker_line(str(UUID(int=0))),
            name=name,
            discussion=discussion,
            session_id=str(UUID(int=0)) if agent.session_id_flag else None,
            kickoff=kickoff,
        )
    except AgentCliNotFound:
        return None
    except AgentCommandRefused as exc:
        return str(exc)
    return None


def require_representable_agent_command(agent, **kwargs) -> None:
    """Convert an ``agent_command_refusal`` result into an exit-2 refusal."""
    refusal = agent_command_refusal(agent, **kwargs)
    if refusal is not None:
        _bail(refusal)


class AgentPreparationError(Exception):
    """Readiness refusal before a caller writes startup state."""

    def __init__(self, reason: str, *, command_refused: bool = False) -> None:
        super().__init__(reason)
        self.command_refused = command_refused


class PreparedAgentLaunch(NamedTuple):
    """One fresh readiness pass; never retained across a ticket write/reload."""

    agent: AgentType
    prompt: str
    env: dict[str, str]
    cli_path: str


def prepare_agent_launch(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket,
    launch_agent: str,
    *,
    launch_context: LaunchContext = "attended",
    discussion: bool = False,
) -> PreparedAgentLaunch:
    """Preflight the exact prospective prompt and supervised environment."""
    try:
        agent = cfg.agent_type(launch_agent)
        cli_path = shutil.which(agent.cli)
        if cli_path is None:
            raise AgentPreparationError(
                agent_cli_missing_message(agent.name, agent.cli, agent.cli_source)
            )
        prompt = compose_prompt(cfg, ref, ticket, launch_context=launch_context)
        env = build_supervised_step_env(
            build_launch_env(cfg, ticket.secrets), task_path=ref.path, step=ticket.step, agent=launch_agent,
        )
    except FileNotFoundError as exc:
        raise AgentPreparationError(missing_launch_file_message(exc)) from exc
    except (ConfigError, ComposeError, SecretError) as exc:
        raise AgentPreparationError(str(exc)) from exc
    refusal = agent_command_refusal(
        agent, env=env, ref=ref, name=ticket.title or "",
        discussion=discussion,
    )
    if refusal is not None:
        raise AgentPreparationError(refusal, command_refused=True)
    return PreparedAgentLaunch(agent, prompt, env, cli_path)


def build_agent_command(
    agent,
    prompt: str,
    *,
    name: str = "",
    discussion: bool = False,
    session_id: str | None = None,
    kickoff: str | None = None,
) -> list[str]:
    """Build the argv for spawning the agent.

    Default shape: `<cli> <launch_args...> <prompt>` — agent opens its REPL
    with the prompt as the first user message. A configured `prompt_flag`
    precedes that message. The agent's `launch_args`
    tokens (shlex-split, empty by default) follow `<cli>` in both this and
    the discussion shape, so launch-mode flags such as Codex's `--no-daemon`
    apply to every interactive spawn.

    When the agent declares `name_flag` and a non-empty `name` is passed,
    `<name_flag> <name>` is inserted right after the CLI so the spawned
    session carries the ticket title in its picker / window title. Skipped
    in `discussion` mode so the human's first ask names the session.

    `session_id` uses the agent's `session_id_flag`, when configured, to pin a
    transcript id.

    `discussion=True` (used for human discussion sessions like `coga chat`
    and `coga ticket`) routes the prompt through the agent's
    `discussion = "..."` template in `coga.toml` so it lands as
    system/developer context instead of as the first user message. The agent
    opens with no user message, letting the human's first ask set the session
    title. Uses configured `agent.discussion`, then built-in templates for
    known `claude` / `codex` CLIs, then falls back to the default shape.

    `kickoff` is the first user turn of a greet-first session. After a
    discussion template it is its own message (behind `prompt_flag`, if set).
    Otherwise the prompt already is the first message, and a CLI cannot be
    assumed to accept two, so the kickoff joins the end of the prompt. The
    prompt must end with a line separator for the kickoff to get its own line;
    `spawn_agent_session` and `_prompt_pointer` guarantee that.
    """
    return [
        token
        for token, _ in _agent_command_parts(
            agent, prompt, name=name, discussion=discussion,
            session_id=session_id, kickoff=kickoff,
        )
    ]


def _agent_command_parts(
    agent,
    prompt: str,
    *,
    name: str = "",
    discussion: bool = False,
    session_id: str | None = None,
    kickoff: str | None = None,
) -> list[tuple[str, str]]:
    """``build_agent_command``'s argv with each token's role.

    The only place that positions the prompt and the kickoff, on every
    platform. Roles name an argument in a refusal without printing its value.
    """
    cli = [(agent.cli, "agent CLI")]
    launch_args = [(tok, "launch option") for tok in shlex.split(agent.launch_args)]
    prompt_flag = [(tok, "prompt flag") for tok in shlex.split(agent.prompt_flag)]
    discussion_template = _discussion_template(agent) if discussion else ""
    if discussion_template:
        tokens = [
            (tok.replace("{prompt}", prompt), "discussion token")
            for tok in shlex.split(discussion_template)
        ]
        first_turn = [*prompt_flag, (kickoff, "kickoff")] if kickoff else []
        return [*cli, *launch_args, *tokens, *first_turn]
    name_args: list[tuple[str, str]] = []
    if name and agent.name_flag:
        name_args = [(tok, "title") for tok in [*shlex.split(agent.name_flag), name]]
    session_id_args: list[tuple[str, str]] = []
    if session_id and agent.session_id_flag:
        session_id_args = [
            (tok, "session ID")
            for tok in [*shlex.split(agent.session_id_flag), session_id]
        ]
    return [
        *cli,
        *launch_args,
        *name_args,
        *session_id_args,
        *prompt_flag,
        (prompt + (kickoff or ""), "prompt"),
    ]


class AgentSessionResult(NamedTuple):
    exit_code: int
    termination_kind: str
    termination_reason: str | None = None
    # Whether the supervisor observed a matching done signal, independent of
    # `termination_kind` (a signal followed by a crash is still a `crash`).
    # False also means "no sentinel channel"; see `ReplOutcome`.
    done_signalled: bool = False
    exec_failed: bool = False
    elapsed_seconds: float = 0.0


def missing_launch_file_message(exc: FileNotFoundError) -> str:
    """Report a pre-spawn `FileNotFoundError` as the missing file it is.

    `spawn_agent_session` composes the prompt and writes it to disk before its
    executable boundary (ordinary launches also append their audit there), so
    a `FileNotFoundError` escaping it is far more often a missing prompt layer
    than a missing agent CLI — and blaming the CLI sends the operator to debug
    a `cli` setting that is fine. Name the path instead; `AgentCliNotFound`
    carries the genuine CLI case.
    """
    missing = exc.filename or "a file it needed"
    detail = exc.strerror or str(exc)
    return (
        f"Launch failed before the agent started: {missing} ({detail}). "
        "This is a file the launch had to read or write — a prompt layer "
        "(resource, context, ticket) or the prompt destination — not the agent "
        "CLI."
    )


def _wrap_request(slug: str, *, bootstrap: bool, scripted: bool, assist: str | None) -> str:
    start = "Coga session limit approaching. Stop new work. "
    if bootstrap:
        return (
            start + "Give a final progress report. Only if finished, follow the target's "
            "declared completion action. Otherwise withhold done and wait for timeout."
        )
    resume = f"coga launch {slug}"
    if assist:
        resume += f" --agent {assist}"
    if scripted:
        resume = f"coga unblock {slug} --answer 'resume' && {resume}"
        start += "Warn that resuming can rerun the script. "
    return (
        start + "Write a blackboard handoff with what ran, what remains, what is still "
        f"running and its PID, and how to resume with {resume}. Detach only jobs that "
        f'must survive. Then run coga block --task {slug} --reason "session limit: resume with {resume}".'
    )


def _usage_user(
    cfg: Config,
    ref: TaskRef | BootstrapRef,
    ticket: Ticket,
    *,
    launch_context: LaunchContext,
    authoring: bool,
    delegated_run_owner: str | None,
) -> str:
    """The person a session's usage is attributed to; first match wins.

    A recurring run belongs to its owner even when launched by hand, where
    `launch_context` is `attended`. `delegated_run_owner` is None unless the
    session is a delegated run. An empty owner falls back to the configured user.
    """
    if delegated_run_owner is not None:
        return delegated_run_owner or cfg.current_user
    if authoring:
        return cfg.current_user
    recurring = isinstance(ref, TaskRef) and ref.directory == "recurring"
    if launch_context == "attended" and not recurring:
        return cfg.current_user
    return ticket.owner or cfg.current_user


def spawn_agent_session(
    cfg: Config,
    ref: TaskRef | BootstrapRef,
    ticket: Ticket,
    agent,
    *,
    env,
    actor: str,
    log_message: str,
    name: str = "",
    discussion: bool = False,
    kickoff: str | None = None,
    prompt_suffix: str = "",
    launch_context: LaunchContext = "attended",
    liveness_interval: float | None = None,
    session_limit: float | None = None,
    wrap_delay: float | None = None,
    label: str = "Launch",
    warn_blackboard: bool = False,
    assist_agent: str | None = None,
    before_spawn: Callable[[], None] | None = None,
    secrets_are_scoped: bool = True,
    stateless_identity: tuple[str, str] | None = None,
    include_blocker_preamble: bool = True,
    composed_prompt: str | None = None,
    delegated_run_owner: str | None = None,
) -> AgentSessionResult:
    """Spawn one agent process once.

    This is the shared single-shot body beneath `coga launch`'s supervisor
    chain: compose prompt, write prompt file, build argv, log, spawn under the
    PTY watcher for interactive REPLs, and remove the temp prompt file.

    Per-caller differences are arguments here, not forked command code:
    `env` carries the secrets policy (`coga launch` passes a launch env;
    authoring passes a scrubbed process env with no Coga secret injection),
    `discussion` selects discussion-prompt argv, and `kickoff` adds an
    optional first user turn such as the `coga ticket` greet-first "Begin".
    `stateless_identity` lets an authoring surface compose against a real task
    while recording the agent interaction under its bootstrap identity and
    title, with no workflow step. `launch_context` selects the one composed
    session-conduct layer and defaults to `"attended"`, so a caller that is
    not draining a queue gets the ask-a-present-human contract; `prompt_suffix`
    is left for genuinely appended invocation input such as
    `## Launch arguments`, never for conduct.
    `include_blocker_preamble` is disabled only for guided authoring: the
    resolve-or-re-block directive belongs to task execution, while an authoring
    session must leave a blocked ticket and its open asks intact.
    `composed_prompt` carries the preflighted prompt. `assist_agent` gives lifecycle commands their audit attribution.
    `delegated_run_owner` is set only for a delegated recurring run (see
    `_usage_user`).
    """
    # A nested launch inherits its parent's process environment. Re-derive the
    # task metadata at this last shared boundary so an agent identifies the
    # task it is actually running. `apply_task_env` copies first, so
    # caller-owned environments remain unchanged and unrelated parent values
    # still pass through — but it clears the whole task namespace before
    # rewriting it, so a variable this target does not export (a stateless
    # bootstrap ticket's absent `COGA_TASK_BLACKBOARD`) cannot survive by
    # inheritance.
    env = apply_task_env(env, cfg, ref, ticket)
    if assist_agent is not None:
        env[ASSIST_AGENT_ENV] = assist_agent

    if warn_blackboard:
        _report_warnings(ref)

    if composed_prompt is None:
        _report(f"{label}: composing prompt")
        prompt = compose_prompt(
            cfg,
            ref,
            ticket,
            include_blocker_preamble=include_blocker_preamble,
            launch_context=launch_context,
        )
    else:
        _report(f"{label}: using preflighted prompt")
        prompt = composed_prompt
    if prompt_suffix:
        prompt = f"{prompt}{prompt_suffix}"
    bootstrap = isinstance(ref, BootstrapRef) or stateless_identity is not None
    wrap_request = _wrap_request(
        ref.id_slug, bootstrap=bootstrap, assist=assist_agent,
        scripted=bool(session_limit and not bootstrap and script_entry_point(ref, ticket, cfg=cfg)),
    )
    if wrap_delay is not None and wrap_delay <= 0:
        prompt += "\n\n## Session limit\n\nOverride all work instructions above. " + wrap_request
    # A per-launch marker, last so everything before it stays a stable prompt
    # cache prefix. Usage capture uses it to pick this launch's transcript
    # when concurrent sessions share the cwd.
    launch_marker = str(uuid4())
    marker_line = usage_tracking.launch_marker_line(launch_marker)
    prompt = prompt.rstrip("\n") + f"\n\n{marker_line}\n"
    prompt_file = write_prompt_file(prompt, ref)
    _report(
        f"{label}: prompt written to {prompt_file} "
        f"({len(prompt)} chars)"
    )
    usage_session_id = (
        str(uuid4()) if agent.session_id_flag else None
    )
    windows_plan = None
    if os.name == "nt":
        # Windows budgets the complete serialized command, not one argument:
        # plan after every token (title, session id, kickoff) is known.
        try:
            windows_plan = _plan_windows_agent_command(
                agent,
                env=env,
                prompt=prompt,
                prompt_file=prompt_file,
                marker_line=marker_line,
                name=name,
                discussion=discussion,
                session_id=usage_session_id,
                kickoff=kickoff,
            )
        except BaseException:
            prompt_file.unlink(missing_ok=True)
            raise
        prompt_arg = windows_plan.prompt_arg
        if windows_plan.prompt_in_file:
            _report(
                f"{label}: the Windows command line cannot carry the prompt "
                f"— the agent will read it from {prompt_file}"
            )
    else:
        prompt_arg = _argv_prompt(prompt, prompt_file, marker_line)
        if prompt_arg is not prompt:
            _report(
                f"{label}: prompt exceeds the {_MAX_PROMPT_ARG_BYTES}-byte "
                f"single-argument limit — the agent will read it from "
                f"{prompt_file}"
            )

    usage_provider = usage_tracking.parser_key_for_cli(agent.cli)
    usage_pre_existing = usage_tracking.snapshot_session_files(usage_provider)
    usage_secret_values = _configured_secret_values(
        ticket, env, secrets_are_scoped=secrets_are_scoped
    )
    excluded_user_texts = tuple(
        dict.fromkeys(text for text in (prompt, prompt_arg, kickoff) if text)
    )
    usage_cwd = Path.cwd().resolve()
    usage_window_start = datetime.now(timezone.utc)
    spawn_started = False
    outcome_status: usage_tracking.OutcomeStatus = "unknown"
    outcome: ReplOutcome | None = None
    injected: list[str] = []
    output_tail = OutputTail()
    failure_exception: str | None = None

    try:
        if windows_plan is not None:
            cmd = list(windows_plan.argv)
        else:
            cmd = build_agent_command(
                agent,
                prompt_arg,
                name=name,
                discussion=discussion,
                session_id=usage_session_id,
                kickoff=kickoff,
            )
        _report(
            f"{label}: command: "
            f"{_format_agent_command_for_console(cmd, prompt)}"
        )

        append_log(cfg, ref.id_slug, actor, log_message)

        if name and sys.stdout.isatty():
            sys.stdout.write(f"\033]2;{name}\007")
            sys.stdout.flush()

        if before_spawn is not None:
            before_spawn()

        spawn_started = True
        # Agent CLIs (`claude`, `codex`) don't exit on their own. Run through a
        # PTY watcher so an agent that writes the session-done sentinel after
        # `coga bump` / `coga mark done` / `coga mark canceled` / `coga block`
        # releases the REPL.
        # Scope the sentinel by the task's `id_slug`, the identifier `bump` /
        # `mark` / `block` write. It must be the slug, not `ref.path.resolve()`:
        # a path-scoped marker only matches when the agent's `coga bump` ran
        # from the same checkout — a bump from a peer agent's separate clone
        # (or any other checkout of the repo) writes a different path, the
        # poll never matches, and the REPL hangs. The slug is the same from
        # any checkout, so teardown fires regardless of the bump's cwd.
        outcome = run_with_done_marker(
            cmd,
            env,
            session_id=ref.id_slug,
            terminal_status=(
                _terminal_status_probe(cfg, ref, ticket)
                if stateless_identity is None else None
            ),
            liveness_interval=liveness_interval,
            session_limit=session_limit,
            wrap_delay=wrap_delay, wrap_request=wrap_request, bootstrap=bootstrap,
            secret_values=usage_secret_values, injected=injected,
            output_tail=output_tail,
        )
        outcome_status = _session_outcome_status(outcome)
        if outcome.kind == "timeout" and outcome.reason:
            append_log(cfg, ref.id_slug, actor, f"Agent timed out: {outcome.reason}")
        return AgentSessionResult(
            outcome.exit_code,
            outcome.kind,
            outcome.reason,
            outcome.done_signalled,
            outcome.exec_failed,
            outcome.elapsed_seconds,
        )
    except KeyboardInterrupt:
        outcome_status = "interrupted"
        raise
    except AgentCliNotFound:
        spawn_started = False
        raise
    except BaseException as exc:
        outcome_status = "failed"
        failure_exception = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        usage_window_end = datetime.now(timezone.utc)
        if spawn_started:
            stateless_session = stateless_identity is not None or isinstance(
                ref, BootstrapRef
            )
            session_slug = (
                stateless_identity[0] if stateless_identity else ref.id_slug
            )
            session_title = (
                stateless_identity[1]
                if stateless_identity
                else ticket.title or ""
            )
            usage_tracking.capture_session(
                cfg=cfg,
                title=session_title,
                slug=session_slug,
                step=None if stateless_session else _current_step_name(ticket),
                agent=agent.name,
                cli=agent.cli,
                cwd=usage_cwd,
                session_id=usage_session_id,
                pre_existing=usage_pre_existing,
                window_start=usage_window_start,
                window_end=usage_window_end,
                excluded_user_texts=(*excluded_user_texts, *injected),
                secret_values=usage_secret_values,
                outcome_status=outcome_status,
                exit_code=outcome.exit_code if outcome is not None else None,
                exit_kind=outcome.kind if outcome is not None else None,
                failure_output=output_tail.text(),
                failure_output_truncated=output_tail.truncated,
                failure_exception=failure_exception,
                launch_marker=launch_marker,
                user=_usage_user(
                    cfg, ref, ticket,
                    launch_context=launch_context,
                    authoring=stateless_identity is not None,
                    delegated_run_owner=delegated_run_owner,
                ),
            )
        try:
            prompt_file.unlink()
        except FileNotFoundError:
            pass


def _terminal_status_probe(
    cfg: Config, ref: TaskRef | BootstrapRef, ticket: Ticket,
) -> Callable[[], str | None] | None:
    """Observe terminal state in the local ticket if a sentinel is missed."""
    if isinstance(ref, BootstrapRef):
        return None

    cached_key: tuple[int, int, int] | None = None
    cached_status: str | None = None
    armed = False
    next_poll = 0.0
    terminal_since: float | None = None

    def probe() -> str | None:
        nonlocal cached_key, cached_status, armed, next_poll, terminal_since
        now = time.monotonic()
        if now < next_poll:
            return None
        next_poll = now + 1.0
        try:
            stat = ref.ticket_path.stat()
            key = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if key != cached_key:
                current = Ticket.read(ref.ticket_path)
                status = current.status
                cached_status = status if isinstance(status, str) and status in TERMINAL_STATUSES else None
                cached_key = key
        except (OSError, TicketError, UnicodeError):
            cached_key = cached_status = None
        if cached_status is None:
            armed, terminal_since = True, None
        elif armed:
            # A ticket terminal since launch is not this session's transition.
            if terminal_since is None:
                terminal_since = now
            elif now - terminal_since >= 5.0:
                return cached_status
        return None

    return probe


def _is_discussion_bootstrap(ref: TaskRef | BootstrapRef) -> bool:
    return isinstance(ref, BootstrapRef) and ref.id_slug in DISCUSSION_BOOTSTRAP_TICKETS


def _configured_secret_values(
    ticket: Ticket,
    env: dict[str, str],
    *,
    secrets_are_scoped: bool,
) -> tuple[str, ...] | None:
    """Return exact configured values, or None when safe redaction is unknown."""
    try:
        declared = parse_inline_secrets(ticket.secrets)
    except SecretError:
        return None
    values: list[str] = []
    for name, ref in declared:
        if secrets_are_scoped:
            value = env.get(name)
        elif ref.startswith("env:"):
            value = env.get(ref[len("env:") :])
        else:
            # Ambient authoring sessions deliberately do not resolve op://
            # references. A same-named process variable is not proof of the
            # configured value, so suppress activity content rather than risk
            # committing an unredacted secret.
            return None
        if value is None:
            return None
        values.append(value)
    return tuple(values)


def _session_outcome_status(outcome) -> usage_tracking.OutcomeStatus:
    if outcome.kind == "timeout":
        return "timed_out"
    # Codex can die by SIGINT on a fast double Ctrl-C; that is an interrupt.
    if outcome.kind == "crash" and outcome.exit_code == 128 + signal.SIGINT:
        return "interrupted"
    if outcome.kind == "crash" or outcome.exit_code != 0:
        return "failed"
    return "completed"


def _current_step_name(ticket: Ticket) -> str | None:
    current = ticket.current_step()
    if isinstance(current, dict):
        name = current.get("name")
        if isinstance(name, str):
            return name
    return None


def _discussion_template(agent) -> str:
    if agent.discussion:
        return agent.discussion
    return DEFAULT_DISCUSSION_TEMPLATES.get(Path(agent.cli).name, "")


def _echo_launch_iteration(
    cfg: Config, ref: TaskRef | BootstrapRef, ticket: Ticket
) -> None:
    current = ticket.current_step()
    operator = _operator_display(cfg, ref, ticket)
    if current is None:
        _report(
            f"→ launching {ref.id_slug} "
            f"(status={ticket.status}, operator={operator})"
        )
        return
    _report(
        f"→ entering step {ticket.step}: {current['name']} "
        f"(status={ticket.status}, operator={operator})"
    )


def _format_agent_command_for_console(cmd: list[str], prompt: str) -> str:
    # The prompt can sit inside a token: Codex's `developer_instructions=...`,
    # or a message with the kickoff joined to its end.
    placeholder = f"<prompt-text {len(prompt)} chars>"
    return shlex.join(value.replace(prompt, placeholder) for value in cmd)


def human_handoff(cfg: Config, ref: TaskRef, ticket: Ticket) -> str | None:
    """The human the ticket's current step hands off to, or None.

    The same discriminator the supervisor uses to return control to the
    caller: the current step's derived operator is a human.
    """
    if ticket.current_step() is None:
        return None
    try:
        operator = _target_operator(cfg, ref, ticket)
    except OperatorResolutionError:
        return None
    return operator.name if operator is not None and operator.is_human else None


def _format_prompt_report(id_slug: str, composition: PromptComposition) -> str:
    lines = [
        f"Prompt report for {id_slug}",
        "Approximate tokens use characters / 4; exact tokenizer parity is not assumed.",
        "",
        f"{'layer':<20} {'ref':<34} {'bytes':>10} {'approx_tokens':>14}",
        f"{'-' * 20} {'-' * 34} {'-' * 10} {'-' * 14}",
    ]
    for layer in composition.layers:
        ref = layer.ref or "-"
        if len(ref) > 34:
            ref = ref[:31] + "..."
        lines.append(
            f"{layer.layer:<20} {ref:<34} "
            f"{format_bytes(layer.byte_count):>10} {layer.approx_tokens:>14}"
        )
    lines.extend([
        "",
        f"Total composed prompt: {format_bytes(composition.byte_count)} "
        f"(~{composition.approx_tokens} tokens)",
    ])
    return "\n".join(lines)


def _launch_log_message(
    operator: str,
    launch_agent: str,
    agent_name: str,
) -> str:
    """Audit line for one spawn.

    Names the *actual* worker. When an ephemeral override makes that differ from
    the configured operator, record both, so the launch record stays a faithful
    account of who ran while the ticket keeps its unchanged routing.
    """
    if launch_agent == operator:
        return f"launched (operator={operator}, agent={agent_name})"
    return (
        f"launched "
        f"(operator={operator}, launch_agent={launch_agent}, agent={agent_name})"
    )


def interactive_stdio_has_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _refuse_tty_launch(
    ref: TaskRef | BootstrapRef,
    *,
    exit_code: int = 2,
) -> None:
    _bail(
        f"Cannot launch {ref.id_slug!r}: an agent launch requires a TTY "
        "(stdin and stdout must both be terminals). Run from a real "
        "shell. A directory-form ticket can instead own deterministic "
        "unattended work in the exact sibling `ticket.py`.",
        exit_code=exit_code,
    )


class LaunchBail(RuntimeError):
    """A launch refusal that keeps its message beside the exit code.

    A caller that catches the exit in-process (the recurring sweep) records
    `reason`, so a refusal before `ticket.py` runs is not a bare exit code
    beside a blank blackboard.
    """

    def __init__(self, code: int, reason: str = "", *, script_failed: bool = False) -> None:
        super().__init__(reason or f"Launch ended with exit {code}")
        self.code = code
        self.reason = reason
        # The deterministic `ticket.py` phase ran and exited `code`; False
        # for every refusal before it (an `enter` script included).
        self.script_failed = script_failed


def _bail(msg: str, *, exit_code: int = 2) -> NoReturn:
    raise LaunchBail(exit_code, msg)
