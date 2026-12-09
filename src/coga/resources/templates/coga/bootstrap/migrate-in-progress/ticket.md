---
title: Migrate in_progress tickets to active
---

## Description

One-shot migration, kept until every repo has run it. The `in_progress`
status was removed: `coga launch` no longer writes a status when a step
starts. Tickets written by an earlier version may still carry
`status: in_progress`, which `coga validate` reports as `invalid-status`.

Run it from the checkout that holds ticket state (the base for branch
workflows), after upgrading:

- `coga launch bootstrap/migrate-in-progress` lists the affected tickets.
- `-- --apply` rewrites only each ticket's `status:` line to `active`, keeping
  `step:` and everything else, and appends one audit line per ticket.
- `-- --path <ticket>` limits the run to one ticket. A relative path resolves
  against the directory you ran the command from.

Launch executes the sibling `ticket.py` with the trailing arguments,
including `--help`. Like every launch it needs a configured user. Report mode
works under `--read-only`; `--apply` there is refused with exit 2. It does not
commit; review and commit the result like any other ticket-state change.
Copy this directory to `coga/bootstrap/migrate-in-progress/` only to
customize it.
