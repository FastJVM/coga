---
title: Migrate draft and paused tickets to the current status set
---

## Description

One-shot migration, kept until every repo has run it. The `draft` and
`paused` statuses were removed ([coga/lifecycle](context:coga/lifecycle)).
Tickets written by an earlier version may still carry them, which
`coga validate` reports as `invalid-status`.

Run it from the checkout that holds ticket state (the base for branch
workflows), after upgrading:

- `coga launch bootstrap/migrate-removed-statuses` lists every affected
  ticket, including those in parked trees. It skips reserved `_template`
  directories. Report mode requires only a readable status.
- `-- --apply` rewrites each one and appends one audit line to its
  `events.log`. `draft` becomes `active`, with or without a workflow.
  `paused` becomes `blocked`, with a `## Blockers` entry "migrated from
  paused". `step:` is kept. A ticket with a `step:` and no `agent:` gets the
  configured default agent. If writing the audit event fails, fix the
  reported error and retry. The ticket retains its original bytes for retry
  unless a concurrent edit prevents restoration.
- `-- --path <ticket>` limits the run to one ticket. A relative path resolves
  against the directory you ran the command from.

Launch executes the sibling `ticket.py` with the trailing arguments,
including `--help`. Like every launch it needs a configured user. Report mode
works under `--read-only`; `--apply` there is refused with exit 2. It does not
commit; review and commit the result like any other ticket-state change.
Until 2027-01-31 the format bridge ([coga/git/format-migration](context:coga/git/format-migration)) runs it for
you. Copy this directory to `coga/bootstrap/migrate-removed-statuses/` only to
customize it.
