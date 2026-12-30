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
        help="Ask after this many quiet seconds. Stop after 120 seconds without "
        "an answer. Off by default. Unavailable on native Windows.",
    ),
    session_limit: float | None = typer.Option(
        None,
        "--session-limit",
        help="Hard limit in seconds per agent session. On POSIX request a "
        "handoff before stopping, even during output. Off by default.",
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
            if read_only:
                if (agent_override is not None or prompt_report or liveness_interval is not None
                        or session_limit is not None or script_failure_important):
                    raise launch_service.LaunchBail(2, "--read-only cannot be combined with agent, report or REPL options.")
                result = launch_service.read_only_launch(task, args)
            elif prompt_report:
                result = launch_service.prompt_report(task, args, agent_override)
            else:
                result = launch_service.launch(
                    task, args=args, agent_override=agent_override, liveness_interval=liveness_interval,
                    session_limit=session_limit, script_failure_important=script_failure_important,
                )
    except launch_service.LaunchBail as exc:
        if exc.reason:
            typer.secho(exc.reason, fg=typer.colors.RED, err=True)
        # An agent's Windows exit code is a DWORD; keep it exact (see
        # `process_exit_status`). Every other code passes unchanged.
        raise typer.Exit(process_exit_status(exc.code)) from exc
    if result.exit_code:
        raise typer.Exit(process_exit_status(result.exit_code))
