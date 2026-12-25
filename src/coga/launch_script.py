"""Deterministic ``ticket.py`` launch phase.

A directory-form ticket owns a deterministic half when ``ticket.py`` sits
beside ``ticket.md``.  The fixed name is the whole classifier: Coga does not
scan for plugins, import ticket code, or consult frontmatter to select a mode.
"""

from __future__ import annotations

import subprocess
import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

import typer

from coga.bump import OperatorResolutionError, effective_step_role, resolve_operator
from coga.config import (
    Config,
    ConfigError,
    build_launch_env,
    find_repo_root,
    load_config,
    launch_secret_values,
    step_script_env,
)
from coga.logfile import append_log
from coga.lifecycle import TERMINAL_STATUSES
from coga.paths import load_workflow, resolve_script_library
from coga.notification import post
from coga.repl_supervisor import (
    EXPECTED_AGENT_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_TASK_ENV,
    SENTINEL_ENV,
)
from coga.run_state import TmpScope, apply_tmp_env
from coga.task_env import (
    INVOCATION_CWD_ENV,
    INVOKING_AGENT_ENV,
    SCRIPT_READ_ONLY_ENV,
    SCRIPT_TASK_ENV,
    TASK_ENV_KEYS,
    apply_task_env,
    host_repo_root,
)
from coga.process_relay import run_foreground_child
from coga.tasks import (
    BootstrapRef,
    BootstrapOverrideError,
    SCRIPT_ENTRY_POINT,
    TargetRef,
    TaskNotFoundError,
    TaskRef,
    read_ticket,
    resolve_target,
)
from coga.ticket import Ticket, TicketError
from coga.text import (
    TRACEBACK_HEADER, TRACEBACK_LIMIT, cap_tail, last_line, redact_values, strip_ansi,
)


@dataclass(frozen=True)
class ScriptPhaseResult:
    """The child exit and task state observed after one deterministic phase."""

    exit_code: int
    ticket: Ticket | None
    ran: bool = True
    cfg: Config | None = None
    ref: TargetRef | None = None
    # A failed child's stderr report (its last traceback, else its last
    # line) for the audit line; one-line summaries
    # use `text.last_line` of it. The full stream still reaches the terminal.
    stderr_tail: str | None = None


class ScriptChainResult(NamedTuple):
    """Result of consecutive deterministic steps before an agent handoff."""

    exit_code: int
    ticket: Ticket | None
    needs_agent: bool
    stop_reason: str | None
    cfg: Config | None = None
    ref: TargetRef | None = None
    # True only when the `ticket.py` phase itself exited non-zero (not an
    # `enter` refusal before it), so callers can name what failed.
    script_failed: bool = False


def resolve_step_script(cfg: Config, run: str) -> Path:
    """Resolve and check the selected step script's `run.py`."""
    if any(part in {"", ".", ".."} for part in run.split("/")) or "\\" in run or ":" in run:
        raise ConfigError(f"Invalid workflow script ref {run!r}")
    try:
        candidate = resolve_script_library(cfg.repo_root, run) / "run.py"
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Cannot read workflow script {run}/run.py: {exc}") from exc
    try:
        if not candidate.is_file():
            raise FileNotFoundError(candidate)
        with candidate.open("rb"):
            pass
    except OSError as exc:
        raise FileNotFoundError(f"Cannot read workflow script {candidate}: {exc}") from exc
    return candidate


def script_entry_point(
    ref: TargetRef, ticket: Ticket | None = None, *, cfg: Config | None = None,
) -> Path | None:
    """Resolve the current workflow script, falling back to the ticket script."""
    if ticket is not None and isinstance(ref, TaskRef):
        step = ticket.current_step()
        if cfg is None:
            cfg = load_config(find_repo_root(ref.ticket_path.parent), require_user=False)
        # A stepless live ticket is prepared at launch (`coga.readiness`), so
        # its script is the first step of the workflow it will freeze.
        if step is None and ticket.status == "active":
            workflow = ticket.workflow
            if isinstance(workflow, str):
                workflow = load_workflow(cfg, workflow).freeze()
            if isinstance(workflow, dict) and workflow.get("steps"):
                steps = workflow["steps"]
                step = steps[0]
                index = 1
            else:
                index = None
        else:
            workflow = ticket.workflow
            index = ticket.step_index()
        if isinstance(step, dict) and step.get("run") is not None:
            run = step["run"]
            if not isinstance(run, str) or not run.strip():
                raise ConfigError(f"{ref.id_slug}: workflow run must be a script ref")
            if effective_step_role(workflow["steps"], index) == "owner":
                raise ConfigError(f"{ref.id_slug}: an owner step cannot declare run")
            return resolve_step_script(cfg, run)

    candidate = ref.task_dir / SCRIPT_ENTRY_POINT
    return candidate if candidate.is_file() else None


