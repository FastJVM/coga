"""`coga close-merged` — close owner-gate tickets whose pull request merged.

The script half of the stateless `bootstrap/close-merged` command ticket,
reached by the default `close-merged = "launch bootstrap/close-merged --"`
alias. `ticket.md` beside it owns the behavior; this file implements it over
`gh pr view` and `coga mark done`, so nothing here writes a ticket.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import typer

from coga.blackboard import read_dev_fields
from coga.bump import effective_step_role
from coga.config import Config, ConfigError, load_config
from coga.recurring_checkout import recurring_target
from coga.repl_supervisor import (
    EXPECTED_AGENT_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_TASK_ENV,
    SENTINEL_ENV,
)
from coga.task_env import SCRIPT_READ_ONLY_ENV, TASK_ENV_KEYS
from coga.taskfile import TaskFileError, split_body
from coga.tasks import TaskLayoutError, TaskRef, list_tasks, read_ticket
from coga.ticket import Ticket, TicketError


PR_STATES = ("OPEN", "CLOSED", "MERGED")

app = typer.Typer(add_completion=False)


class Stop(Exception):
    """Ends the run with `code` after the partial summary."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Candidate:
    ref: TaskRef
    ticket: Ticket
    url: str
    base: str
    remote: str

    @property
    def slug(self) -> str:
        return self.ref.id_slug


def at_final_owner_gate(ticket: Ticket) -> bool:
    """True when the ticket sits on its workflow's last step, held by its owner."""
    workflow = ticket.workflow
    index = ticket.step_index()
    if not isinstance(workflow, dict) or index is None:
        return False
    steps = workflow.get("steps") or []
    return index == len(steps) and effective_step_role(steps, index) == "owner"


def classify(
    state: str, c: Candidate, *, user: str, branch: str, remote: str | None,
) -> tuple[str, str]:
    """Decide one candidate: (`close` | `report` | `open`, message)."""
    if state == "OPEN":
        return "open", ""
    if state == "CLOSED":
        return "report", f"{c.slug}: PR closed without merge: {c.url}"
    if c.ticket.status == "blocked":
        return "report", (
            f"{c.slug}: PR merged but ticket is blocked; unblock it first, "
            f"then rerun or mark done by hand ({c.url})"
        )
    if c.ticket.owner != user:
        return "report", f"{c.slug}: PR merged but owner is {c.ticket.owner or '-'}, not {user} ({c.url})"
    if not at_final_owner_gate(c.ticket):
        return "report", (
            f"{c.slug}: PR merged but ticket is at step {c.ticket.step or '-'}, not its "
            f"final owner gate; finish the workflow or mark done by hand ({c.url})"
        )
    if remote and (c.remote, c.base) != (remote, branch):
        return "report", (
            f"{c.slug}: PR merged but recurring publishes to `{remote}/{branch}`, "
            f"ticket targets `{c.remote}/{c.base}` ({c.url})"
        )
    if c.base != branch:
        return "report", (
            f"{c.slug}: PR merged but the checkout is on `{branch}`, not its base "
            f"`{c.base}`; switch to `{c.base}` and rerun ({c.url})"
        )
    return "close", f"{c.slug}: PR merged: {c.url}"


def candidates(cfg: Config) -> list[Candidate]:
    """Live tickets whose `## Dev` records a PR, in discovery order."""
    found: list[Candidate] = []
    for ref in list_tasks(cfg):
        ticket = read_ticket(ref)
        if ticket.status not in ("active", "blocked"):
            continue
        _, blackboard = split_body(ticket.body)
        fields = read_dev_fields(blackboard or "")
        url = fields.get("pr")
        if not url:
            continue
        missing = [key for key in ("base", "remote") if not fields.get(key)]
        if missing:
            raise Stop(f"{ref.id_slug}: `## Dev` records pr: without {' or '.join(m + ':' for m in missing)}")
        found.append(Candidate(ref, ticket, url, fields["base"], fields["remote"]))
    return found


