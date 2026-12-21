---
title: Migrate repository state
---

## Description

`coga launch bootstrap/migrate -- [--apply]` brings an adopting repo's Coga
state up to the shape the installed package reads. Run it from the checkout
that holds ticket state (normally the base branch, not a `coga/*` ticket
branch), after upgrading. Launch executes the sibling `ticket.py` with the
trailing arguments, including `--help`. This command has no agent phase,
workflow, task or blackboard.

By default it prints the planned changes in the workspace selected at launch.
Report mode also works with `launch --read-only`. Use ordinary launch with
`--apply` to perform the changes. A second `--apply` reports `Nothing to do.` and exits 0. When
any step reports a conflict, both modes list it on stderr and exit 1, and
`--apply` writes nothing. Configuration and argument errors exit 2. The
migration does not use Git or task discovery, so it runs on a tree that
discovery refuses. It makes no commit and writes no log line; stage and commit
the result yourself.

Steps, in order:

- **tickets-to-directories.** Every ticket is a directory holding `ticket.md`
  ([coga/tickets/discovery](context:coga/tickets/discovery)). Each loose
  `tasks/**/<slug>.md` (not `README.md` or `ticket.md`, and not inside a task
  directory), parked `_`-prefixed trees included, moves to
  `<slug>/ticket.md`. Ticket refs do not change. A conflict is a `<slug>`
  that already exists as a file or a directory, a symlinked ticket, or a
  symlink at the tasks root. The walk skips linked groups. Run the migration
  from their owning workspace to convert tickets there.
- **created-backfill.** Every ticket without a `created:` key, loose and
  parked tickets included, gains one line `created: <earliest coga/log.md
  timestamp for its ref>`, after `owner:`, else after `status:`, else just
  before the closing `---`. Every other byte stays. A ticket with no log line,
  unparseable frontmatter, an invalid `created:`, or a linked `ticket.md` is
  listed as a note and left alone. A loose ticket is written at its new
  `<slug>/ticket.md`.
- **recurring-ledger.** Each template's greatest valid period from
  `created|reused recurring/<name> for <period>` lines becomes its
  `serviced_period:` ([coga/recurring](context:coga/recurring)). It never
  lowers an existing value, and a package-backed job's carrier is created from
  its package ticket. An invalid name, an unresolvable or disabled template,
  malformed lines and a malformed existing value are notes. Finished run
  tickets are not deleted.
- **drop-shared-log.** Deletes `coga/log.md`, tracked or not, clean or dirty.
  A symlink or non-file at that path is the only conflict.
- **drop-deleted-step-contexts.** Removes step contexts the package no
  longer ships, now `coga/steps/code/address-pr-comments`, from every
  directory ticket's frozen workflow steps, terminal and parked tickets
  included. Until then `coga validate` reports each as `broken-context`. A
  step whose list empties loses its `contexts:` key and falls back to the
  workflow's inline section for that step. Every other byte stays. A snapshot
  the line edit cannot fix exactly, such as a flow-style list, is a note and
  left alone; a loose ticket is fixed on the next run, after it moves.

The log is read best-effort: a read error treats it as empty, and bytes that
are not UTF-8 read as replacement characters. Nothing in its content refuses
the run. Its committed history stays in Git; lines never published are lost.
Run the command in every checkout, then stage with `git add -A <coga root>`
and commit. `coga validate` warns `legacy-shared-log` until it has run
([coga/git](context:coga/git)).

The migration does not rewrite ticket branches. A branch cut before the
conversion is refused by `git/ticket-enter`, which names the recovery
([coga/git](context:coga/git)).

Copy this entire directory to `coga/bootstrap/migrate/` to customize it
locally. A local definition wins over the wheel and stops receiving upstream
changes until removed or reconciled by its owner.

## Context

Invocation, streams and help: [coga/script-tickets](context:coga/script-tickets).
