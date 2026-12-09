---
name: coga-dev/internals/spool-merge
description: Local audit-log appends, megalaunch dependency events, Git union merges, and compaction.
---

# Append and compact the audit log

`logfile.append_log` appends each encoded event to the ticket’s `events.log`
or the session log, adding a separating LF when needed. Each log has one
writer. The legacy `coga/log.md` retains its Git union driver. The trim-log
ticket’s `trim` function
selects eligible events from a snapshot and `logfile.replace_log` reads the
latest tail immediately before the atomic replacement. The remaining race
and operator conventions are documented in `coga/git`.

During megalaunch's dependency drain, `bootstrap/megalaunch/ticket.py` appends an
event after each successful local ticket update:

- `_resolve_partial_dependency_blockers` records `resolved finished dependency
  blockers (still blocked)` as `megalaunch` after updating the blackboard.
  The ticket stays blocked and the drain uses no launch attempt.
- `_release_for_launch` validates and writes the active ticket with its
  blocker answers and launch preparation in one write, then records
  `unblocked (blocked → active) — coga megalaunch resolved finished
  dependency …` as `system`.
