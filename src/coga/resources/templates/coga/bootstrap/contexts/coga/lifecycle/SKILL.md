---
name: coga/lifecycle
description: The two per-ticket state machines — status (whether work happens) and step (where in the frozen workflow) — with the single writer for each transition, launch readiness and preparation, blocking and blocked resume, bump and human rewind, cancellation rules, and the read-only `coga status` triage views.
---

# Ticket lifecycle

Each ticket has two independent state machines, and each state change has
one shared writer. Workflow shape and routing are
[coga/workflows](../workflows/SKILL.md).

## Status: whether work happens

Values: `active`, `blocked`, and the terminal outcomes `done` and
`canceled`.

| Transition | Writer | Allowed from |
| --- | --- | --- |
| create `active` | `coga create`, `coga ticket` | — |
| `done` | `coga mark done`, or final-step `coga bump` (clears `step:`) | `active` |
| `canceled` | `coga mark canceled --message <reason>` (clears `step:`) | any non-terminal |
| `blocked` | `coga block --task <ref> --reason ...` (keeps `step:`) | `active`, `blocked` |
| `blocked → active` | `coga unblock` (keeps `step:`; on `active` it only resolves asks) | `blocked` |

Each writer reads and updates the ticket in the current checkout.

`active` covers work that is waiting, running, or not yet ready to run.
Starting a step writes no status: with step scripts the ticket reaches the
base only at step changes, so a start write would sit unpublished for the
whole session. Status therefore never says whether a session is live;
`step:` and the audit log say how far the work got. Waiting on a human is
`blocked` with an open ask, never a separate parked status.

- `--message` adds an FYI to done notifications; for canceled
  it is the required audit reason, appended to the ticket's `events.log`. Cancellation
  leaves the body and blackboard (including open blocker text) untouched.
