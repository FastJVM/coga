---
schedule: "0 4 * * 1"
title: Trim retained audit history
run_when_inactive: true
workflow: trim-log/run
---

## Description

Run the reserved `ticket.py` headlessly every Monday at 04:00 in the sweeping
process's local timezone, including inactive repos. It invokes the installed
`coga_edge.trim_log` and completes disabled, empty and unchanged periods too.

### Retention

Trimming is on by default: shared `[log].retention_days = 30`; `0` disables it.
Delete only complete events strictly before local midnight on today minus the
window, capturing today once per attempt. Git history is the archive; no
archive file is created. This is a soft age bound. Keep the exact boundary,
future events, and these exceptions:

- Complete history of every discovered ticket still on disk, in every status.
- Movement still unread by an installed phone-home cursor with an identity.
- Opaque, malformed, invalid-encoding and incomplete data, and the event
  boundary needed to keep task-history attribution unchanged.

Legacy continuations travel with their event. Surviving bytes, order,
duplicates and v1 escaping stay intact. `recurring/<name>` lines are
ordinary history. A malformed inventory or incompatible cursor refuses and
records a prerequisite, and so does any enabled template whose old
serviced-period ledger lines are not yet migrated into its `## Recurring`
section ([upgrading](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md#upgrading-from-the-log-ledger)),
so trimming never erases them first. Local calendar days
match the timezone-free log envelope; this is not an elapsed-hour guarantee
across DST or writers in different zones. Usage still filters by JSON `ts`.
Reports before the window can be incomplete and do not read Git automatically.

### Transaction and completion

Trim plans removals from one read of the local `coga/log.md` (ticket,
retired and session logs are not trimmed), then replaces it
atomically with `replace_log`: events appended since planning are kept, and a
log whose planned prefix changed is refused. A pending phone-home cursor
migration is written just before the replacement. There is no publication,
control history or receipt; commit the result with ordinary Git. Any failure
appends `Trim failed: ...` to the period blackboard and exits 2 without
completing the step; success bumps the period through the CLI.

The run report includes removed and retained counts/bytes; no-change needs no
maintenance commit. See the persistent
[operations guide](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/trim-log/operations.md)
for explicit adoption, native Git conflict recovery and interrupted runs.

<!-- coga:blackboard -->

No cross-run cursor belongs to this template.