def _normalize_exit_code(returncode: int) -> int:
    """Map a signal-killed child's POSIX ``-N`` to the shell's ``128 + N``.

    Non-negative codes pass through unchanged.
    """

    return 128 - returncode if returncode < 0 else returncode


_STDERR_LINE_LIMIT = 300


def _relay_stderr(
    argv: list[str], *, cwd: Path, env: dict[str, str], on_line: Callable[[str], None],
) -> int:
    """Run `argv`, relaying its stderr live and passing each line to `on_line`."""
    # Relay to fd 2, the stream the child would have inherited, not to a
    # possibly swapped `sys.stderr`.
    try:
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    with subprocess.Popen(argv, cwd=cwd, env=env, stderr=subprocess.PIPE) as process:
        assert process.stderr is not None
        try:
            # A flushed prompt may wait for input before its newline. Relay
            # bytes immediately, but keep whole lines for decoding and redaction.
            pending = bytearray()
            while raw := process.stderr.read1(8192):
                view = memoryview(raw)
                while view:
                    view = view[os.write(2, view):]
                for part in raw.splitlines(keepends=True):
                    pending.extend(part)
                    if part.endswith(b"\n"):
                        on_line(pending.decode("utf-8", "replace"))
                        pending.clear()
            if pending:
                on_line(pending.decode("utf-8", "replace"))
            returncode = process.wait()
        except BaseException as exc:
            # As `subprocess.run` does: never leave the child running, but let
            # one that got the same Ctrl-C restore its files first.
            if isinstance(exc, KeyboardInterrupt):
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            process.kill()
            raise
    return _normalize_exit_code(returncode)


def _run_teeing_stderr(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    secret_values: Sequence[str] = (),
) -> tuple[int, str | None]:
    """Run `argv`, relaying its stderr live while keeping its failure report.

    A failing step script explains itself at the end of stderr: a Python
    traceback, or one final line (`push-and-open-pr: ...`). Without a copy,
    that reason scrolls away in a megalaunch run and the log keeps only the
    exit code. The report (the last traceback, capped,
    else the last line) goes to the tracked audit log, where
    `recurring/autofix` finds it, so the ticket's resolved secret values are
    redacted from it first; the live relay to the terminal is unchanged.
    """
    report = ""
    saw_traceback = False
    # A multi-line secret can straddle stderr reads. Redact its individual
    # lines before applying either limit, including to a single long line.
    secret_lines = [line for value in secret_values for line in value.splitlines()]

    def keep(raw_line: str) -> None:
        nonlocal report, saw_traceback
        line = strip_ansi(redact_values(raw_line, secret_lines)).rstrip()
        if not line:
            return
        header = line.rfind(TRACEBACK_HEADER)
        if header >= 0:
            saw_traceback = True
            report = cap_tail(line[header:], TRACEBACK_LIMIT)
        elif saw_traceback:
            report = cap_tail(report + "\n" + line, TRACEBACK_LIMIT)
        else:
            report = line.strip()
            if len(report) > _STDERR_LINE_LIMIT:
                report = report[:_STDERR_LINE_LIMIT - 1] + "…"

    code = _relay_stderr(argv, cwd=cwd, env=env, on_line=keep)
    return code, report or None


