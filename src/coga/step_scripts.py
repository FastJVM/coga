"""Workflow-declared step scripts: `enter` at step start, `exit` at step end.

A workflow may name two script refs at top level (`enter:` / `exit:`). The
kernel runs the `enter` script's `run.py` before a launched step executes and
the `exit` script's `run.py` after every lifecycle write that changes the step
(`coga bump`, `coga mark done|canceled`, `coga block`), and when a launched
session ends without one. `coga sync` reruns `exit`. The kernel stays Git-free: it resolves the ref local-first, copies the script directory into a tmp scope
(so a branch switch cannot change the code mid-run), and runs it with the
ticket and tmp environment and no secrets. All Git work lives in the scripts.
"""

from __future__ import annotations

import signal
import sys
from datetime import datetime
from typing import Any

import typer

from coga import run_state
from coga.blackboard import update_blackboard
from coga.config import Config, ConfigError
from coga.launch_script import prepare_launch_hook, run_launch_hook
from coga.logfile import append_log
from coga.run_state import TmpScope
from coga.taskfile import TaskFileError, body_sections, read_blackboard
from coga.tasks import TaskRef
from coga.text import cap_tail, redact_url_credentials, strip_ansi
from coga.ticket import TicketError
from coga.workflow import WorkflowError, step_script


EXIT_FAILURE_HEADING = "Step exit failure"
# Starts every log line about a checkout that could not be handed off, returned
# to its start branch, or started from. Fixed, so the logs can be searched.
CHECKOUT_FAILURE_PREFIX = "checkout-failure:"
_FAILURE_OUTPUT_LIMIT = 4000


class StepScriptError(Exception):
    """A step script could not be resolved or did not exit 0."""

    def __init__(self, message: str, code: int = 1, output: str = "") -> None:
        super().__init__(message)
        self.code = code
        # What a failed `exit` script printed to stderr, cleaned and capped.
        self.output = output


def step_script_ref(cfg: Config, workflow: Any, key: str) -> str | None:
    """The ticket workflow's `enter`/`exit` ref, or None when it names none."""
    try:
        return step_script(workflow, cfg, key)
    except WorkflowError as exc:
        raise StepScriptError(f"workflow `{key}`: {exc}", code=2) from exc


def run_step_script(
    cfg: Config, ref: TaskRef, workflow: Any, key: str,
    tmp_scope: TmpScope | None = None,
) -> bool:
    """Run the workflow's `key` script for `ref`; return whether one ran.

    Without a `tmp_scope` the run opens (and removes) its own scope, as a
    nested launch does. Raises `StepScriptError` on a resolution failure or a
    non-zero exit; the caller decides how loud to be.
    """
    if not isinstance(ref, TaskRef):
        return False
    script = step_script_ref(cfg, workflow, key)
    if script is None:
        return False
    if tmp_scope is None:
        try:
            with run_state.launch_tmp_scope(cfg, sweep=False) as scope:
                _run(cfg, ref, script, key, scope)
        except run_state.RunStateError as exc:
            raise StepScriptError(str(exc), code=2) from exc
    else:
        _run(cfg, ref, script, key, tmp_scope)
    return True


def _run(cfg: Config, ref: TaskRef, script_ref: str, key: str, scope: TmpScope) -> None:
    try:
        script = prepare_launch_hook(cfg, script_ref, scope)
    except (ConfigError, OSError) as exc:
        raise StepScriptError(f"{key} script {script_ref!r}: {exc}") from exc
    output = ""

    def keep(line: str) -> None:
        nonlocal output
        output = _failure_output(f"{output}\n{line}")

    try:
        # Only `exit` failures are recorded, so `enter` keeps the terminal.
        # `exit` may hold the live ticket in a temporary copy. Killing it on
        # Ctrl-C would lose that ticket, so it stops by itself.
        code = run_launch_hook(
            cfg, ref, script, scope, keep if key == "exit" else None,
            defer_interrupt=key == "exit",
        )
    except (OSError, TicketError, UnicodeError) as exc:
        raise StepScriptError(f"cannot run {key} script {script_ref!r}: {exc}") from exc
    if key == "exit" and code == 128 + signal.SIGINT:
        raise KeyboardInterrupt
    if code != 0:
        raise StepScriptError(f"{key} script {script_ref!r} failed (exit {code})", code=code, output=output)


def _failure_output(text: str) -> str:
    """`text` for a tracked file: no blank lines, colours or URL credentials."""
    lines = redact_url_credentials(strip_ansi(text)).splitlines()
    return cap_tail("\n".join(line.rstrip() for line in lines if line.strip()),
                    _FAILURE_OUTPUT_LIMIT)


def log_checkout_failure(
    cfg: Config, task_ref: str, actor: str, summary: str, output: str,
) -> None:
    """Log one searchable `checkout-failure:` line; report a failed append.

    The line outlives the ticket's `## Step exit failure` section, which the
    next successful `exit` run clears.
    """
    message = f"{CHECKOUT_FAILURE_PREFIX} {redact_url_credentials(summary)}"
    if output := _failure_output(output):
        message += f"\n{output}"
    try:
        append_log(cfg, task_ref, actor, message)
    except (OSError, UnicodeError) as exc:
        typer.secho(f"{task_ref}: cannot log the failure: {exc}",
                    fg=typer.colors.RED, err=True)


def run_enter_before_step(
    cfg: Config, ref: TaskRef, workflow: Any, tmp_scope: TmpScope | None,
) -> bool:
    """Run the `enter` script before a launched step executes.

    Returns whether a script ran, so the caller re-reads the ticket from the
    (possibly switched) checkout. Raises `StepScriptError` on failure; the
    step must not start.
    """
    return run_step_script(cfg, ref, workflow, "enter", tmp_scope)


