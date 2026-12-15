---
title: Migrate branch tickets to step scripts
---

## Description

One-shot migration, kept until every repo has run it. Branch workflows used
to open their branch with an `open-branch` step (or the closed
`git: ticket-branch` launch mode) and carried ticket state on the branch.
They now declare `enter: git/ticket-enter` / `exit: git/ticket-exit`, and
ticket state lives on the base. A frozen workflow snapshot does not follow its
definition, so `coga validate` reports an older live ticket as
`stale-workflow`.

Run it from the checkout that holds ticket state, after upgrading:

- `coga launch bootstrap/migrate-step-scripts` fetches `<remote>/<base>`
  (`--remote origin`, `--base main` by default) and reports the rewrites.
- `-- --apply` publishes the rewrites on the base and removes legacy ticket
  state from affected code branches in one atomic push.
- `-- --path <ticket>` rewrites one work-tree ticket in place. A relative path
  resolves against the directory you ran the command from.

Launch executes the sibling `ticket.py` with the trailing arguments,
including `--help`, which works outside a repo. Like every launch it needs a
configured user. Under `--read-only` it refuses before fetching or writing.

Safety: the branch's copy wins only while the base still matches the branch
point. Reconcile conflicts, unpublished branch work or a different recorded
base before applying; the report lists them and exits 1. Configuration and
argument errors exit 2. A leftover branch holding an abandoned implementation
of a ticket that the base has already finished elsewhere (and since moved or
renamed) reports "both the base and branch changed ticket state" on every
run: keep the base's state and do not apply; the report repeats until that
branch ref is deleted.

The script imports the Git helpers from the effective `git/_lib` workflow
script library. Copy this directory to `coga/bootstrap/migrate-step-scripts/` only to
customize it; a local copy freezes the implementation across upgrades.