def run_script_phase(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket,
    *,
    stateless: bool,
    read_only: bool = False,
    args: Sequence[str] = (),
    failure_important: bool = False,
    tmp_scope: TmpScope | None = None,
) -> ScriptPhaseResult:
    """Execute one deterministic phase with the current ticket environment.

    With a caller-provided `tmp_scope`, the child receives TMPDIR, TMP, and
    TEMP pointing to the launch scratch directory outside the checkout.
    """
    if read_only and (not stateless or not isinstance(ref, BootstrapRef)):
        raise ValueError("Read-only dispatch requires a stateless bootstrap script.")
    if not stateless and ticket.status == "blocked":
        raise ValueError(f"{ref.id_slug}: answer with `coga unblock --answer` before running a script")

    entry = script_entry_point(ref, ticket, cfg=cfg)
    if entry is None:
        if read_only:
            raise FileNotFoundError(f"Read-only script entry disappeared: {ref.id_slug}/ticket.py")
        if stateless:
            raise FileNotFoundError(f"Classified bootstrap script disappeared: {ref.id_slug}/ticket.py")
        # Classification is a point-in-time observation. Activation, a prior
        # deterministic phase, or another checkout may have removed the fixed
        # entry before this phase began. Reclassify as agent-only instead of
        # turning the stale stat into a launch failure.
        return ScriptPhaseResult(
            exit_code=0,
            ticket=ticket,
            ran=False,
            cfg=cfg,
            ref=ref,
        )

    env = build_launch_env(cfg, ticket.secrets)
    # The scoped names now hold the resolved values; keep them to redact the
    # stderr tail before it reaches the audit log or a notification.
    secret_values = launch_secret_values(env)

    if not stateless and not isinstance(ref, TaskRef):
        raise ValueError(
            f"Stateful script phase requires a task target, got {ref.id_slug}."
        )
    if args and not stateless:
        # Launch refuses this before any effect; reaching here is a caller bug.
        raise ValueError(
            f"Stateful script phase for {ref.id_slug} takes no launch arguments."
        )

    if not stateless:
        # The validator imports the script classifier.
        from coga.validate import assert_task_valid

        assert_task_valid(cfg, ref, action="launch script", ticket_override=ticket)
        append_log(cfg, ref.id_slug, "system", f"launched as a script ({entry.name})")

    env = apply_task_env(env, cfg, ref, ticket)
    if stateless:
        env[INVOCATION_CWD_ENV] = str(Path.cwd())
        invoking_agent = os.environ.get(EXPECTED_AGENT_ENV, "").strip()
        if os.environ.get("COGA_SUPERVISED") and invoking_agent:
            env[INVOKING_AGENT_ENV] = invoking_agent
    if read_only:
        env[SCRIPT_READ_ONLY_ENV] = "1"
    env.pop("COGA_SUPERVISED", None)
    env[SENTINEL_ENV] = ""
    env.pop(EXPECTED_TASK_ENV, None)
    env.pop(EXPECTED_STEP_ENV, None)
    env.pop(EXPECTED_AGENT_ENV, None)
    env[SCRIPT_TASK_ENV] = str(ref.path.resolve())
    env = apply_tmp_env(env, tmp_scope)

    stderr_tail: str | None = None
    if stateless and not read_only:
        exit_code, _ = run_foreground_child(
            [sys.executable, str(entry), *args], cwd=host_repo_root(cfg),
            env=env, defer_interrupt=True,
        )
    else:
        # Normalized before any return so every consumer (the shell, the
        # audit line, the failure notice, LaunchBail) sees one status.
        argv = [sys.executable, str(entry), *args]
        if read_only:
            # Reports write no audit line, so nothing needs the stderr tail.
            completed = subprocess.run(argv, cwd=host_repo_root(cfg), env=env, check=False)
            exit_code = _normalize_exit_code(completed.returncode)
        else:
            exit_code, stderr_tail = _run_teeing_stderr(
                argv, cwd=host_repo_root(cfg), env=env, secret_values=secret_values,
            )
            if exit_code == 0:
                stderr_tail = None

    if read_only:
        # No teardown reload, lifecycle inspection, notification or agent fallback.
        return ScriptPhaseResult(
            exit_code=exit_code, ticket=ticket, cfg=cfg, ref=ref, stderr_tail=stderr_tail,
        )

    after: Ticket | None = None
    ticket_read_error: Exception | None = None
    if ref.ticket_path.exists():
        try:
            after = Ticket.read(ref.ticket_path)
        except (OSError, UnicodeError, TicketError) as exc:
            ticket_read_error = exc
    if not stateless:
        # The audit belongs to the launch, not to the continued existence or
        # parseability of ticket.md. Record it even when user code deleted or
        # malformed its own ticket, and never let that reread replace a
        # non-zero child result.
        append_log(
            cfg,
            ref.id_slug,
            "system",
            f"script exited with code {exit_code}"
            + (f": {stderr_tail}" if stderr_tail else ""),
        )

    if exit_code != 0 and not stateless:
        observed = after or ticket
        current = observed.current_step()
        where = (
            f" at step {observed.step_index()} ({current['name']})"
            if current is not None
            else ""
        )
        post(
            cfg,
            f"💥 script failed on *{ref.id_slug}* "
            f"\"{observed.title}\": exit {exit_code}{where}"
            + (f" — {last_line(stderr_tail)}" if stderr_tail else ""),
            task_path=ref.path,
            owner=observed.owner or cfg.current_user,
            important=failure_important,
            # The deterministic failure and its exit code are already
            # durable; a notification outage must not replace that result.
            fatal=False,
        )

    if exit_code == 0:
        if ticket_read_error is not None:
            raise ticket_read_error
        # User code may change project configuration or select another branch. The caller uses
        # this result for handoff classification and agent setup, so return a
        # config, target, and ticket derived after the child boundary rather
        # than the objects captured before execution.
        cfg = load_config(cfg.repo_root)
        try:
            ref = resolve_target(cfg, ref.id_slug)
        except TaskNotFoundError:
            after = None
        else:
            after = read_ticket(ref)
        # A bootstrap script is a command implementation: preserve its stdout
        # for callers such as ``$(coga <verb>)`` by keeping framing on stderr.
        typer.echo(f"{ref.id_slug}: script ran successfully", err=stateless)

    return ScriptPhaseResult(
        exit_code=exit_code,
        ticket=after,
        cfg=cfg,
        ref=ref,
        stderr_tail=stderr_tail,
    )


