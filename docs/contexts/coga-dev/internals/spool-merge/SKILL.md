---
name: coga-dev/internals/spool-merge
description: Local audit-log appends and megalaunch dependency events.
---

# Append to the audit log

`logfile.append_log` appends each encoded event to the ticket’s `events.log`
or the session log, adding a separating LF when needed. Each log has one
writer, so no log is merged or compacted; `coga/git` ("Logs") owns the
layout and the publication backstop.

During megalaunch's dependency drain, `bootstrap/megalaunch/ticket.py` appends an
event after each successful local ticket update:

- `_resolve_partial_dependency_blockers` records `resolved finished dependency
  blockers (still blocked)` as `megalaunch` after updating the blackboard.
  The ticket stays blocked and the drain uses no launch attempt.
- `_release_for_launch` validates and writes the active ticket with its
  blocker answers and launch preparation in one write, then records
  `unblocked (blocked → active) — coga megalaunch resolved finished
  dependency …` as `system`.
