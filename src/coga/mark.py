"""Status transitions — the shared core of `coga mark` and lifecycle callers.

These finalizers mutate ticket frontmatter, append a repo-global `log.md`
line (tagged by task ref), and echo
the local outcome. Terminal outcomes post live to Slack as they happen;
`blocked` posts its ask. The CLI
commands and the auto-merge scanner all reuse the same helpers so the on-disk
shape stays identical regardless of who triggered the transition.

`advance_step` lives in `coga.bump` — that's the workflow plane. Launch
readiness (freezing a workflow, seeding a step) lives in `coga.readiness`;
no transition here "activates" a ticket.
"""

from __future__ import annotations

import sys

import typer

from coga.config import Config
from coga.lifecycle import CANCELABLE_STATUSES
from coga.logfile import append_log
from coga.period_state import (
    StateSnapshot,
    read_snapshot,
    stale_keys,
)
from coga.notification import notify, post
from coga.tasks import TaskRef
from coga.ticket import Ticket
from coga.validate import assert_task_valid

# Workflows with no push/PR step: finishing one with committed product code
# strands that code off the control branch. Kept as a set so the guard can grow
# to other bodyless flows without touching the call site.
_NO_PR_WORKFLOWS = {"direct/body"}


def mark_done(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    actor: str,
    log_message: str,
    slack_text: str,
    image_url: str | None = None,
    echo: str | None = None,
    force: bool = False,
    strict: bool = False,
) -> None:
    """Flip a ticket to `done`: write frontmatter, log, notify.

    `done` is the routine outcome Slack still needs, so it routes through
    `notification.notify`, which posts `slack_text` live (image and all).

    `echo` is the stdout line printed before the notify (so the local outcome
    is visible even if a live post crashes). Pass `None` to suppress — used by
    quiet auto-bump paths such as launch-time freshness checks.

    """
    owner = ticket.owner or cfg.current_user
    # Validate the prospective close before committing it, the way
    # `mark canceled` already does. An `other-agent` step that cannot resolve
    # against this machine's `[agents.*]` is a config fact rather than
    # something this write caused, so validating afterwards would leave a
    # ticket marked done on disk with no audit entry and no sync — on the very
    # tickets an operator is only trying to close.
    prospective = Ticket(frontmatter=dict(ticket.frontmatter), body=ticket.body)
    prospective.frontmatter["status"] = "done"
    prospective.frontmatter.pop("step", None)
    assert_task_valid(cfg, ref, action="mark done", ticket_override=prospective)
    ticket.frontmatter = prospective.frontmatter
    ticket.write(ref.ticket_path)
    append_log(cfg, ref.id_slug, actor, log_message)
    snapshot = read_snapshot(ref.path)
    if echo is not None:
        typer.echo(echo)
    notify(
        cfg, slack_text, kind="done", owner=owner, task_path=ref.path,
        image_url=image_url, fatal=False,
    )
    _warn_if_state_not_advanced(cfg, ref, ticket, owner, snapshot)


class CancellationError(RuntimeError):
    """A requested transition would violate cancellation semantics."""


def mark_canceled(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    actor: str,
    reason: str,
    slack_text: str,
    image_url: str | None = None,
    echo: str | None = None,
) -> None:
    """Flip any non-terminal ticket to ``canceled`` and record why.

    The reason is required in this shared layer, not only by Typer, so an
    internal caller cannot create an illegible cancellation. Cancellation
    clears ``step:`` like completion but deliberately leaves the body and
    blackboard untouched; an unresolved blocker therefore remains historical
    context while the ticket itself becomes terminal.
    """
    reason = reason.strip()
    if not reason:
        raise CancellationError("cancellation reason cannot be empty")
    if ticket.status not in CANCELABLE_STATUSES:
        raise CancellationError(
            f"status {ticket.status!r} cannot transition to 'canceled'"
        )

    prior_status = ticket.status
    owner = ticket.owner or cfg.current_user
    prospective = Ticket(frontmatter=dict(ticket.frontmatter), body=ticket.body)
    prospective.frontmatter["status"] = "canceled"
    prospective.frontmatter.pop("step", None)
    assert_task_valid(
        cfg,
        ref,
        action="mark canceled",
        ticket_override=prospective,
    )
    ticket.frontmatter = prospective.frontmatter
    ticket.write(ref.ticket_path)
    append_log(
        cfg,
        ref.id_slug,
        actor,
        f"canceled ({prior_status} → canceled): {reason}",
    )
    if echo is not None:
        typer.echo(echo)
    notify(
        cfg,
        slack_text,
        kind="canceled",
        owner=owner,
        task_path=ref.path,
        image_url=image_url,
        fatal=False,
    )


def _warn_if_state_not_advanced(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    owner: str,
    snapshot: StateSnapshot | None,
) -> None:
    """Flag a period task that completed without advancing its declared state.

    A recurring task can declare the blackboard keys it owns (`state_keys:`);
    the creator snapshots their values into the period task. If a declared
    key still equals that snapshot when the run finishes, the run did the work
    but never recorded its high-water mark — the next firing will redo the same
    range. Warn locally and broadcast an important alert.

    No-op for any task without a snapshot — i.e. every non-recurring task. This
    is advisory only: it runs after the transition has already committed, and a
    failed broadcast must never turn a successful `mark done` into an error.
    """
    if snapshot is None:
        return
    stale = stale_keys(cfg, snapshot)
    if not stale:
        return

    keys = ", ".join(stale)
    typer.echo(
        f"⚠ declared state key(s) {keys} did not advance this run. The parent "
        f"recurring task's blackboard still holds the value this period started "
        f"with, so the next firing will redo the same range. Record state before "
        f"finishing (or record an explicit skip)."
    )

    try:
        post(
            cfg,
            f"⚠ {ref.id_slug} finished without advancing declared state "
            f"({keys}) — next run may duplicate work.",
            task_path=ref.path,
            owner=owner,
            important=True,
        )
    except Exception as exc:  # advisory broadcast — never break completion
        sys.stderr.write(f"[period-state] FYI broadcast failed: {exc}\n")


def mark_blocked(
    cfg: Config,
    ref: TaskRef,
    ticket: Ticket,
    *,
    actor: str,
    log_message: str,
    slack_text: str,
    image_url: str | None = None,
    echo: str | None = None,
) -> None:
    """Flip a ticket to `blocked` without changing its workflow step."""
    owner = ticket.owner or cfg.current_user
    ticket.frontmatter["status"] = "blocked"
    assert_task_valid(cfg, ref, action="mark blocked", ticket_override=ticket)
    ticket.write(ref.ticket_path)
    append_log(cfg, ref.id_slug, actor, log_message)
    if echo is not None:
        typer.echo(echo)
    post(
        cfg,
        slack_text,
        task_path=ref.path,
        owner=owner,
        image_url=image_url,
        # `coga block` ends the session: a Slack outage must not keep the
        # blocked ticket's agent REPL alive to its idle timeout.
        fatal=False,
    )


__all__ = [
    "mark_blocked",
    "mark_done",
    "mark_canceled",
    "CancellationError",
]
