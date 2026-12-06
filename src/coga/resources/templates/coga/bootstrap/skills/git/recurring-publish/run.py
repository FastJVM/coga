"""Retry the runner's publication using its recorded checkout and paths."""

from __future__ import annotations

import sys

from coga_edge.recurring_publication import retry_publication
from coga_edge.ticket_git import TicketGitError

if __name__ == "__main__":
    try:
        raise SystemExit(retry_publication())
    except (TicketGitError, OSError, ValueError, KeyError) as exc:
        print(f"recurring-publish: {exc}", file=sys.stderr)
        raise SystemExit(1)
