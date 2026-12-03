"""Raw draft-ticket creating for `coga create`.

Leaves the new ticket as `draft`. Does not post to Slack and does not launch
an agent. For guided authoring use `coga ticket`; to start work, mark the
ticket active and then launch it.

The positional reads like the task ref it becomes: a `/` separates an optional
sub-directory path from the title leaf, so `coga create "v2/Build the flow"`
lands the ticket at `tasks/v2/build-the-flow` (referenced as
`v2/build-the-flow`), and `marketing/social/relaunch` nests deeper. No slash
means a top-level create. A `_`-prefixed directory such as `_v2/` is parked:
discovery skips it, so a ticket created there is kept but never listed.

`--workflow` is optional: a workflow-less draft is a valid authoring
intermediate, it just can't be activated. `coga mark active` refuses a
ticket with no workflow (workflow-less tickets can never be `coga bump`ed),
so add a `workflow:` before activating, or pass `--workflow` up front.

`--description` and `--owner` are optional too, so one command can scaffold a
described, correctly-owned draft. `--description` fills the ticket's
`## Description` section; `--owner` sets `owner:` to a coga name instead of
the local `user`, which is also the operator every human-role step derives.
A description carrying a level-2 heading line or
the blackboard fence line is refused before anything is written, since either
would break the ticket's section/fence structure.
"""

from __future__ import annotations

import sys

import typer

from coga.config import ConfigError, load_config
from coga.create import create_draft
from coga.paths import RepoResourceUnreadable
from coga.validate import TaskValidationError
from coga.workflow import WorkflowError


def create(
    title: str = typer.Argument(
        ...,
        help=(
            "Title for the new ticket. Prefix with a sub-directory path to "
            "place it there: 'v2/Build the flow' lands at tasks/v2/, "
            "'marketing/social/relaunch' nests deeper. No slash = top level. "
            "A '_'-prefixed directory ('_v2/Some wish') is parked: the ticket "
            "is kept and synced but never listed, launched, or validated."
        ),
    ),
    workflow: str | None = typer.Option(
        None,
        "--workflow",
        help=(
            "Workflow name (path under coga/workflows/) to attach. "
            "Optional, but a workflow-less draft can't be activated until "
            "one is added."
        ),
    ),
    description: str | None = typer.Option(
        None,
        "--description",
        help=(
            "Short text for the new ticket's '## Description' section. May "
            "not contain a '## ' heading line or the blackboard fence line. "
            "Omit it only for a bare capture in a parked '_'-prefixed "
            "directory such as '_v2/'; 'coga validate' reports a live ticket "
            "with an empty description as 'empty-description'."
        ),
    ),
    owner: str | None = typer.Option(
        None,
        "--owner",
        help=(
            "Coga name to own the ticket. Defaults to `user` from "
            "coga.local.toml."
        ),
    ),
) -> None:
    """Create a new raw draft ticket."""
    try:
        cfg = load_config()
        result = create_draft(
            cfg=cfg, title=title, workflow=workflow, description=description, owner=owner
        )
    except (
        ConfigError, TaskValidationError, ValueError, RepoResourceUnreadable, WorkflowError,
    ) as exc:
        _bail(str(exc))
    typer.echo(f"{result['slug']}: created (draft)")


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(2)