def preflight_exit(cfg: Config, workflow: Any) -> None:
    """Verify scratch before a lifecycle command with an exit hook writes."""
    if step_script_ref(cfg, workflow, "exit") is not None:
        try:
            run_state.preflight_work_dir(cfg)
        except run_state.RunStateError as exc:
            raise StepScriptError(str(exc), code=2) from exc


def run_exit_after_transition(cfg: Config, ref: TaskRef, workflow: Any) -> int:
    """Run the `exit` script after a step-changing write; return an exit code.

    The lifecycle write already landed locally, so a failure is reported, not
    rolled back: the command exits non-zero and the checkout stays where the
    script stopped.
    """
    return run_exit_script(cfg, ref, workflow, after_transition=True)


def run_exit_script(
    cfg: Config, ref: TaskRef, workflow: Any, *, after_transition: bool,
) -> int:
    """Run the workflow's `exit` script and keep its failure record current.

    The record is the blackboard's `## Step exit failure` section. It is
    cleared before the run, so the hook publishes the cleared ticket, and a
    failure records it again, with the script's stderr, in the checkout the
    hook leaves. The ticket's log keeps a line of each failure. `coga sync`
    calls this with `after_transition=False`: it writes no lifecycle state.
    """
    try:
        if step_script_ref(cfg, workflow, "exit") is None:
            return 0
        update_blackboard(ref.ticket_path, _clear_exit_failure)
        run_step_script(cfg, ref, workflow, "exit")
    except (StepScriptError, TaskFileError, OSError, UnicodeError, KeyboardInterrupt) as exc:
        detail = "exit script interrupted" if isinstance(exc, KeyboardInterrupt) else str(exc)
        detail = redact_url_credentials(" ".join(detail.splitlines()))
        output = exc.output if isinstance(exc, StepScriptError) else ""
        written = "The transition was written locally. " if after_transition else ""
        message = (
            f"{ref.id_slug}: {detail}. {written}"
            "The checkout was left where the script stopped."
        )
        hint = _exit_recovery_hint(ref)
        # The terminal already showed the script's own output.
        typer.secho(message, fg=typer.colors.RED, err=True)
        log_checkout_failure(cfg, ref.id_slug, "system", detail, output)
        try:
            update_blackboard(
                ref.ticket_path,
                lambda region: record_exit_failure(region, message, hint, output),
            )
        except (TaskFileError, OSError, UnicodeError) as error:
            typer.secho(f"{ref.id_slug}: cannot record the failure: {error}",
                        fg=typer.colors.RED, err=True)
        else:
            typer.secho(hint, err=True)
        if isinstance(exc, KeyboardInterrupt):
            raise
        return (exc.code or 1) if isinstance(exc, StepScriptError) else 1
    return 0


def _clear_exit_failure(region: str) -> str | None:
    cleared = region
    for section in reversed(body_sections(region)):
        if section.heading == EXIT_FAILURE_HEADING:
            cleared = cleared[:section.start] + cleared[section.end:]
    return cleared if cleared != region else None


def record_exit_failure(region: str, message: str, hint: str, output: str = "") -> str:
    """Append the failure section, replacing an earlier one.

    `output` follows the message as indented lines without blank ones: they
    stay in the block `exit_failure` reads and cannot start a heading.
    """
    cleared = _clear_exit_failure(region)
    if cleared is not None:
        region = cleared
    message += "".join(f"\n    {line}" for line in output.splitlines() if line.strip())
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    return (
        f"{region.rstrip()}\n\n## {EXIT_FAILURE_HEADING}\n\n"
        f"{timestamp}\n\n{message}\n\n{hint}\n"
    )


def exit_failure(cfg: Config, ref: Any) -> str | None:
    """The recorded failure of this ticket's last `exit` script, if any."""
    if not isinstance(ref, TaskRef):
        return None
    ticket_path = ref.ticket_path
    try:
        region = read_blackboard(ticket_path, blackboard_required=False)
    except (OSError, UnicodeError, TaskFileError):
        region = ""  # Ticket readers and validation report malformed tickets.
    return exit_failure_from_blackboard(ref, region)


def exit_failure_from_blackboard(ref: TaskRef, region: str) -> str | None:
    """Read the failure and recovery hint from a captured ticket revision."""
    for section in body_sections(region):
        if section.heading == EXIT_FAILURE_HEADING:
            contents = region[section.content_start:section.end].replace("\r\n", "\n").lstrip()
            details = contents.split("\n\n", maxsplit=2)
            message = details[1].strip() if len(details) > 1 else contents.strip()
            message = message or "The exit script failed."
            separator = "\n" if "\n" in message else " "
            return f"{message}{separator}{_exit_recovery_hint(ref)}"
    return None


def _exit_recovery_hint(ref: TaskRef) -> str:
    return (
        f"Fix the cause and run `coga sync {ref.id_slug}`. If you finish the "
        f"handoff by hand, remove the `## {EXIT_FAILURE_HEADING}` section "
        f"from {str(ref.ticket_path)!r} before launching again."
    )


def finish_transition(code: int) -> None:
    """Exit non-zero after the done marker when the `exit` script failed."""
    if code:
        sys.stdout.flush()
        sys.exit(code)


__all__ = [
    "CHECKOUT_FAILURE_PREFIX",
    "EXIT_FAILURE_HEADING",
    "StepScriptError",
    "exit_failure",
    "exit_failure_from_blackboard",
    "finish_transition",
    "log_checkout_failure",
    "preflight_exit",
    "record_exit_failure",
    "run_enter_before_step",
    "run_exit_after_transition",
    "run_exit_script",
    "run_step_script",
    "step_script_ref",
]
