---
name: coga/megalaunch
description: How `coga megalaunch` selects, orders, gates, and runs queued work — the owner-scoped sweep and picker (`--owner`, `--all-owners`), the `--pick` staged selection, drain order, the post-sweep dependency drain, `--max-tasks` accounting, `--agent`, and the run summary.
---

# Coga megalaunch

`coga megalaunch` runs launchable work one task at a time (flags and syntax:
`coga megalaunch --help`). It is on-demand only: no recurring template ships
for it. `megalaunch` expands to `launch bootstrap/megalaunch --`; `pick` expands
directly to `launch bootstrap/megalaunch -- --pick`. For one task,
`coga launch <slug>` ([launch](../launch/SKILL.md)) is the attended path.

## Sessions

Agent steps use a normal interactive REPL under the PTY watcher,
released by the done sentinel, never a headless `-p` run. The whole run,
and the picker, require stdin and stdout to be TTYs. The TTY is transport,
not approval: the composed `megalaunch` conduct layer tells the agent to
announce its plan and continue, and to end in `coga block` when it truly
needs the owner; a normal final reply does not release the queue. See [quiet checks and handoff](../launch/SKILL.md#quiet-checks-and-handoff).
The queue defaults to checking after 900 quiet seconds and on POSIX gives
each ticket 3,600 seconds of agent time per invocation. The full ticket
slug shares that budget across steps, dependency relaunches, directory
runs and picks. Each spawn through exit counts, including waits and
in-session commands. Preparation, separate scripts, publication outside
the session, usage capture and picker interviews are free. A new run
starts fresh. Native Windows only enforces explicitly enabled hard caps.

The earlier of the session and remaining task deadlines wins, as does the
earlier wrap-up time based on each original cap. By default wrap-up starts
after 3,000 cumulative seconds. A step already in the handoff window gets
only a wrap-up assignment in its initial prompt. No agent starts after
exhaustion. An existing completion, human gate or block stands. Otherwise
the queue reports failure and a resume command. A cooperative limit block
requires human attention and never triggers a dependency retry. See
[settings](../configuration/SKILL.md#launch-limits).

Each launch follows the [shared step chain](../launch/SKILL.md#the-step-chain)
for up to eight steps. A script and agent on the same step count once.
Reaching a human handoff or finishing on step eight succeeds. Starting
a ninth step fails. An agent leaving the same step active fails the row,
even when it cleared a blocker. A new ask at wrap-up counts as blocked
even if the session later timed out.

A deleted ticket counts as completed after an agent, including a nonzero
agent exit. A script deleting its ticket counts as completed only on exit
zero. In either case deletion after `enter` stops the queue.
If a workflow's step script fails or a step ends after `enter` without
completing its handoff, Megalaunch stops the queue so the operator can
recover the checkout before another ticket starts.

A ticket that already carries a `## Step exit failure` section when the queue
reaches it, with nothing launched for it in this run, reports
`skipped-exit-failure` with the recorded failure and its recovery, and the
queue continues. This holds for the sweep, `--pick` and the dependency drain,
which leaves the ticket blocked with its asks unanswered. A failure during the
run still stops the queue.

A failed return to the start branch is logged in the ticket's `events.log`,
and a refused start in the session log under `coga/log/`. Both lines start
with `checkout-failure:`, like a failed [exit
script](../workflows/SKILL.md#step-scripts).

In a Git checkout, Megalaunch starts from the branch that is checked out and
refuses a detached `HEAD`. On a `coga/*` ticket branch it switches to the
base first. A session there publishes its Coga state to the base, so the
checkout still shows those paths as changed; Megalaunch discards them when
the local base holds the same bytes. It
refuses, naming the paths, when there are staged changes, changes outside
Coga state, or Coga state the base lacks (run `coga sync`). Before the first
ticket and after each one, it switches back to that branch and
fast-forwards it to its upstream (or `origin/<branch>`), so every ticket
branches from the current base. The live ticket files (`events.log`
included) and pending `coga/log/` files cross the switch. A switch or fast-forward that fails stops the queue with
Git's message. Before switching, it refuses when the branch has commits its
upstream lacks and names them. Coga never pushes commits, so the next
publish from the remote tip would leave the branch diverged; push or rebase
them first. A refusal before the first ticket launches nothing; after a
ticket it stops the queue. A stopped ticket leaves the checkout where it is,
for recovery.

An outermost Megalaunch runs the
[session publish](../git/session-publish/SKILL.md), after each ticket that leaves the queue running, so its late
log lines and other Coga state reach the base before the next one starts.
A failed publish appends `session publish failed (exit N)` and the
`coga sync` hint to the ticket's result detail and does not stop the queue. The outermost
`coga megalaunch` process still publishes once more when it ends.

## Owner filter

The sweep and the `--pick` list cover one owner's tickets: `current_user`'s
by default, `--owner <name>`'s instead, or every owner's (owner-less tickets
included) with `--all-owners`. The filter reads the ticket's `owner:`, never
who holds the current step. Owners are free strings, so an `--owner` that
matches nothing gives an empty picker or sweep with a message, not an error.
`--owner` with `--all-owners` is refused. The operator stays
`current_user` even when the tickets belong to someone else; lifecycle
notifications still go to each ticket's owner, and the summary names a
non-default filter (`Owner: <name>`).

## Bare sweep

Silently ignores tickets outside the owner filter, every status but
`active` and `blocked`, and `active` stubs that launch would refuse (no
workflow or an empty `## Description`;
[coga/lifecycle](../lifecycle/SKILL.md#launch-readiness)). A stepless ticket
with a workflow is prepared and launched.
Blocked tickets and ones with open asks report `skipped-unresolved-blocker`;
an owner-held step reports `skipped-human-gate`.
Coordinate with a ticket’s owner before queuing work they already started. The queue
scan is only a hint: each launch rereads exact bytes and reapplies the same
owner filter and open-ask policy when admitting a ticket. Those checks do
not repeat between steps. A task that vanished since the scan is skipped
without a row. The configured recurring owner gate also applies to picked
periods. An authorized [delegate](../recurring/delegation/SKILL.md) runs
under the period’s budget and queue conduct.

## Explicit selection

`--pick` offers every non-terminal task inside the owner filter (yours by
default) with no launchability filter, displayed like default `coga status` (last updated first), with
nothing checked. The confirmed set is not saved. For a repeatable batch, put
its tasks in one `tasks/` sub-directory, numbered for [order](#order), and run
`coga megalaunch <dir>`. This applies the [bare sweep](#bare-sweep) rules to
that directory. Use `--pick <dir>` to include stubs and blocked tasks.
A picker run has three stages:

1. **Prepare** — if the pick has stubs (no workflow or an empty
   `## Description`), one `[Y/n]` prompt offers the guided `coga ticket`
   interview for each; an authoring failure leaves the stub.
   The interviewer follows the authoring-agent order in
   [coga/tickets/authoring](../tickets/authoring/SKILL.md) and is never prompted for.
2. **Check** — picks are validated against their prepared view without
   writing; a stub still unready reports `skipped-unlaunchable` now.
3. **Launch** — each pick is reread and reclassified when reached, then
   preflighted, and only then is its preparation written. The preparation
   audit names `megalaunch` as its actor. A pick not reached under
   `--max-tasks` stays untouched.

A picked blocked ticket with open asks resumes with the resolve-or-re-block
preamble and returns to `blocked` if the ask stays open; an ask-less one is
`skipped-unlaunchable`, as are terminal and unlaunchable picks. Preparing a
blocked pick keeps it `blocked` with its asks. The owner
flags only shape the offered list; confirmed picks run whatever their owner. A human
step is `skipped-human-gate` even under `--agent`. Explicit selections never
run the dependency drain, so they cannot expand into unpicked work.

## Order

Oldest first by `created:` (committed, so clones agree). A ticket without
it sorts after every dated slot, though inside a numbered
block it still runs by its number. A sub-directory with at least one `<n>-` task runs as one block
anchored at its oldest task, numbered tasks by number (`02-` == `2-`, `10-`
after `9-`), then unnumbered siblings by age. Top-level tasks never form a
block; `2fa-login` is not numbered. `coga status --order-by created` shows the
same order; a selection filters it, so pick order never sets run order. `coga validate` warns `duplicate-task-number`.

## Dependency drain

After a bare sweep, megalaunch re-lists the blocked tickets inside the same
owner filter and directory scope. Draining another owner's tickets answers
nothing on their behalf: only blockers whose named dependency has finished
resolve, under the [dependency contract](../lifecycle/SKILL.md#dependencies-and-supersession).
The ticket and its open asks are recaptured as exact bytes before selecting
satisfied entries. Each selected entry gets an automatic answer naming its
finished dependency; other entries keep their asks and answers untouched.
Partial resolutions update the blocked ticket locally and consume no
launch attempt. After all asks are answered, the queue checks the ticket
can launch and releases it to `active`. A ticket that cannot launch keeps its
remaining asks.
After a launch the drain restarts at the oldest blocked ticket.

## Budget, agent, scope, summary

An owner-held first step consumes no launch slot, including when the workflow
is still a bare reference. `--max-tasks` counts launch attempts across sweep, drain, and selection; a
`skipped-*` reclassification at the exact reread consumes nothing, a real
attempt counts even if it fails. `--agent` must be configured and applies to
stub interviews and the first launched step. It continues across consecutive
explicit `agent` steps under the [launch rule](../launch/SKILL.md#the-step-chain). `DIR` scopes to
`tasks/<DIR>/` like `coga status <dir>`; an unknown directory fails loud.

The summary counts launched, drained, completed, canceled, blocked,
skipped-human-gate, skipped-unresolved-blocker, skipped-unlaunchable,
skipped-exit-failure, and failed, one row per task; one notification line follows. A failed start has a row naming the task. Any `failed` row exits 1; usage errors
exit 2.

## Editable implementation

The packaged `bootstrap/megalaunch/ticket.md` has a sibling `ticket.py` that
holds the complete policy: the picker, filters,
service-order selection, dependency policy, ticket budgets and mapping
from launch results to summary rows. It is a stateless script invocation, creating no tracking task or
agent for itself. Its child steps may run a script or an agent.

[Script tickets](../script-tickets/SKILL.md#stateless-command-help-and-interrupts)
owns help, argv and parent interrupt handling; framing remains on stderr.
Aliases that previously targeted the built-in `megalaunch` must instead target
`launch bootstrap/megalaunch --` with their queue arguments appended.
Full local forks and upgrade behavior: [packaged edge code](../edge-code/SKILL.md).