def run_script_chain(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket,
    ran_steps: set[str | None],
    *,
    args: Sequence[str] = (),
    failure_important: bool = False,
    tmp_scope: TmpScope | None = None,
) -> ScriptChainResult:
    """Run consecutive deterministic steps until a human or agent takes over."""
    stateless = isinstance(ref, BootstrapRef)
    current = ticket
    while current.step not in ran_steps:
        step_key = current.step
        ran_steps.add(step_key)
        _echo_script_iteration(cfg, ref, current, stateless=stateless)

        before = current
        # Enter only a step this chain will run as a script; an agent step
        # is entered by the supervisor right before its session starts.
        if not stateless and script_entry_point(ref, before, cfg=cfg) is not None:
            entered = _enter_step(cfg, ref, before, tmp_scope)
            if isinstance(entered, ScriptChainResult):
                return entered
            before = entered
        phase = run_script_phase(
            cfg,
            ref,
            before,
            stateless=stateless,
            args=args,
            failure_important=failure_important,
            tmp_scope=tmp_scope,
        )
        cfg = phase.cfg or cfg
        ref = phase.ref or ref
        if not phase.ran:
            ran_steps.discard(step_key)
            return _classify_script_handoff(
                cfg,
                ref,
                phase.ticket,
                stateless=stateless,
                )
        if phase.exit_code != 0:
            # The failure line (the last line of what the audit line records)
            # becomes the bail reason, so a recurring run's blocker ask
            # names the error, not only the exit code.
            return ScriptChainResult(
                phase.exit_code,
                phase.ticket,
                False,
                last_line(phase.stderr_tail or "") or None,
                cfg,
                ref,
                script_failed=True,
            )

        after = phase.ticket
        if stateless:
            return ScriptChainResult(0, after, False, None, cfg, ref)
        from coga.step_scripts import exit_failure

        if (failure := exit_failure(cfg, ref)) is not None:
            return ScriptChainResult(
                1, after, False, f"{failure} Stopping before the next step", cfg, ref,
            )
        if after is None:
            return ScriptChainResult(
                0,
                None,
                False,
                "Launch: task directory removed by script — nothing to chain",
                cfg,
                ref,
            )
        if after.status != "active":
            if after.status in TERMINAL_STATUSES:
                reason = f"{ref.id_slug}: task is {after.status}"
            else:
                reason = f"{ref.id_slug}: task status is {after.status!r}"
            return ScriptChainResult(0, after, False, reason, cfg, ref)

        # An unchanged step is the completion-contract signal for row three:
        # deterministic preparation succeeded and the agent continues that
        # same open unit of work. A changed step gets its own deterministic
        # phase before any agent preflight or prompt composition, unless the
        # workflow handed control to the owner. The deterministic chain must
        # honor the same approval boundary as the agent supervisor instead of
        # running ticket.py on somebody else's turn.
        if after.step == before.step:
            return ScriptChainResult(0, after, True, None, cfg, ref)
        try:
            operator = resolve_operator(cfg, ref, after)
        except OperatorResolutionError as exc:
            return ScriptChainResult(
                0, after, False, f"{ref.id_slug}: {exc}; stopping", cfg, ref
            )
        if operator is None or operator.is_human:
            who = "nobody" if operator is None else operator.name
            return ScriptChainResult(
                0,
                after,
                False,
                f"{ref.id_slug}: next step hands off to {who}; "
                "returning to caller",
                cfg,
                ref,
            )
        current = after

    return ScriptChainResult(0, current, True, None, cfg, ref)


