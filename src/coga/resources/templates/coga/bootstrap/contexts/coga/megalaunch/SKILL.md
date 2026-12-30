---
name: coga/megalaunch
description: How `coga megalaunch` selects, orders, gates, and runs queued work — the owner-scoped sweep and picker (`--owner`, `--all-owners`), the `--pick` staged selection, drain order, repeated passes, the dependency drain, what a failure does, checkout recovery, `--agent`, and the run summary.
---

# Coga megalaunch

`coga megalaunch` runs launchable work one task at a time (flags and syntax:
`coga megalaunch --help`). It is on-demand only: no recurring template ships
for it. `megalaunch` expands to `launch bootstrap/megalaunch --`; `pick` expands
directly to `launch bootstrap/megalaunch -- --pick`. For one task,
`coga launch <slug>` ([launch](../launch/SKILL.md)) is the attended path.

To work through a queue overnight, start it in a terminal that outlives your
connection, such as tmux, and read the [summary](#budget-agent-scope-summary)
in the morning. Choose the work with a sub-directory (`coga megalaunch <dir>`)
and hold a ticket back with `coga block`.

## Passes

A bare or directory run repeats a [sweep](#bare-sweep) and its
[dependency drain](#dependency-drain) until a pass launches nothing. Each pass
lists the tickets again, so it picks up new tickets, unblocked tickets and
tickets whose owner passed a gate, once that state is in this checkout. Work
that becomes ready after the last pass waits for another run. A productive
sweep normally ends with one extra, empty pass. `--pick` runs its selection
once, without a drain.

A failed ticket gets one `failed` row and is left alone for the rest of the
run: not swept, drained, released or retried. The queue then moves on to the
next ticket, however many have failed. A ticket fails when it cannot be read,
prepared or started, when its script or agent fails, times out or makes no
progress, or when its handoff fails. An unexpected error while handling a
ticket counts too. Its traceback goes to stderr. An owner gate, a deliberate
block, an open dependency and a cancellation are normal outcomes. A recorded
exit failure takes precedence even if the next step belongs to the owner.

The queue stops early only when the checkout cannot be reused
([recovery](#recovery)). An interrupt, or an error that prevents listing the
queue, ends the command without a summary.

## Sessions

Agent steps use a normal interactive REPL under the PTY watcher,
released by the done sentinel, never a headless `-p` run. The whole run,
and the picker, require stdin and stdout to be TTYs. The TTY is transport,
not approval: the composed `megalaunch` conduct layer tells the agent to
announce its plan and continue, and to end in `coga block` when it truly
needs the owner; a normal final reply does not release the queue. See [quiet checks and handoff](../launch/SKILL.md#quiet-checks-and-handoff).
The queue defaults to checking after 900 quiet seconds and on POSIX gives
each ticket 3,600 seconds of agent time per invocation. The full ticket
slug shares that budget across steps, passes, dependency relaunches,
directory runs and picks. Each spawn through exit counts, including waits and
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
even if the session later timed out or failed, unless the checkout then needs
[recovery](#recovery). A script that blocks and then fails is a `failed` row.

A deleted ticket counts as completed after an agent, including a nonzero
agent exit. A script deleting its ticket counts as completed only on exit
zero. If a workflow's step script fails, or a step ends after `enter` without
completing its handoff, the checkout goes through [recovery](#recovery)
before another ticket starts.

A ticket that already carries a `## Step exit failure` section when the queue
reaches it reports
`skipped-exit-failure` with the recorded failure and its recovery, and the
queue continues. This holds for the sweep, `--pick` and the dependency drain,
which leaves the ticket blocked with its asks unanswered. The run
still exits 0 if nothing else failed. A handoff that fails during the run is a
`failed` row and goes through [recovery](#recovery).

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
included) and pending `coga/log/` files cross the switch. A file crosses only
if it was edited here, compared with the version it came from; anything else
comes from the base, so an old copy on a ticket branch never replaces newer
state. When the base changed the same file, the
[session publish](../git/session-publish/SKILL.md) rules decide whether the
two versions merge. If they do not, Megalaunch names the paths and stops
before changing either version. This includes deleting a ticket when the
base has newer events. A return also stops if restoring an attachment would
replace a directory. A failed switch or fast-forward stops the queue with
Git's message. Before switching, it refuses when the branch has commits its
upstream lacks and names them. Coga never pushes commits, so the next
publish from the remote tip would leave the branch diverged; push or rebase
them first. A refusal before the first ticket launches nothing.

An outermost Megalaunch runs the
[session publish](../git/session-publish/SKILL.md), after each ticket that leaves the queue running, so its late
log lines and other Coga state reach the base before the next one starts.
A failed publish appends `session publish failed (exit N)` and the
`coga sync` hint to the ticket's result detail and does not stop the queue. The outermost
`coga megalaunch` process still publishes once more when it ends.

### Recovery

After a script, agent or enter hook fails, or when a step ends after `enter`
without completing its handoff, Megalaunch checks the checkout before it
switches or publishes the item. This applies even without workflow hooks. It needs a checked-out
branch, nothing staged, and no tracked or untracked changes outside Coga state
(ignored files do not count). Changes that were there before the run count too, so
start with a clean checkout.

- **Safe:** it returns to the start branch, publishes and continues. The row
  ends with ``returned to `<branch>` `` if the branch changed. Commits stay on
  the ticket branch. A failed handoff keeps its `## Step exit failure` record:
  a clean return does not finish it.
- **Unsafe:** it changes nothing, reports `failed` with the paths and stops the
  run with `checkout needs recovery: <slug>`. Commit, stash or remove the
  changes, then run Megalaunch again.

A return that fails stops the run with ``could not return to `<branch>` ``.
The row keeps the original failure too.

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
   preflighted, and only then is its preparation written. The preparation
   audit names `megalaunch` as its actor. A pick not reached because the run
   stopped stays untouched.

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

After each sweep, megalaunch re-lists the blocked tickets inside the same
owner filter and directory scope. Draining another owner's tickets answers
nothing on their behalf: only blockers whose named dependency has finished
resolve, under the [dependency contract](../lifecycle/SKILL.md#dependencies-and-supersession).
That contract also keeps an ask open when the named ticket's handoff failed.
A blocked ticket whose own last handoff failed before this run gets a
`skipped-exit-failure` row, and its status, asks and answers stay as they are.
The ticket and its open asks are recaptured as exact bytes before selecting
satisfied entries. Each selected entry gets an automatic answer naming its
finished dependency; other entries keep their asks and answers untouched.
Partial resolutions update the blocked ticket locally and do not use its
launch. After all asks are answered, the queue checks the ticket
can launch and releases it to `active`. A ticket that cannot launch keeps its
remaining asks. Before writing answers, Megalaunch checks that the captured
ticket still matches the file. A change stops that ticket and preserves the
new version. A skipped stub can become ready later in the run.
After a launch the drain restarts at the oldest blocked ticket. It launches
each ticket at most once per run.

## Budget, agent, scope, summary

There is no limit on the number of tickets, failures or hours in a run, only
the [time limits](#sessions) on each session and ticket. `--agent` must be configured and applies to
stub interviews and the first launched step. It continues across consecutive
explicit `agent` steps under the [launch rule](../launch/SKILL.md#the-step-chain). `DIR` scopes to
`tasks/<DIR>/` like `coga status <dir>`; an unknown directory fails loud.

The summary counts launched, drained, completed, canceled, blocked,
skipped-human-gate, skipped-unresolved-blocker, skipped-unlaunchable,
skipped-exit-failure, and failed. `Passes:` and `Stopped:` say how far the run got and why it ended:
`no launchable work left`, `selection finished`, or one of the
[recovery](#recovery) reasons. Every launch and every failure has its own row,
marked with its pass when there were several; a ticket that was only skipped
has one row, the latest. A launched ticket found later with a recorded exit
failure also gets a `skipped-exit-failure` row. One notification line follows, unless there are no
rows. Any `failed` row exits 1, even when later tickets succeed; usage errors
exit 2.

## Editable implementation

The packaged `bootstrap/megalaunch/ticket.md` has a sibling `ticket.py` that
holds the complete policy: the picker, filters,
service-order selection, dependency policy, passes, recovery, ticket budgets
and mapping from launch results to summary rows. It is a stateless script invocation, creating no tracking task or
agent for itself. Its child steps may run a script or an agent.

[Script tickets](../script-tickets/SKILL.md#stateless-command-help-and-interrupts)
owns help, argv and parent interrupt handling; framing remains on stderr.
Aliases that previously targeted the built-in `megalaunch` must instead target
`launch bootstrap/megalaunch --` with their queue arguments appended.
Full local forks and upgrade behavior: [packaged edge code](../edge-code/SKILL.md).
