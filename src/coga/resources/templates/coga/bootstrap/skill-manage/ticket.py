"""Command entry point for `coga skill` and `coga skill-status`.

Both default aliases launch this script: `skill` with the user's argv, and
`skill-status` read-only with the hidden `--read-status` reader operand in
front of it. The contract lives in the sibling `ticket.md`.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import typer

from coga.config import Config, ConfigError, load_config

from skill_manager import (
    SkillManagerError,
    install_github_skill,
    install_local_skill,
    install_url_skill,
    remove_skill,
    render_update_pr_body,
    resolve_installed_skill_dir,
    status_skills,
    update_skills,
)
from skill_update_pr import SKILL_UPDATE_COMMIT_SUBJECT, run_pr_update


# The read-only `skill-status` alias passes this operand; the child cannot see
# its dispatch policy any other way.
READ_STATUS = "--read-status"
READER_OPTIONS = frozenset({"--check", "--json", "--help"})
STATUS_MOVED = "`coga skill status` moved: use `coga skill-status [--check] [--json]`."


app = typer.Typer(
    help="Install, update, and remove Coga-managed skills.",
    add_completion=False,
)
reader = typer.Typer(add_completion=False)


@app.command("install")
def install(
    source: str = typer.Argument(..., help="GitHub owner/repo or GitHub URL."),
    skill: str | None = typer.Argument(None, help="Optional skill name/path in the repo."),
) -> None:
    """Install a GitHub-backed skill through `gh skill`."""
    cfg = _writer_config()
    try:
        result = install_github_skill(cfg, source, skill)
    except SkillManagerError as exc:
        _bail(str(exc))
    typer.echo(result.message)


@app.command("install-local")
def install_local(
    path: Path = typer.Argument(
        ...,
        help="Local skill directory or bundle path (relative paths resolve "
        "against the repository root).",
    ),
    skill: str | None = typer.Argument(None, help="Optional skill name/path."),
) -> None:
    """Install an already-downloaded local skill through `gh skill --from-local`."""
    cfg = _writer_config()
    try:
        result = install_local_skill(cfg, path, skill)
    except SkillManagerError as exc:
        _bail(str(exc))
    typer.echo(result.message)


@app.command("install-url")
def install_url(
    url: str = typer.Argument(..., help="URL to a skill archive or SKILL.md file."),
    skill_or_path: str | None = typer.Argument(
        None,
        help="Path to the skill directory inside the archive when the URL has more than one.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Overwrite a locally adapted URL skill and reset Coga provenance notes.",
    ),
) -> None:
    """Download a non-GitHub URL, install locally, and preserve Coga metadata."""
    cfg = _writer_config()
    try:
        result = install_url_skill(cfg, url, skill_or_path, force=force)
    except SkillManagerError as exc:
        _bail(str(exc))
    typer.echo(result.message)


@app.command("update")
def update(
    skill: str | None = typer.Argument(None, help="Exact installed skill name/path."),
    all_skills: bool = typer.Option(
        False,
        "--all",
        help="Update all Coga-managed skills.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit structured JSON summary.",
    ),
    pr: bool = typer.Option(
        False,
        "--pr",
        help="With --all: commit the skills tree on the shared skill-update "
        "branch, push it, and open or update a draft PR.",
    ),
    pr_title: str | None = typer.Option(
        None,
        "--pr-title",
        help=f"With --pr: PR title (default {SKILL_UPDATE_COMMIT_SUBJECT!r}).",
    ),
    base: str | None = typer.Option(
        None,
        "--base",
        help="With --pr: base branch, defaulting to the current branch.",
    ),
    remote: str | None = typer.Option(
        None,
        "--remote",
        help="With --pr: remote to push to (default origin).",
    ),
) -> None:
    """Update one skill or every managed skill, optionally as a draft PR."""
    if not pr and (pr_title is not None or base is not None or remote is not None):
        _bail("--pr-title, --base and --remote require --pr.")
    if pr and not all_skills:
        _bail("--pr requires --all.")
    if pr and skill is not None:
        _bail("--pr updates every managed skill; drop the skill argument.")
    cfg = _writer_config()
    try:
        if pr:
            summary = run_pr_update(
                cfg,
                title=SKILL_UPDATE_COMMIT_SUBJECT if pr_title is None else pr_title,
                base=base,
                remote="origin" if remote is None else remote,
            )
        else:
            summary = update_skills(cfg, skill, all_skills=all_skills)
    except (SkillManagerError, OSError, ValueError) as exc:
        _bail(str(exc))

    if json_output:
        json.dump(summary.to_dict(), sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        typer.echo(render_update_pr_body(summary))


@app.command("remove")
def remove(
    skill: str = typer.Argument(..., help="Exact installed skill name/path."),
) -> None:
    """Remove one exact installed skill path, leaving a git-visible delete."""
    cfg = _writer_config()
    try:
        target = resolve_installed_skill_dir(cfg, skill)
        typer.echo(f"Removing {target}")
        remove_skill(cfg, skill)
    except SkillManagerError as exc:
        _bail(str(exc))
    typer.echo(f"Removed {skill}")


@reader.command()
def status(
    check: bool = typer.Option(
        False,
        "--check",
        help="Fetch URL-backed sources to check update availability.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit structured JSON status.",
    ),
) -> None:
    """Summarize installed skills and their recorded source metadata."""
    _refuse_help_marker()
    try:
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        _bail(str(exc))
    try:
        results = status_skills(cfg, check=check)
    except SkillManagerError as exc:
        _bail(str(exc))

    if json_output:
        json.dump([result.__dict__ for result in results], sys.stdout, indent=2)
        sys.stdout.write("\n")
        return

    if not results:
        typer.echo("No installed skills found.")
        return
    for result in results:
        typer.echo(
            f"{result.name}: {result.status} ({result.source_type}) - {result.message}"
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Route argv to the reader or the writers; return the exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == [READ_STATUS]:
        rest = args[1:]
        extra = [arg for arg in rest if arg not in READER_OPTIONS]
        if extra:
            return _refuse(
                "`coga skill-status` is read-only and takes only --check and "
                f"--json; got {' '.join(extra)}. Writers run through `coga skill`."
            )
        return _run(reader, rest, "coga skill-status")
    positionals = [arg for arg in args if not arg.startswith("-")]
    if positionals and positionals[0] == "status":
        return _refuse(STATUS_MOVED)
    if not args:
        _run(app, ["--help"], "coga skill")
        return 2
    return _run(app, args, "coga skill")


def _run(target: typer.Typer, args: list[str], prog_name: str) -> int:
    try:
        target(args=args, prog_name=prog_name)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    return 0


def _writer_config() -> Config:
    _refuse_help_marker()
    try:
        return load_config(require_user=True)
    except ConfigError as exc:
        _bail(str(exc))


def _refuse_help_marker() -> None:
    # A value-taking option can swallow `--help`; never run effects then.
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)


def _refuse(msg: str) -> int:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    return 2


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(2)


if __name__ == "__main__":
    raise SystemExit(main())