def _enter_step(
    cfg: Config, ref: TargetRef, ticket: Ticket, tmp_scope: TmpScope | None,
) -> "Ticket | ScriptChainResult":
    """Run the workflow's `enter` script before one script phase.

    Returns the ticket re-read from the checkout the script left, or a failed
    chain result naming the failure.
    """
    from coga.step_scripts import StepScriptError, run_enter_before_step

    try:
        ran = run_enter_before_step(cfg, ref, ticket.workflow, tmp_scope)
    except StepScriptError as exc:
        # The reason travels with the result so a caller that records the
        # failure (the recurring sweep's run record) can say why, not just
        # report a bare exit code.
        reason = (
            f"Cannot start {ref.id_slug} step {ticket.step}: {exc}; the step "
            "did not run."
        )
        return ScriptChainResult(exc.code or 1, ticket, False, reason, cfg, ref)
    if not ran:
        return ticket
    return read_ticket(ref)


def _classify_script_handoff(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket | None,
    *,
    stateless: bool,
) -> ScriptChainResult:
    """Classify fresh state after a formerly-scripted phase no longer runs."""
    if stateless:
        return ScriptChainResult(0, ticket, True, None, cfg, ref)
    if ticket is None:
        return ScriptChainResult(
            0,
            None,
            False,
            "Launch: task directory removed before script — nothing to chain",
            cfg,
            ref,
        )
    if ticket.status != "active":
        if ticket.status in TERMINAL_STATUSES:
            reason = f"{ref.id_slug}: task is {ticket.status}"
        else:
            reason = f"{ref.id_slug}: task status is {ticket.status!r}"
        return ScriptChainResult(0, ticket, False, reason, cfg, ref)
    try:
        operator = resolve_operator(cfg, ref, ticket)
    except OperatorResolutionError as exc:
        return ScriptChainResult(
            0, ticket, False, f"{ref.id_slug}: {exc}; stopping", cfg, ref
        )
    if operator is None:
        return ScriptChainResult(
            0,
            ticket,
            False,
            f"{ref.id_slug}: next step has no operator; returning to caller",
            cfg,
            ref,
        )
    if operator.is_human:
        return ScriptChainResult(
            0,
            ticket,
            False,
            f"{ref.id_slug}: next step hands off to {operator.name}; "
            "returning to caller",
            cfg,
            ref,
        )
    return ScriptChainResult(0, ticket, True, None, cfg, ref)


def _echo_script_iteration(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket,
    *,
    stateless: bool,
) -> None:
    if stateless:
        typer.echo(f"→ running {ref.id_slug} ticket.py", err=True)
        return
    current = ticket.current_step()
    try:
        operator = resolve_operator(
            cfg, ref, ticket, allow_prospective_default=True
        )
        who = operator.name if operator is not None else "none"
    except OperatorResolutionError:
        who = "unresolved"
    if current is None:
        typer.echo(
            f"→ running {ref.id_slug} ticket.py "
            f"(status={ticket.status}, operator={who})"
        )
        return
    typer.echo(
        f"→ entering step {ticket.step}: {current['name']} "
        f"(status={ticket.status}, operator={who})"
    )


LAUNCH_HOOK_DIR = "launch-hook"


