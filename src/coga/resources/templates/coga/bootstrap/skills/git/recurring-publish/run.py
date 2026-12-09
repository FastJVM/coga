"""Retry the runner's publication using its recorded checkout and paths."""

from __future__ import annotations

import sys

from coga.paths import script_skill_library

sys.path.insert(0, str(script_skill_library("git/_lib")))
from recurring_publication import retry_publication
from ticket_git import TicketGitError

if __name__ == "__main__":
    try:
        raise SystemExit(retry_publication())
    except (TicketGitError, OSError, ValueError, KeyError) as exc:
        print(f"recurring-publish: {exc}", file=sys.stderr)
        raise SystemExit(1)
