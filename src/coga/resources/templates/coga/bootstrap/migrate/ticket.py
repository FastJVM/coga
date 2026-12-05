"""Repository migrations for adopting repos, owned by bootstrap/migrate.

An ordered list of steps. Each step plans its changes from the work tree
(`plan`) and performs them (`apply`). Report mode prints the plan and writes
nothing; `--apply` performs it. A step whose plan has conflicts refuses the
whole run before anything is written. A second `--apply` plans nothing.

The migration never calls task discovery (`list_tasks`): it must run on a
tree discovery refuses. It uses no Git; Git sees the renames when the user
stages them.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import typer

from coga.config import Config, ConfigError, load_config
from coga.paths import tasks_dir
from coga.tasks import loose_ticket_paths

app = typer.Typer(add_completion=False)


@dataclass(frozen=True)
class Change:
    """One planned move: `source` becomes `target` (both absolute)."""

    source: Path
    target: Path


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Step:
    name: str
    plan: Callable[[Config], Plan]
    apply: Callable[[list[Change]], None]


# --- tickets-to-directories ---------------------------------------------------


def _tree_files(root: Path) -> list[str]:
    """Every file (and file symlink) under `root`, as POSIX paths relative to it.

    Directory symlinks are listed as entries but never followed.
    """
    files: list[str] = []
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in (*names, *(d for d in dirs if (base / d).is_symlink())):
            files.append((base / name).relative_to(root).as_posix())
    return files


def plan_tickets_to_directories(cfg: Config) -> Plan:
    """Plan `X/<slug>.md -> X/<slug>/ticket.md` for every loose ticket.

    Parked (`_`-prefixed) trees are converted too. A conflict is a target
    `X/<slug>` that already exists, as a file or a directory (a plain group
    directory of that name would swallow its children into a task), or a
    symlinked ticket, which is reported rather than moved.
    """
    root = tasks_dir(cfg)
    plan = Plan()
    if not root.is_dir():
        return plan
    for rel in loose_ticket_paths(_tree_files(root), include_parked=True):
        source = root / rel
        target_dir = source.with_suffix("")
        if source.is_symlink():
            plan.conflicts.append(f"{_show(cfg, source)}: a symlinked ticket; move it by hand")
            continue
        if os.path.lexists(target_dir):
            kind = "directory" if target_dir.is_dir() else "file"
            plan.conflicts.append(
                f"{_show(cfg, source)}: {_show(cfg, target_dir)} already exists as a {kind}"
            )
            continue
        plan.changes.append(Change(source=source, target=target_dir / "ticket.md"))
    return plan


def apply_tickets_to_directories(changes: list[Change]) -> None:
    for change in changes:
        change.target.parent.mkdir()
        os.replace(change.source, change.target)


STEPS: tuple[Step, ...] = (
    Step(
        name="tickets-to-directories",
        plan=plan_tickets_to_directories,
        apply=apply_tickets_to_directories,
    ),
)


# --- command -------------------------------------------------------------------


def _show(cfg: Config, path: Path) -> str:
    try:
        return path.relative_to(cfg.repo_root).as_posix()
    except ValueError:
        return str(path)


@app.command()
def migrate(
    apply: bool = typer.Option(
        False, "--apply", help="Perform the planned changes (default: report only).",
    ),
) -> None:
    """Report, or with --apply perform, the migrations this repo still needs."""
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)
    try:
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(2)

    plans = [(step, step.plan(cfg)) for step in STEPS]
    total = sum(len(plan.changes) for _, plan in plans)
    conflicts = [(step, c) for step, plan in plans for c in plan.conflicts]

    if conflicts:
        for step, plan in plans:
            for change in plan.changes:
                typer.echo(
                    f"{step.name}: would move {_show(cfg, change.source)} -> "
                    f"{_show(cfg, change.target)}"
                )
        typer.echo("Conflicts (resolve by hand, then run again):", err=True)
        for step, conflict in conflicts:
            typer.echo(f"  {step.name}: {conflict}", err=True)
        if apply:
            typer.echo("Nothing was changed.", err=True)
        raise typer.Exit(1)

    if total == 0:
        typer.echo("Nothing to do.")
        return
    verb = "moved" if apply else "would move"
    for step, plan in plans:
        if apply:
            step.apply(plan.changes)
        for change in plan.changes:
            typer.echo(
                f"{step.name}: {verb} {_show(cfg, change.source)} -> "
                f"{_show(cfg, change.target)}"
            )
    if apply:
        typer.echo(
            f"{total} change(s) applied. Stage them with "
            f"`git add -A {_show(cfg, tasks_dir(cfg))}` and commit."
        )
    else:
        typer.echo(f"{total} change(s) planned. Run with --apply to perform them.")


if __name__ == "__main__":
    app(prog_name="coga launch bootstrap/migrate --")