def prepare_launch_hook(cfg: Config, hook_ref: str, tmp_scope: TmpScope) -> Path:
    """Copy a step script's directory into the launch tmp scope; return its run.py.

    The directory is resolved local-first like a step's `run:` and copied, so a
    script that switches branches keeps running the code it started with even
    if the switch changes or removes a local override.
    """
    import shutil

    source = resolve_step_script(cfg, hook_ref).parent
    target = tmp_scope.path / LAUNCH_HOOK_DIR / hook_ref
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(
        source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return target / "run.py"


def run_launch_hook(
    cfg: Config, ref: TaskRef, script: Path, tmp_scope: TmpScope,
    on_stderr: Callable[[str], None] | None = None,
) -> int:
    """Run one workflow step script (`enter` / `exit`) as a subprocess.

    Git-free: the kernel only supplies the ticket and tmp environment and
    returns the child's exit status. The script gets no secrets.
    """
    ticket = read_ticket(ref)
    env = apply_task_env(step_script_env(ticket.secrets), cfg, ref, ticket)
    return run_hook_script(cfg, script, env, tmp_scope, on_stderr=on_stderr)


def run_hook_script(
    cfg: Config, script: Path, env: dict[str, str], tmp_scope: TmpScope,
    args: Sequence[str] = (), *, on_stderr: Callable[[str], None] | None = None,
) -> int:
    """Run a copied step script from the host repo root; return its exit code.

    Shared by workflow `enter`/`exit` scripts (with the ticket env) and the
    ticket-free session exit (`coga.session`). Supervisor variables never
    reach the script. With `on_stderr`, each stderr line is also passed to it
    while still reaching the terminal; without it the script inherits stderr.
    """
    env = dict(env)
    for key in ("COGA_SUPERVISED", SENTINEL_ENV, EXPECTED_TASK_ENV,
                EXPECTED_STEP_ENV, EXPECTED_AGENT_ENV, "COGA_SCRIPT_HELP"):
        env.pop(key, None)
    env = apply_tmp_env(env, tmp_scope)
    argv = [sys.executable, str(script), *args]
    if on_stderr is not None:
        return _relay_stderr(argv, cwd=host_repo_root(cfg), env=env, on_line=on_stderr)
    completed = subprocess.run(argv, cwd=host_repo_root(cfg), env=env, check=False)
    return _normalize_exit_code(completed.returncode)


__all__ = [
    "SCRIPT_ENTRY_POINT",
    "prepare_launch_hook",
    "run_hook_script",
    "run_launch_hook",
    "ScriptChainResult",
    "ScriptPhaseResult",
    "run_script_chain",
    "run_script_phase",
    "script_entry_point",
]


def run_bootstrap_script_help(task: str, args: Sequence[str]) -> int | None:
    """Run only a bootstrap script parser, before ordinary launch setup.

    Valid workspaces resolve local overrides. Invalid/absent configuration
    uses package definitions and never starts an agent as a help fallback.
    """
    from coga.paths import packaged_template_path
    from coga.tasks import BootstrapRef, resolve_bootstrap

    name = task.removeprefix("bootstrap/")
    cwd = Path.cwd()
    try:
        root = find_repo_root()
    except ConfigError:
        root = None
    if root is not None:
        cwd = root.parent if root.name == "coga" else root
        try:
            cfg = load_config(root, require_user=False)
        except (ConfigError, tomllib.TOMLDecodeError):
            ref = BootstrapRef(name, packaged_template_path("bootstrap", name))
        else:
            try:
                ref = resolve_bootstrap(cfg, name)
            except BootstrapOverrideError as exc:
                typer.echo(str(exc), err=True)
                return 2
            except TaskNotFoundError:
                # Ordinary launch reports an unknown target.
                return None
    else:
        ref = BootstrapRef(name, packaged_template_path("bootstrap", name))
    entry = script_entry_point(ref)
    if entry is None:
        return None
    env = apply_tmp_env(os.environ, None)
    for key in (*TASK_ENV_KEYS, "COGA_SUPERVISED", SENTINEL_ENV,
                EXPECTED_TASK_ENV, EXPECTED_STEP_ENV, EXPECTED_AGENT_ENV):
        env.pop(key, None)
    env["COGA_SCRIPT_HELP"] = "1"
    if os.name == "nt":
        env["PYTHONIOENCODING"] = "utf-8"
    code, _ = run_foreground_child(
        [sys.executable, str(entry), *args], cwd=cwd, env=env,
        defer_interrupt=True,
    )
    return code
