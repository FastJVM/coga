# Replace the shared audit log with per-ticket and per-session logs

These tickets replace the single shared `coga/log.md` with one log per ticket
and one per session. They come from the design session with the owner on
2026-12-04 that replaced `simplify/4-design-git-handling-of-ticket-state` and
absorbed `simplify/9-stop-leaving-the-audit-log-uncommitted`. Both of those
tickets were deleted; read them from Git history with the recipe in
`coga/tickets/discovery`.

## Why

Every command appends to `coga/log.md` in the working tree, so it is always
dirty. It has to be carried across every branch switch
(`ticket_git.TicketPaths.carried`, megalaunch `_restore_live_state`) and merged
line by line at publish time (`ticket_git.merged_log`, `fast_forward_base`'s
prefix check). Lines that no step exit publishes stay uncommitted
indefinitely. Drafts made by `coga create` stay untracked for the same reason:
nothing publishes Coga state at session end. An earlier design, a Git-ignored
`log.pending` buffer flushed to the shared log, drew six must-fix findings.
Most came from two writers publishing to one shared file. When every writer
has its own file, that problem goes away.

## Owner decisions (2026-12-04)

- The log exists for **reporting and bug detection**: errors, token counts,
  usage.
- **Every ticket is directory-form.** A ticket's events go to
  `<ticket dir>/events.log` (not `log`, which could collide with a child group
  named `log`), and publish with the ticket at each step exit. File-form code
  paths are deleted.
- **A ticket's log outlives the ticket.** Retiring or deleting a ticket first
  moves its `events.log` to `coga/log/retired/<ref>.log`, so usage and cost
  history survive Dream's weekly retirement.
- **One writer per ticket log.** Only one checkout holds a ticket at a time.
  As a backstop, a publish refuses when the remote's copy of a ticket log is
  not a prefix of the local one. There is no line merge.
- **Events with no ticket** go to `coga/log/<session-id>.log`, one file per
  session. It is **tracked, not ignored**, because a recurring job analyzes
  these files for bugs.
- **Session end publishes everything the session left.** This covers the
  session log, ticket-log lines written after a ticket's final exit (usage,
  `script exited`, slack, owner, unblock), and other unpublished ticket state
  such as `coga create` drafts and hand edits. The publisher is the outermost
  `coga` process.
- **Reports collate the files:** ticket logs, retired logs, session logs, and
  the frozen legacy `coga/log.md`.
- **Correctness state moves out of the log:** the recurring serviced-period
  ledger moves to the recurring template, and creation time becomes a
  `created:` frontmatter field. Some readers that remain still change behavior,
  not just reports: the paused-provenance scan (how the sweep treats watchdog
  pauses) and idle detection (`recurring_activity.check_activity`). They must
  keep working on the collated view.
- **One general migration for every repo**, adopters included: one
  idempotent command (report by default, `--apply` to write). Ticket 1 ships
  its ticket-conversion step. Ticket 5 completes it with the log steps and
  makes adopters aware of it.
- **Docs change in the PR that changes the behavior.** Ticket 6 only removes
  leftovers.

## Owner decisions (2026-12-07 and 2026-12-14, ticket 5)

- **Drop the legacy history; do not split `coga/log.md`.** The migration
  keeps only `created:` and `serviced_period:`, best-effort, then deletes the
  file. Its committed history stays in Git; unpublished lines are lost. There
  is no backfill into `events.log` or `coga/log/retired/`. This supersedes
  "reports collate the frozen legacy `coga/log.md`" above once a repo has
  migrated.
- **The migration is best-effort and Git-free.** Nothing in the log refuses
  the run; the operator commits the result. Each checkout runs it; no
  reconciliation code for other clones or ticket branches.

## Readers of `coga/log.md` today (verified 2026-12-04, ticket 2 rows updated 2026-12-06, ticket 3 rows 2026-12-07)

| Reader | Use |
|---|---|
| `usage.load_records` | token and cost reporting. **Collates** (ticket 3): every log file (`logfile.log_files`) |
| `recurring.LegacyLedger` | **moved** (`e18db97f4`): the serviced period now lives in the template's `## Recurring` / `serviced_period:` state. `LegacyLedger` only guards against an unmigrated legacy ledger and reads nothing when the log is absent; tickets 5 and 6 retire it |
| `logfile.first_activity_map` → `service_order.creation_times` | megalaunch order, `coga status --order-by created`. **Fallback only** (ticket 2): `created:` frontmatter wins; the log is read for tickets that predate the field until ticket 5 backfills them |
| `logfile.last_activity_map` → `recurring_activity.check_activity` | idle-repo detection. **Collates** (ticket 3): every log file, maximum timestamp per ref |
| `views.last_updated_map` | `coga status` updated column. Ticket 3: `logfile.last_activity_for` reads the listed tickets' `events.log` plus `coga/log.md` once |
| `logfile.task_log_lines` | `coga show` history. Ticket 3: the ticket's `events.log` plus its `coga/log.md` lines, sorted by timestamp. Ticket 4: session logs are not read, so `coga show recurring/<name>` no longer lists new sweep outcomes (owner-accepted) |
| ~~`recurring`'s paused-provenance scan~~ | **removed** (`e18db97f4`) |
| `coga_edge.phone_home` | telemetry. **Collates** (ticket 3): movement count reads every log file; the cursor stays on `coga/log.md` |
| `coga_edge.trim_log` via `log_retention` | retention trimming; `coga/log.md` only |
| `logfile.iter_log_messages` → `LegacyLedger`, `migrate_recurring_state` | legacy ledger lines; `coga/log.md` only. `iter_log_messages_reverse` is deleted (ticket 3) |

After `bootstrap/migrate -- --apply` (ticket 5) `coga/log.md` is gone: every
reader above that still names it reads nothing from it, and base publishers
no longer recreate it. Ticket 6 deletes those readers.

All writers go through `logfile.append_log` (the ticket's `events.log`, else the session log `coga/log/<session-id>.log`) or, for recurring sweep outcomes, `logfile.append_session_log` (always the session log). Ticket 4: no command appends to `coga/log.md`; it is frozen legacy until tickets 5 and 6.

## Order

1. Directory form for every ticket, with the migration's conversion step, run on this repo and the fixtures.
2. Ledger and creation time out of the log.
3. Ticket events to `events.log`, with readers collating and logs kept on retirement.
4. Session-end publish of the session log, late ticket-log lines and ticket state.
5. General migration completed for the log: backfill `created:`, seed recurring ledgers, delete `coga/log.md` (history dropped, owner decision); released to adopters.
6. Removal of the leftover shared-log machinery.

## Known follow-ups (not in these tickets)

- Session logs grow without bound. The recurring bug-analysis job that reads
  them should also own their retention.
- Moving or renaming tickets: log lines stay tagged with the old ref.
