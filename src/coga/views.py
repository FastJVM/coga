"""Shared activity clocks and derived operator cells for task views."""

from __future__ import annotations

from datetime import datetime

from coga.config import Config
from coga.logfile import last_activity_for
from coga.tasks import TaskRef
from coga.ticket import Ticket


def last_updated_map(cfg: Config, refs: list[TaskRef]) -> dict[str, datetime]:
    """Latest event per listed ticket, from its own `events.log`."""
    return last_activity_for(cfg, {ref.id_slug: ref.path for ref in refs})


def operator_cell(cfg: Config, ref: TaskRef, ticket: Ticket) -> str:
    """The derived-operator column for one row.

    Never raises and never consults the network: a single ticket with a broken
    frozen workflow must show a visible diagnostic in its own row rather than
    taking down the whole listing. A terminal task shows a dash — it has no
    current operator. A ticket that has not chosen an agent shows the one
    launch preparation would select, marked so it does not read as already decided.
    """
    from coga.bump import OperatorResolutionError, resolve_operator

    try:
        operator = resolve_operator(cfg, ref, ticket)
    except OperatorResolutionError:
        try:
            operator = resolve_operator(
                cfg, ref, ticket, allow_prospective_default=True
            )
        except OperatorResolutionError:
            return "(unresolved)"
        return f"{operator.name}?" if operator is not None else "-"
    return operator.name if operator is not None else "-"
