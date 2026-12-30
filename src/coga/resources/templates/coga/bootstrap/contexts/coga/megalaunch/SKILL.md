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

Every step is a normal interactive agent REPL under the PTY watcher,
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

A task chains through at most 8
agent steps per run (`failed: exceeded 8 unattended steps`), and an exit that
changes neither step nor status is `failed`.

The queue reads local tickets. A workflow script runs before the agent
phase. A script that bumps chains to the next step, and one that leaves
its step open hands it to the agent. The queue stops a ticket when it
reaches an owner-held step or a script or agent failure.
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
owner filter plus the status, blocker, and current-step gates to them. A task that vanished since
the scan is skipped without a row.

There is deliberately no per-ticket opt-in or approval field (declined
2026-12-24): a bare sweep takes every launchable ticket in scope. To choose a
night's work, put its tickets in a sub-directory and run
`coga megalaunch <dir>`. To hold one ticket back, use `coga block`.

## Explicit selection

`--pick` offers every non-terminal task inside the owner filter (yours by
default) with no launchability filter, displayed like default `coga status` (last updated first), with
nothing checked. The confirmed set is not saved. For a repeatable batch, put
its tasks in one `tasks/` sub-directory, numbered for [order](#order), and run
`coga megalaunch <dir>`. This applies the [bare sweep](#bare-sweep) rules to
that directory. Use `--pick <dir>` to include stubs and blocked tasks.
A saved, ordered list of tickets from several directories (a batch ticket or
a `--batch` mode) was declined on 2026-12-24, because `--pick` and numbered
directories cover the need. A pick runs in service order, not the order you
picked, so a chosen order needs a numbered directory.

A picker run has three stages:

1. **Prepare** — if the pick has stubs (no workflow or an empty
   `## Description`), one `[Y/n]` prompt offers the guided `coga ticket`
   interview for each; an authoring failure leaves the stub.
   The interviewer follows the authoring-agent order in
   [coga/tickets/authoring](../tickets/authoring/SKILL.md) and is never prompted for.
2. **Check** — picks are validated against their prepared view without
   writing; a stub still unready reports `skipped-unlaunchable` now.
3. **Launch** — each pick is reread and reclassified when reached, then
   preflighted, and only then is its preparation written (logged
   `prepared for launch … via coga megalaunch`). A pick not reached under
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
stub interviews plus each task's first launched step only. `DIR` scopes to
`tasks/<DIR>/` like `coga status <dir>`; an unknown directory fails loud.

The summary counts launched, drained, completed, canceled, blocked,
skipped-human-gate, skipped-unresolved-blocker, skipped-unlaunchable,
skipped-exit-failure, and failed, one row per task; one notification line follows. A failed start has a row naming the task. Any `failed` row exits 1; usage errors
exit 2.

## Editable implementation

The packaged `bootstrap/megalaunch/ticket.md` has a sibling `ticket.py` that
holds the complete policy: the picker, filters,
service-order selection, dependency policy, budgets, stop classification and
summary. It is a stateless script invocation, creating no tracking task or
agent for itself. Its child steps may run a script or an agent.

[Script tickets](../script-tickets/SKILL.md#stateless-command-help-and-interrupts)
owns help, argv and parent interrupt handling; framing remains on stderr.
Aliases that previously targeted the built-in `megalaunch` must instead target
`launch bootstrap/megalaunch --` with their queue arguments appended.
Full local forks and upgrade behavior: [packaged edge code](../edge-code/SKILL.md).