def pr_state(top: str, slug: str, url: str) -> str:
    label = f"{slug}: `gh pr view {url}`"
    try:
        result = subprocess.run(
            ["gh", "pr", "view", url, "--json", "state"],
            cwd=top, capture_output=True, encoding="utf-8", errors="replace",
        )
    except OSError as exc:
        raise Stop(f"{label} failed: {exc}") from exc
    stderr = result.stderr.strip()
    if result.returncode != 0:
        raise Stop(f"{label} exited {result.returncode}: {stderr}")
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise Stop(f"{label} returned invalid JSON: {exc} {stderr}") from exc
    state = response.get("state") if isinstance(response, dict) else None
    if state not in PR_STATES:
        raise Stop(f"{label} returned unknown state {state!r} {stderr}".rstrip())
    return state


def mark_done(root: Path, slug: str, url: str) -> int:
    """Run `coga mark done` as its own process; it writes, logs and runs `exit`."""
    env = os.environ.copy()
    for key in (*TASK_ENV_KEYS, "COGA_SUPERVISED", SENTINEL_ENV,
                EXPECTED_TASK_ENV, EXPECTED_STEP_ENV, EXPECTED_AGENT_ENV):
        env.pop(key, None)
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", "mark", "done", slug, "--message", f"PR merged: {url}"],
        cwd=root, env=env,
    ).returncode


def git(top: str, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=top, capture_output=True, text=True, check=True,
    ).stdout.strip()


@app.command()
def close_merged(
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print what would be closed and reported; close nothing.",
    ),
) -> None:
    """Close active tickets at their final owner gate whose PR merged."""
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)
    if os.environ.get(SCRIPT_READ_ONLY_ENV) == "1" and not dry_run:
        _bail("close-merged writes tickets; a read-only launch needs --dry-run")
    try:
        root = os.environ.get("COGA_COGA_OS_ROOT")
        cfg = load_config(Path(root) if root else None)
    except ConfigError as exc:
        _bail(str(exc))
    top = git(str(cfg.repo_root), "rev-parse", "--show-toplevel")
    checkout = git(top, "branch", "--show-current")
    target = recurring_target(cfg.repo_root)
    if target and checkout:
        _bail("Recurring worktree left detached HEAD; return to the fetched base")
    if not target and not checkout:
        _bail("HEAD is detached; switch to the base branch and rerun")
    remote, branch = target or (None, checkout)

    closed: list[str] = []
    reports: list[str] = []
    open_count = 0
    verb = "would close" if dry_run else "closed"
    try:
        for c in candidates(cfg):
            action, message = classify(
                pr_state(top, c.slug, c.url), c, user=cfg.current_user, branch=branch, remote=remote,
            )
            if action == "open":
                open_count += 1
            elif action == "report":
                reports.append(message)
            else:
                if not dry_run:
                    # A previous ticket's exit can fast-forward the checkout.
                    if read_ticket(c.ref) != c.ticket:
                        raise Stop(f"{c.slug}: ticket changed since discovery; rerun close-merged")
                    if git(top, "branch", "--show-current") != checkout:
                        raise Stop(f"{c.slug}: checkout left `{c.base}`; rerun on that branch")
                    code = mark_done(cfg.repo_root, c.slug, c.url)
                    if code != 0:
                        raise Stop(f"{c.slug}: `coga mark done` exited {code}", code)
                closed.append(c.slug)
                typer.echo(f"close-merged: {verb} {message}")
    except (Stop, TaskLayoutError, TicketError, TaskFileError) as exc:
        _summary(verb, closed, reports, open_count)
        if closed:
            typer.echo(f"close-merged: already {verb}: {', '.join(closed)}", err=True)
        typer.secho(f"close-merged: stopped: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(getattr(exc, "code", 1))
    _summary(verb, closed, reports, open_count)


def _summary(verb: str, closed: list[str], reports: list[str], open_count: int) -> None:
    for line in reports:
        typer.echo(f"close-merged: report {line}")
    typer.echo(
        f"close-merged: {len(closed)} {verb}, {len(reports)} reported, {open_count} open"
    )


def _bail(msg: str) -> NoReturn:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(2)


if __name__ == "__main__":
    app(prog_name="coga close-merged")
