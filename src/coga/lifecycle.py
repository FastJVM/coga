"""Shared ticket lifecycle vocabulary.

Status transitions still live in their owning commands/modules. This module
only names the values and the terminal subset so validators, read views, git
guards, and launchers do not each grow a slightly different status enum.
"""

from __future__ import annotations


VALID_STATUSES: frozenset[str] = frozenset(
    {"active", "blocked", "done", "canceled"}
)

# Statuses that were removed, mapped to the rewrite that replaces them.
# Validation names the rewrite instead of a bare "unknown status" error. The
# bulk migration is `simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta`.
REMOVED_STATUS_MIGRATIONS: dict[str, str] = {
    "draft": "set `status: active`; launch checks readiness",
    "paused": "set `status: blocked` and record the reason with `coga block`",
}

TERMINAL_STATUSES: frozenset[str] = frozenset({"done", "canceled"})

CANCELABLE_STATUSES: frozenset[str] = VALID_STATUSES - TERMINAL_STATUSES

# Stable human-facing order for `coga status` totals.
STATUS_DISPLAY_ORDER: tuple[str, ...] = (
    "blocked",
    "active",
    "done",
    "canceled",
)


__all__ = [
    "VALID_STATUSES",
    "TERMINAL_STATUSES",
    "REMOVED_STATUS_MIGRATIONS",
    "CANCELABLE_STATUSES",
    "STATUS_DISPLAY_ORDER",
]
