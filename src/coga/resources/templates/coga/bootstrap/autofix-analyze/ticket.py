"""`coga autofix-analyze` — re-analyze a recorded recurring run.

The script half of the stateless `bootstrap/autofix-analyze` command ticket,
reached by the default `autofix-analyze = "launch bootstrap/autofix-analyze --"`
alias. The sweep calls the analysis in-process after every run; this replays
it over a run log already on disk, so an operator can re-run a finding by hand
(or from another scheduler) without re-running the sweep that produced it.
`ticket.md` beside it describes the command.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import typer

from coga.config import Config, ConfigError, load_config
from coga.notification import post
from coga.recurring_autofix import (
    AutofixUnavailable,
    analyze_record,
    create_autofix_ticket,
)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="coga autofix-analyze",
        description="Analyze a recorded recurring run and ticket any problem.",
    )
    parser.add_argument(
        "run_log",
        nargs="?",
        help="Path to a run log written by a sweep. Defaults to the most "
        "recent one under .coga/recurring-runs/.",
    )
    parser.add_argument("--agent")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the analysis without creating a ticket.",
    )
    args = parser.parse_args(argv)
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        # `--help` was consumed as an option value: fail before any effect.
        return 2

    try:
        cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]))
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        return 2

    path = resolve_run_log(cfg, args.run_log)
    if path is None:
        typer.secho(
            "No run log to analyze — pass a path, or run `coga recurring` "
            "first to produce one under .coga/recurring-runs/.",
            fg=typer.colors.RED,
            err=True,
        )
        return 2

    record_text = path.read_text(encoding="utf-8")
    try:
        analysis = analyze_record(cfg, record_text, agent_override=args.agent)
    except (AutofixUnavailable, ConfigError) as exc:
        typer.secho(
            f"Autofix: analysis skipped — {exc}", fg=typer.colors.RED, err=True
        )
        return 1

    if analysis.verdict == "ok":
        typer.echo(f"{path.name}: no problem found.")
        return 0
    if analysis.verdict == "duplicate":
        typer.echo(
            f"{path.name}: already tracked by "
            f"{analysis.duplicate_of or 'an open autofix ticket'}."
        )
        return 0

    if args.dry_run:
        typer.echo(f"{path.name}: problem — {analysis.title}\n\n{analysis.body}")
        return 0

    slug, task_dir = create_autofix_ticket(cfg, analysis, run_log=record_text)
    typer.echo(f"{path.name}: created {slug} — {analysis.title}")
    try:
        post(
            cfg,
            f"🩹 autofix created *{slug}* \"{analysis.title}\" from {path.name}",
            task_path=task_dir,
            owner=cfg.current_user,
        )
    except typer.Exit as exc:
        return exc.exit_code
    return 0


def resolve_run_log(cfg: Config, given: str | None) -> Path | None:
    """The record to analyze: ``given``, else the newest sweep log by name.

    Launch runs this script from the repo root, so a relative ``given``
    resolves against the caller's directory, which launch passes as
    ``COGA_INVOCATION_CWD``.
    """
    if given:
        path = Path(given).expanduser()
        caller = os.environ.get("COGA_INVOCATION_CWD")
        if not path.is_absolute() and caller:
            path = Path(caller) / path
        return path if path.is_file() else None
    runs = cfg.repo_root / ".coga" / "recurring-runs"
    if not runs.is_dir():
        return None
    logs = sorted(runs.glob("*.md"))
    return logs[-1] if logs else None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
