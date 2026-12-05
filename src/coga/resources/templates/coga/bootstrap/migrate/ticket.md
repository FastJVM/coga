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

By default it prints the planned changes and writes nothing. `--apply`
performs them. A second `--apply` reports `Nothing to do.` and exits 0. When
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
  that already exists as a file or a directory, or a symlinked ticket.

The migration does not rewrite ticket branches. A branch cut before the
conversion is refused by `git/ticket-enter`, which names the recovery
([coga/git](context:coga/git)).

Copy this entire directory to `coga/bootstrap/migrate/` to customize it
locally. A local definition wins over the wheel and stops receiving upstream
changes until removed or reconciled by its owner.

## Context

Invocation, streams and help: [coga/script-tickets](context:coga/script-tickets).