- Completion writes the local ticket and audit log. `coga bump`,
  `coga mark done|canceled` and `coga block` then run the workflow's `exit`
  step script, if any ([coga/workflows](../workflows/SKILL.md#step-scripts));
  on the branch workflows it publishes the ticket to the base
  ([coga/git/step-scripts](../git/step-scripts/SKILL.md#branch-step-scripts)). A failed `exit` keeps
  the local write and makes the command exit non-zero.
- Mark abandoned or superseded work `canceled` with the reason.
- A terminal transition is a verdict about the ticket, never a repair of
  validator output. "Clears a validate error" is not a cancellation reason:
  cancelling unready tickets is the cheapest route to a green gate and trades
  the record of intent for an exit code.
- A cancellation that records an owner decision *not* to act is a verdict
  worth keeping, and the ticket is not where it lives: land it in the topic
  [coga/knowledge](../knowledge/SKILL.md) names, before or with the cancel,
  and let the cancellation reason point there. Dream's knowledge scan is the
  backstop for one that did not land.
- A terminal ticket stays on disk until it is retired. Dream's weekly run reviews
  eligible `done` and `canceled` tickets in Phase 4. It preserves durable
  knowledge in PRs and files remaining work from canceled tickets in Phase 6.
  Sources retire directly or when their deletion PRs merge. A ticket with a live
  recorded checkout or an open PR editing its directory is skipped and listed
  in the run summary until a later run can retire it. `coga retire <slug>`
  retires one ticket sooner by hand. The
  [Dream template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md)
  owns the eligibility gates.

Tickets that still say `status: draft` or `status: paused` fail
`coga validate` with `invalid-status`; the message names the fix (`draft`
becomes `active`; `paused` becomes `blocked` with its reason recorded through
`coga block`). Run `coga launch bootstrap/migrate-removed-statuses` in the
checkout that holds ticket state to list them, parked `_`-prefixed trees
included. Rerun with `-- --apply` to rewrite them: `draft` becomes `active`,
and `paused` becomes `blocked` with a `## Blockers` entry "migrated from
paused". Each keeps its step, and a stepped ticket with no `agent:` gets the
configured default agent. Tickets written before `in_progress` was removed
fail the same way. `coga launch bootstrap/migrate-in-progress` lists them,
and `-- --apply` rewrites each to `active` and keeps its step. Stop affected
sessions before applying either. `-- --path <ticket>` limits a run to one
ticket. Both command tickets are temporary.
Review and commit the ticket and audit log changes.

Until 2027-01-31 the temporary format bridge ([coga/git/format-migration](../git/format-migration/SKILL.md))
runs these status rewrites for you. An active repo's sweep applies it, and an attended
launch asks first. Each rewritten ticket gains one `system` event in its own
`events.log`.

## Launch readiness

There is no activation step: a new ticket is `active`, and `coga launch`
checks whether it can run. Launch refuses, before any status write, log
line, enter script, secret resolution or agent spawn, a ticket that:

- has no workflow (fix: set `workflow:` or run `coga ticket <id>`);
- has an empty `## Description` (fix: write it or run `coga ticket <id>`);
  the description must contain text visible in the composed prompt. Whole-line
  HTML comments and prose under other level-two headings do not count;
- is `done` or `canceled`.

A ticket that passes is then prepared in memory: a bare `workflow:` ref is
frozen, `step: 1` is seeded, and an empty `agent:` is filled from
`default_agent` ([coga/tickets](../tickets/SKILL.md)). Preparation also
refuses an unknown workflow, an unresolvable step-1 role, an unavailable main
agent and an empty required extension field, checking these even when
nothing needs preparing. Launch writes the prepared ticket once, after its
remaining preflights pass, with one audit line:
`prepared for launch (workflow <name> frozen, step <N (name)>, agent <agent>)`.
With nothing to prepare there is no extra write. A refusal before the
executor preflight succeeds writes no launch preparation or launch audit.
Changes made by `enter` itself, such as a Git branch record, remain.
[Delegation](../recurring/delegation/SKILL.md) prepares the period before
the delegate’s own preflight. A resumed blocked ticket gets the same
preparation and stays `blocked`. See [the step chain](../launch/SKILL.md#the-step-chain).

Whatever seeds `step:` also fills `agent:`: `coga create --workflow`, launch
preparation, and `coga bump` freezing a bare ref. A stepless ticket needs no
`agent:` yet. A stub with no workflow or description is valid to
`coga validate` (`empty-description` is a warning), so ideas can be captured
before their shape settles; [megalaunch](../megalaunch/SKILL.md) sweeps skip
such stubs silently and report an explicit pick as `skipped-unlaunchable`.
Tickets without a workflow move through statuses only via `coga mark` and
`coga block`.

## Blocking and resume

`coga block --task <id> --reason "<ask>"` records an ask and sets the ticket
to `blocked`. On an attended agent launch the preamble shows the open asks.
Launch leaves the ticket blocked, including when the session exits without
an answer. A blocked script requires an answer before launch.

`coga unblock <id> --answer "<answer>"` records the answer and returns a
blocked ticket to `active`. It does not check or prepare the ticket: a stub
released this way is refused by `coga launch` until it has a workflow and a
description. An answer also releases a ticket whose workflow no longer resolves;
the next launch reports the missing workflow. The [unblock command ticket](../../../unblock/ticket.md)
owns the interactive prompts, batch selection and instructions for customizing them.

## Step: where in the workflow

`step:` is `N (step-name)`, owned entirely by `coga bump`. A bare number
is invalid and bump refuses to advance it.

- Bare `coga bump <ref>` requires `active`, checks the leaving step's
  `requires:` gate, and advances one step, or on the final step delegates to
  `mark_done`. A supervised bump whose session was composed for a step
  other than the current local step refuses as stale context. A
  workflow-less ticket is refused with a pointer to `coga mark done`. `--message` rides the transition notification.
- `--to` / `--backward` is a **human** rewind; agents inside a supervised
  launch are refused (`COGA_SUPERVISED`). It is recovery when a step went
  wrong but the ticket's premise still holds: because status and blackboard
  are untouched, everything learned stays. When the premise itself turns out
  wrong, the usual move is not a rewind:
  cancel the ticket with its reason, update the context that owns the fact,
  and open a new ticket. It repositions only: accepts `active`, never
  changes status, and derives the target operator without persisting it.
  It may target an agent or an owner step. It refuses `blocked` (unblock
  first) and terminal tickets. It reads the current step from the local
  ticket.

Blocking preserves the step; cancellation clears it.

## Triage: `coga status`

The editable report lives in [bootstrap/status](../../../status/ticket.md),
reached through a read-only alias. A pure read: no mutation, no network. It lists live tasks; `--all` adds
terminal ones with separate counts. `coga status <dir>` limits to a subtree,
`--no-recurse` to one level, `--dirs` lists plain directories instead; an
unknown directory fails listing those that exist. `updated` shows the latest
event timestamp in the ticket's own `events.log`, or `-` if none is available.
`--blocked` shows one row per open ask on
`status: blocked` tasks. When the view covers `tasks/recurring/`, a one-line
`Recurring` footer summarizes templates, due counts and load errors (full view:
`coga recurring list`, [coga/recurring](../recurring/SKILL.md)).

## Dependencies and supersession

A dependency is an open blocker ask on the **dependent** ticket:
`coga block --task <B> --reason "Depends on <A>: <what B needs from it>"`.
Use A's exact path-qualified slug (for example `v2/some-ticket`), as a whole
token, not its title or a partial slug. B must be active or blocked. This uses the existing blocker mechanism:
status and reminders show the ask, and the
[megalaunch dependency drain](../megalaunch/SKILL.md#dependency-drain) resolves
each dependency ask only when its exact named task is `done` or was seen
earlier in that run and has since been retired. With multiple dependencies,
satisfied asks resolve individually; unfinished dependencies and unrelated
human asks stay open, and B stays `blocked` while any ask remains. If an ask
names multiple known task refs, all must be finished before that ask resolves.
Megalaunch does not count A as finished while its handoff is incomplete: A
failed during that run, or still has a `## Step exit failure` record, even if
it says `done` (the transition is written before the `exit` script runs, so
its work may still be only on a local branch). Deleting A later in the same
run does not satisfy the ask either. Recover A, and a later run releases B.
An explicit human `coga unblock` answer still resolves all open asks in one
transition. This is not a general dependency graph or a `dependencies:` field,
and cancellation does not count as completion.

Outside megalaunch, the weekly
[`recurring/blocker-checks` job](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-checks/ticket.md), when selected, reviews every open ask on
blocked tickets. Its script answers only a standalone ask that reads exactly
`Depends on <A>:` or `Depends on <A>: done`, when A is `done`. Its agent answers
any other ask only with verifiable evidence for every condition. Each answer
resolves one ask, and the last one returns B to `active` at its current step.
Asks needing a human decision, credential or grant stay open.

When a newer ticket supersedes an older one, use
`coga mark canceled <old> --message "Superseded by <new>"`, with the successor's
exact path-qualified slug. The cancellation reason starts with `Superseded by `;
an optional date or explanation may follow. Cancellation removes the old ticket
from live queues, clears its step, and keeps its body and blackboard as history.
There is no separate `superseded` status. Leaving the replaced ticket active or
blocked keeps it live. If file readers need the pointer, open `## Context` with
**Superseded by `<new>` (<date>).** as a courtesy copy of the logged reason.
A superseded design within one ticket follows
[coga/blackboard](../blackboard/SKILL.md#superseded-designs).
