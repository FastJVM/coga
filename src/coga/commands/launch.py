"""CLI argument parsing, presentation, and exit handling for launch."""

from __future__ import annotations

import os

import typer

from coga import launch as launch_service
from coga.oscompat import process_exit_status

WINDOWS_LIVENESS_INTERVAL_REFUSAL = (
    "--liveness-interval is unavailable on native Windows: the agent owns the "
    "console directly, so Coga cannot observe its output to measure "
    "idleness. Use --session-limit <seconds> for a wall-clock limit instead."
)


def _liveness_interval_unavailable() -> bool:
    return os.name == "nt"


def launch(
    task: str = typer.Argument(..., help="Task ID, id-slug, or `bootstrap/<name>` ticket."),
    args: list[str] | None = typer.Argument(
        None,
        help="Trailing positional arguments for the launch target. They appear "
        "as an ordered Launch arguments block in the composed agent prompt; a "
        "bootstrap ticket.py receives them as its argv, and a stateful "
        "ticket.py target refuses them.",
    ),
    read_only: bool = typer.Option(
        False, "--read-only",
        help="Run a bootstrap ticket.py without Coga audit, checkout or publication effects. "
        "The script itself must avoid writes; this is not a sandbox.",
    ),
    agent_override: str | None = typer.Option(
        None,
        "--agent",
        help="Explicit agent override for this launch, including an assist on "
        "a human-owned step; never rewrites the ticket assignee.",
    ),
    prompt_report: bool = typer.Option(
        False,
        "--prompt-report",
        help="Print composed prompt layers and approximate token counts, then exit without launching.",
    ),
    liveness_interval: float | None = typer.Option(
        None,
        "--liveness-interval",
        help="Tear down a stalled interactive REPL after this many seconds with "
        "no output or input (it never signalled done). Off by default — an "
        "attended launch waits indefinitely. `coga recurring` sets it so one "
        "stuck agent can't block the sweep. Unavailable on native Windows; "
        "use --session-limit there.",
    ),
    session_limit: float | None = typer.Option(
        None,
        "--session-limit",
        help="Tear down an interactive REPL after this many seconds of wall-clock, "
        "even while it is still producing output (the runaway-loop case idle "
        "timeout misses). Off by default. `coga recurring` sets it from "
        "`[launch].session_limit` so a busy-but-wedged agent can't block the sweep.",
    ),
    return_timeout: bool = typer.Option(
        False,
        "--return-timeout",
        hidden=True,
        help="Internal: return the script/timeout stop kind, or a spawned "
        "bootstrap session's termination kind, to the caller.",
    ),
    script_failure_important: bool = typer.Option(
        False,
        "--script-failure-important",
        hidden=True,
        help=(
            "Internal: route ticket.py failures to the important notification "
            "channel."
        ),
    ),
) -> None:
    """Compose context, start work on a task."""
    if liveness_interval is not None and _liveness_interval_unavailable():
        # Refuse before any state change, and keep the CLI's final sweep from
        # publishing pre-existing dirt on the way out (exit stays 2).
        typer.secho(WINDOWS_LIVENESS_INTERVAL_REFUSAL, fg=typer.colors.RED, err=True)
        raise typer.Exit(2)
    try:
        with launch_service.launch_reporting(typer.secho):
            result = launch_service.launch(
                task, args=args, agent_override=agent_override, read_only=read_only,
                prompt_report=prompt_report, liveness_interval=liveness_interval,
                session_limit=session_limit, return_timeout=return_timeout,
                script_failure_important=script_failure_important,
            )
    except launch_service.LaunchBail as exc:
        if exc.reason:
            typer.secho(exc.reason, fg=typer.colors.RED, err=True)
        # An agent's Windows exit code is a DWORD; keep it exact (see
        # `process_exit_status`). Every other code passes unchanged.
        raise typer.Exit(process_exit_status(exc.code)) from exc
    if result.exit_code:
        raise typer.Exit(process_exit_status(result.exit_code))
