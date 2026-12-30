---
title: Migrate recurring state out of the log ledger
---

## Description

One-shot migration, kept until every repo has run it. Recurring used to
decide "already serviced" from `created|reused recurring/<name> for <period>`
lines in `coga/log.md`. It now reads the template's own `## Recurring` /
`serviced_period:` field. Until a template is migrated the sweep, a named
launch and `coga validate` refuse it rather than re-fire a serviced period.

Run it from the repo, after upgrading:

- `coga launch bootstrap/migrate-recurring-state` reports the changes.
- `-- --apply` writes them.
- `-- --all <path> [--apply]` runs on every Coga repo found under `<path>`. A
  relative path resolves against the directory you ran the command from.

For each `recurring/<name>` with ledger records it writes the greatest valid
period into the template's `## Recurring` section (the local definition, or a
package-backed job's carrier, created when missing). It never lowers a value
already there. Malformed ledger lines are reported. A `done` or `canceled` run ticket under
`coga/tasks/recurring/` is deleted with `--apply` unless it carries a pending
exit handoff; finish that with `coga sync <slug>` first.

Launch executes the sibling `ticket.py` with the trailing arguments,
including `--help`. Like every launch it needs a configured user. Report mode
works under `--read-only`; `--apply` there is refused with exit 2. The changes
stay in the working tree; commit them like any other edit. Copy this
directory to `coga/bootstrap/migrate-recurring-state/` only to customize it.
